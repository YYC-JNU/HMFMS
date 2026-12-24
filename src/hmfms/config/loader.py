"""从文件装载配置。

三条纪律：

1. **路径一律相对于其所在配置文件**解析，不受当前工作目录影响。
2. 错误信息必须指出**文件与行号**（ADR-0008）。
3. 单位换算只调用 ``hmfms.utils.units``，本文件不出现换算常数。
"""

from __future__ import annotations

import csv
from pathlib import Path

import yaml

from hmfms.config.elements import ElementConfig
from hmfms.config.field import FieldConfig, SoilLayer, SoilProfile
from hmfms.config.models import ModelConfig, SoilUnitsConfig
from hmfms.config.validation import ValidationConfig
from hmfms.parameters.resolver import ParameterRequest, ParameterResolver
from hmfms.utils.units import to_internal

REQUIRED_SOIL_COLUMNS: tuple[str, ...] = (
    "layer_id",
    "top",
    "bottom",
    "bulk_density",
    "ph",
    "organic_matter",
    "clay",
    "cec",
)

# 可选列（ADR-0013）：只有启用 kd_source: ph_oc 或 crop_uptake.mode: bcf_pH 时才需要。
# 表头里没有这两列是允许的；单元格为空也允许——真正用到时再按需解析/报错。
OPTIONAL_SOIL_COLUMNS: tuple[str, ...] = ("ph_cacl2", "organic_carbon")


def _read_yaml(path: Path) -> dict:
    if not path.is_file():
        raise FileNotFoundError(f"配置文件不存在：{path}")
    with path.open("r", encoding="utf-8") as handle:
        payload = yaml.safe_load(handle)
    if not isinstance(payload, dict):
        raise ValueError(f"{path} 的顶层必须是一个映射（mapping）")
    return payload


def load_model_config(path: Path) -> ModelConfig:
    return ModelConfig.model_validate(_read_yaml(path))


def load_validation_config(path: Path) -> ValidationConfig:
    return ValidationConfig.model_validate(_read_yaml(path))


def load_field_config(path: Path) -> FieldConfig:
    return FieldConfig.model_validate(_read_yaml(path))


def load_element_config(path: Path, element: str) -> ElementConfig:
    """读一个元素配置，并校验它声明的元素名与引用键一致。"""
    config = ElementConfig.model_validate(_read_yaml(path))
    if config.element != element:
        raise ValueError(
            f"{path} 声明 element: {config.element!r}，"
            f"但 model.yaml 以 {element!r} 引用它；两处必须一致。"
        )
    return config


def load_element_configs(base: Path, model: ModelConfig) -> dict[str, ElementConfig]:
    """为每个已声明元素返回配置；未提供文件的元素取默认（concentration）。

    默认值是**数据结构**的默认（浓度模式），不是物理参数默认值——BCF
    的具体数值仍然只能来自参数库或事件覆盖（ADR-0010）。
    """
    mapping = model.element_configs or {}
    configs: dict[str, ElementConfig] = {}
    for element in model.elements:
        candidate = mapping.get(element)
        if candidate is None:
            configs[element] = ElementConfig(element=element)
            continue
        path = candidate if candidate.is_absolute() else base / candidate
        configs[element] = load_element_config(path, element)
    return configs


def initial_column(element: str) -> str:
    """土壤剖面中该元素的初始含量列名。"""
    return f"initial_{element}"


def _num(where: str, row: dict[str, str], key: str) -> float:
    raw = row[key].strip()
    if raw == "":
        raise ValueError(f"{where} 列 {key!r} 为空")
    try:
        return float(raw)
    except ValueError:
        raise ValueError(f"{where} 列 {key!r} 的值 {raw!r} 不是数字") from None


SOIL_DOC = "docs/parameters.md §2（土壤属性与初始含量）"


def _display_source(where: str) -> str:
    """把 ``<绝对路径>:<行号>`` 压成 ``文件名:行号``。

    溯源表要能跨机器比较，绝对路径会让两份结果永远不相等。
    """
    path_part, _, line_no = where.rpartition(":")
    if not path_part or not line_no.isdigit():
        return where
    return f"{Path(path_part).name}:{line_no}"


