"""T18（含 B4）验收测试：`soil.csv` 的列校验与两个可选列。

- B4：未知列、某行列数多于/少于表头 → 装载期报错（不再静默忽略）；
- ADR-0013：`ph_cacl2` / `organic_carbon` 是可选列，空单元格不产生溯源行，
  有值时按「田块实测」登记。
"""

from __future__ import annotations

import csv
from pathlib import Path

import pytest

from hmfms.cli import run_from_config

from conftest import build_case

HEADER = "layer_id,top,bottom,bulk_density,ph,organic_matter,clay,cec,initial_Cd"
ROW = "1,0,20,1300,6.5,2.5,12.0,193,0.35"


def write_soil(config: Path, text: str) -> None:
    (config.parent / "soil.csv").write_text(text, encoding="utf-8")


def read_parameters(path: Path) -> dict[str, dict[str, str]]:
    lines = path.read_text(encoding="utf-8").splitlines()
    return {row["key"]: row for row in csv.DictReader(lines[1:])}


# --------------------------------------------------------------- B4：列校验


def test_unknown_column_is_rejected(tmp_path: Path) -> None:
    config = build_case(tmp_path / "unknown", elements=("Cd",))
    write_soil(
        config,
        "layer_id,top,bottom,bulk_density,ph,organic_matter,clay,cec,ph_cacl,initial_Cd\n"
        "1,0,20,1300,6.5,2.5,12.0,193,5.5,0.35\n",
    )

    with pytest.raises(ValueError) as excinfo:
        run_from_config(config)
    message = str(excinfo.value)
    assert "未知列" in message
    assert "ph_cacl" in message


def test_row_with_extra_fields_is_rejected(tmp_path: Path) -> None:
    """两行拼成一行（常见于文件末尾缺换行）会让列数多于表头。"""
    config = build_case(tmp_path / "extra", elements=("Cd",))
    write_soil(config, HEADER + "\n" + ROW + ",99\n")

    with pytest.raises(ValueError) as excinfo:
        run_from_config(config)
    message = str(excinfo.value)
    assert "列数多于表头" in message
    assert "soil.csv:2" in message


def test_row_with_missing_fields_is_rejected(tmp_path: Path) -> None:
    config = build_case(tmp_path / "short", elements=("Cd",))
    write_soil(config, HEADER + "\n1,0,20,1300,6.5,2.5,12.0,193\n")

    with pytest.raises(ValueError) as excinfo:
        run_from_config(config)
    assert "列数少于表头" in str(excinfo.value)


# ------------------------------------------------------ ADR-0013：可选两列


def test_blank_optional_cells_are_not_recorded(tmp_path: Path) -> None:
    config = build_case(tmp_path / "blank", elements=("Cd",))
    write_soil(
        config,
        "layer_id,top,bottom,bulk_density,ph,organic_matter,clay,cec,"
        "ph_cacl2,organic_carbon,initial_Cd\n"
        "1,0,20,1300,6.5,2.5,12.0,193,,,0.35\n",
    )

    rows = read_parameters(run_from_config(config).parameters_path)
    assert "soil.ph_cacl2" not in rows
    assert "soil.organic_carbon" not in rows
    assert rows["soil.ph"]["tier"] == "2"


def test_filled_optional_cells_are_recorded_as_local(tmp_path: Path) -> None:
    config = build_case(tmp_path / "filled", elements=("Cd",))
    write_soil(
        config,
        "layer_id,top,bottom,bulk_density,ph,organic_matter,clay,cec,"
        "ph_cacl2,organic_carbon,initial_Cd\n"
        "1,0,20,1300,6.5,2.5,12.0,193,5.5,2.5,0.35\n",
    )

    rows = read_parameters(run_from_config(config).parameters_path)
    for column, value in (("ph_cacl2", 5.5), ("organic_carbon", 2.5)):
        record = rows[f"soil.{column}"]
        assert record["tier"] == "2"
        assert record["tier_label"] == "local-measured"
        assert float(record["value"]) == pytest.approx(value)
        assert record["source"] == "soil.csv:2"
