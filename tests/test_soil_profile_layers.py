"""T17 验收测试：多层土壤剖面的装载期守卫（C1 的前置）。

只通过运行接缝（配置目录进）观察：`soil.csv` 多于一行土层必须报错，
因为当前所有面通量模块都会把同一通量复制到每个土层。
"""

from __future__ import annotations

from pathlib import Path

import pytest

from hmfms.cli import run_from_config

from conftest import build_case

# 第二层：20–40 cm，其余属性与 conftest 的单层一致，以便错误只来自"层数"。
SECOND_LAYER = "2,20,40,1300,6.5,2.5,12.0,193,0.20"


def append_layer(soil_path: Path, row: str = SECOND_LAYER) -> None:
    """在单层剖面后追加一行土层。"""
    lines = soil_path.read_text(encoding="utf-8").splitlines()
    lines.append(row)
    soil_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def test_two_layer_profile_is_rejected(tmp_path: Path) -> None:
    config = build_case(tmp_path / "two", elements=("Cd",))
    append_layer(config.parent / "soil.csv")

    with pytest.raises(ValueError) as excinfo:
        run_from_config(config)

    message = str(excinfo.value)
    assert "2 个土层" in message
    assert "只支持单层" in message
    assert "C1" in message


def test_error_locates_the_second_layer(tmp_path: Path) -> None:
    """错误要能指到文件与行号（ADR-0008）：表头第 1 行、数据第 2 行、第二层第 3 行。"""
    config = build_case(tmp_path / "where", elements=("Cd",))
    append_layer(config.parent / "soil.csv")

    with pytest.raises(ValueError) as excinfo:
        run_from_config(config)

    assert "soil.csv:3" in str(excinfo.value)


def test_layer_guard_wins_over_value_parsing(tmp_path: Path) -> None:
    """fail-fast：第二层数值为空时也应报层数错误，而不是把它当参数缺失报出来。"""
    config = build_case(tmp_path / "fast", elements=("Cd",))
    append_layer(config.parent / "soil.csv", "2,20,40,1300,6.5,2.5,12.0,193,")

    with pytest.raises(ValueError) as excinfo:
        run_from_config(config)

    assert "2 个土层" in str(excinfo.value)