def _soil_value(
    where: str,
    row: dict[str, str],
    column: str,
    *,
    unit: str,
    dimension: str,
    key: str,
    resolver: ParameterResolver | None,
) -> float:
    """所有土壤参数都经解析链取值。

    有实测值 → 二级（local-measured）；为空 → 回落到参数库（四级）；
    两者都没有 → ``ParameterSourceError``。
    """
    text = row[column].strip()
    local = _num(where, row, column) if text else None

    if resolver is None:
        if local is None:
            raise ValueError(
                f"{where} 列 {column!r} 为空，且未配置参数库。"
                "请填入实测值，或在 namelist 中设置 parameters.library。"
            )
        return to_internal(local, unit, dimension)

    return resolver.resolve(
        ParameterRequest(
            key=key,
            unit=unit,
            dimension=dimension,
            local=local,
            local_source=_display_source(where),
            doc_section=SOIL_DOC,
            context=f"{where} 列 {column!r}" + ("" if local is not None else " 为空"),
        )
    )


def _optional_soil_value(
    where: str,
    row: dict[str, str],
    column: str,
    *,
    resolver: ParameterResolver | None,
) -> float | None:
    """可选土壤列：只在单元格非空时解析并登记溯源；空单元格返回 ``None``。

    这里**不**回落参数库——否则每个 `soil.csv` 都会因为库里没有
    `soil.ph_cacl2` / `soil.organic_carbon` 而报错。真正用到这两个量时
    （`kd_source: ph_oc` / `crop_uptake.mode: bcf_pH`）才由
    ``hmfms.parameters.soil`` 按需解析，未启用时不污染溯源表。
    """
    text = (row.get(column) or "").strip()
    if not text:
        return None
    local = _num(where, row, column)
    if resolver is None:
        return to_internal(local, "-", "dimensionless")
    return resolver.resolve(
        ParameterRequest(
            key=f"soil.{column}",
            unit="-",
            dimension="dimensionless",
            local=local,
            local_source=_display_source(where),
            doc_section=SOIL_DOC,
            context=f"{where} 列 {column!r}",
        )
    )


