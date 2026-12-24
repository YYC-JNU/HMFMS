"""配置指纹。

指纹回答一个很具体的问题：**两次运行的有效输入是不是同一份？**

因此它按“模型实际用到的数值”计算，而不是按原始文件字节：

* 模型配置先规范化，并**去掉沉降接线块**（文件路径、维度名、缓存路径都是
  取数方式，不是数据本身）；
* 沉降用加载后的**内部单位序列**参与哈希，因此 NetCDF 与等价的直接 CSV
  会得到同一指纹；
* 其余输入文件按内容哈希，文本统一按 LF 归一，二进制按原字节流式读取。

同一份配置换机器、换目录、换行风格，指纹不变；任何影响结果的数值变了，
指纹就变。
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Iterable, Mapping

from hmfms.config.models import ModelConfig
from hmfms.io.deposition import DepositionSeries

FINGERPRINT_LENGTH = 16
CHUNK_SIZE = 1 << 20

# 文本输入按 LF 归一后再哈希：同一份配置在 Windows（CRLF）与 Linux（LF）
# 上必须得到同一指纹。二进制文件（如 NetCDF）按原字节流式读取。
TEXT_SUFFIXES = frozenset({".yaml", ".yml", ".csv", ".txt", ".json", ".md"})


def _normalize_paths(value: object) -> object:
    """把 ``Path`` 统一成 POSIX 字符串（``/`` 分隔）。

    ``model_dump`` 会把 ``Path`` 转成当前系统的字符串：Windows 是
    ``elements\\Cd.yaml``、Linux 是 ``elements/Cd.yaml``；若直接参与哈希，
    同一份配置在两地的指纹会不同（2026-12-24 CI 上发现）。统一用
    ``as_posix()``，让"换机器指纹不变"真正成立（ADR-0013 / T18 的
    `minimal-ph` 指纹在 Windows 与 Linux 上曾不一致）。
    """
    if isinstance(value, Path):
        return value.as_posix()
    if isinstance(value, dict):
        return {key: _normalize_paths(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_normalize_paths(item) for item in value]
    return value


def _display_name(path: Path, base: Path) -> str:
    """优先用相对路径，使指纹不随项目所在目录变化。"""
    try:
        return path.relative_to(base).as_posix()
    except ValueError:
        return path.name


def model_material(model: ModelConfig) -> bytes:
    """模型配置的规范化表示。

    只去掉**取数接线**与**未生效的空配置**（源文件、格式、列名、维度名、
    未设置的 ``hydrology.runoff_fraction``）——这些不改变模型看到的数值；
    `units` / `gap_policy` / `magnitude_check` 仍然计入指纹。
    沉降数值本身由 :func:`deposition_material` 承担。
    """
    payload = _normalize_paths(model.model_dump(mode="python"))
    inputs = payload.get("inputs")
    if isinstance(inputs, dict):
        deposition = inputs.get("deposition")
        if isinstance(deposition, dict):
            for key in (
                "file",
                "format",
                "date_column",
                "dry_columns",
                "wet_columns",
                "netcdf",
            ):
                deposition.pop(key, None)
        # 气象同样是"取数接线"：文件名与列名不改变模型看到的数值，
        # 数值本身由输入文件内容参与哈希。units / gap_policy /
        # magnitude_check 仍然计入，因为它们改变解释方式。
        weather = inputs.get("weather")
        if weather is None:
            # 没配气象 = 没这条有效输入。留着 ``"weather": null`` 会让
            # 纯沉降场景的指纹随 schema 演进而漂移。
            inputs.pop("weather", None)
        elif isinstance(weather, dict):
            for key in (
                "file",
                "date_column",
                "precipitation_column",
                "evapotranspiration_column",
            ):
                weather.pop(key, None)
        # 换算块全为 none = 没有换算（ADR-0014）。全关闭时整块不计入，
        # 否则 schema 一加默认字段，所有旧配置的指纹都会漂移。
        soil = inputs.get("soil")
        if isinstance(soil, dict):
            conversions = soil.get("conversions")
            if isinstance(conversions, dict) and all(
                value == "none" for value in conversions.values()
            ):
                soil.pop("conversions", None)
    hydrology = payload.get("hydrology")
    if isinstance(hydrology, dict) and hydrology.get("runoff_fraction") is None:
        payload.pop("hydrology", None)
    return json.dumps(
        payload,
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
        default=str,
    ).encode("utf-8")


def deposition_material(series: DepositionSeries) -> bytes:
    """沉降序列的规范化表示：日期、干/湿、元素、内部单位数值。"""
    lines: list[str] = []
    for element in series.elements:
        for kind, values in (("dry", series.dry[element]), ("wet", series.wet[element])):
            for day in sorted(values):
                lines.append(f"{day.isoformat()},{kind},{element},{values[day]!r}")
    return "\n".join(lines).encode("utf-8")


def _update_with_path(digest, path: Path) -> None:
    if path.suffix.lower() in TEXT_SUFFIXES:
        data = path.read_bytes().replace(b"\r\n", b"\n")
        digest.update(len(data).to_bytes(8, "big"))
        digest.update(data)
        return
    digest.update(path.stat().st_size.to_bytes(8, "big"))
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(CHUNK_SIZE), b""):
            digest.update(chunk)


def config_fingerprint(
    files: Iterable[Path],
    base: Path,
    *,
    omitted: Iterable[Path] = (),
    overrides: Mapping[Path, bytes] | None = None,
    extra: Mapping[str, bytes] | None = None,
) -> str:
    """对本次运行的有效输入做稳定哈希，返回 16 位十六进制指纹。"""
    base = Path(base).resolve()
    omitted_resolved = {Path(path).resolve() for path in omitted}
    override_map = {
        Path(path).resolve(): data for path, data in (overrides or {}).items()
    }

    materials: list[tuple[str, bytes | Path]] = []
    for candidate in files:
        resolved = Path(candidate).resolve()
        if resolved in omitted_resolved:
            continue
        name = _display_name(resolved, base)
        materials.append((name, override_map.get(resolved, resolved)))
    for name, data in (extra or {}).items():
        materials.append((name, data))

    digest = hashlib.sha256()
    for name, payload in sorted(materials, key=lambda item: item[0]):
        digest.update(name.encode("utf-8"))
        digest.update(b"\0")
        if isinstance(payload, Path):
            _update_with_path(digest, payload)
        else:
            digest.update(len(payload).to_bytes(8, "big"))
            digest.update(payload)
    return digest.hexdigest()[:FINGERPRINT_LENGTH]