def load_soil_profile(
    path: Path,
    elements: tuple[str, ...],
    units: SoilUnitsConfig,
    resolver: ParameterResolver | None = None,
) -> SoilProfile:
    if not path.is_file():
        raise FileNotFoundError(f"土壤剖面不存在：{path}")

    raw_rows: list[tuple[int, dict[str, str]]] = []
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames is None:
            raise ValueError(f"{path} 是空文件")
        header_fields = set(reader.fieldnames)
        expected = set(REQUIRED_SOIL_COLUMNS) | {initial_column(e) for e in elements}
        missing = sorted(expected - header_fields)
        if missing:
            raise ValueError(
                f"{path} 缺少必需列 {missing}；实际列为 {list(reader.fieldnames)}"
            )
        # B4：多余列不静默忽略（与 pydantic extra="forbid" 同一策略）。
        allowed = expected | set(OPTIONAL_SOIL_COLUMNS)
        unknown = sorted(header_fields - allowed)
        if unknown:
            raise ValueError(
                f"{path} 含未知列 {unknown}；允许的列为 {sorted(allowed)}。"
                "拼错的列名会静默失效，因此直接报错。"
            )
        for line_no, row in enumerate(reader, start=2):
            # 列数多于表头时 DictReader 把多出的字段放进 None 键；
            # 少于表头时缺失字段的值为 None。两者都会让数据错位，必须挡住。
            if None in row:
                raise ValueError(
                    f"{path}:{line_no} 的列数多于表头（多出 {len(row[None])} 个字段）；"
                    "常见原因是文件末尾缺换行、两行拼成了一行。"
                )
            if any(value is None for value in row.values()):
                raise ValueError(f"{path}:{line_no} 的列数少于表头")
            raw_rows.append((line_no, row))

    if not raw_rows:
        raise ValueError(f"{path} 中没有任何土层")

    # T17 / C1 前置守卫：当前版本只支持单层剖面。所有面通量模块都对每层
    # 复制同一通量（输入按层数放大、输出逐层重复扣减），而闭合检查仍会通过，
    # 所以必须在装载期直接报错，不能等到数值出来才发现（ADR-0008）。
    # 多层与垂向迁移见 BACKLOG 的 C1（需新 ADR）；届时本守卫随 C1 一并移除。
    if len(raw_rows) > 1:
        second_line = raw_rows[1][0]
        raise ValueError(
            f"{path}:{second_line} 出现第 2 个土层（共 {len(raw_rows)} 个）："
            "当前版本只支持单层剖面。"
            "沉降、施肥、灌溉、收获、秸秆、淋溶、径流、侵蚀等面通量模块会把同一个"
            "通量施加到每个土层——输入按层数放大、输出逐层重复扣减，而闭合检查"
            "仍会通过，结果不可用。多层与垂向迁移见 BACKLOG 的 C1；"
            "在此之前请把 soil.csv 合并为一行，只保留耕作层。"
        )

    layers: list[SoilLayer] = []
    initial: dict[str, dict[int, float]] = {element: {} for element in elements}

    for line_no, row in raw_rows:
        where = f"{path}:{line_no}"
        layer_id = int(_num(where, row, "layer_id"))
        if any(existing.layer_id == layer_id for existing in layers):
            raise ValueError(f"{where} 土层编号 {layer_id} 重复")

        top_m = to_internal(_num(where, row, "top"), units.depth, "thickness")
        bottom_m = to_internal(_num(where, row, "bottom"), units.depth, "thickness")
        if bottom_m <= top_m:
            raise ValueError(f"{where} 层底 {bottom_m} m 不高于层顶 {top_m} m")

        optional = {
            column: (
                _optional_soil_value(where, row, column, resolver=resolver)
                if column in header_fields
                else None
            )
            for column in OPTIONAL_SOIL_COLUMNS
        }

        layers.append(
            SoilLayer(
                layer_id=layer_id,
                top_m=top_m,
                bottom_m=bottom_m,
                bulk_density_kg_m3=_soil_value(
                    where,
                    row,
                    "bulk_density",
                    unit=units.bulk_density,
                    dimension="bulk_density",
                    key="soil.bulk_density",
                    resolver=resolver,
                ),
                ph=_soil_value(
                    where,
                    row,
                    "ph",
                    unit="-",
                    dimension="dimensionless",
                    key="soil.ph",
                    resolver=resolver,
                ),
                organic_matter=_soil_value(
                    where,
                    row,
                    "organic_matter",
                    unit="-",
                    dimension="dimensionless",
                    key="soil.organic_matter",
                    resolver=resolver,
                ),
                clay_fraction=_soil_value(
                    where,
                    row,
                    "clay",
                    unit="-",
                    dimension="dimensionless",
                    key="soil.clay",
                    resolver=resolver,
                ),
                cec=_soil_value(
                    where,
                    row,
                    "cec",
                    unit="-",
                    dimension="dimensionless",
                    key="soil.cec",
                    resolver=resolver,
                ),
                ph_cacl2=optional["ph_cacl2"],
                organic_carbon=optional["organic_carbon"],
            )
        )

        for element in elements:
            column = initial_column(element)
            initial[element][layer_id] = _soil_value(
                where,
                row,
                column,
                unit=units.concentration,
                dimension="concentration",
                key=f"soil.initial.{element}",
                resolver=resolver,
            )

    layers.sort(key=lambda layer: layer.top_m)
    for upper, lower in zip(layers, layers[1:]):
        if lower.top_m < upper.bottom_m:
            raise ValueError(
                f"{path} 土层重叠：{upper.layer_id}({upper.top_m}–{upper.bottom_m} m) "
                f"与 {lower.layer_id}({lower.top_m}–{lower.bottom_m} m)"
            )

    return SoilProfile(layers=tuple(layers), initial_mg_kg=initial)