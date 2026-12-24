"""T18 验收测试：``examples/minimal-ph`` 可运行且可手算复核。

示例在临时副本上运行，避免共享目录产生 ``output/`` 或被并发锁住。
"""

from __future__ import annotations

import csv
import math
import shutil
from pathlib import Path

import pytest

from hmfms.cli import run_from_config

EXAMPLE = Path(__file__).resolve().parent.parent / "examples" / "minimal-ph"

SOIL_MASS = 1300.0 * 0.2
START_CD = 0.35
PERCOLATION = 10.0 - 4.0
YIELD = 6700.0
KD = 10 ** (-0.94 + 0.51 * 5.5 + 0.79 * math.log10(2.5))
BCF = 10 ** (
    3.39
    - 0.36 * 6.2
    + 0.20 * math.log10(12.0)
    - 0.27 * math.log10(2.5)
    - 0.75 * math.log10(193.0)
)


def copy_example(tmp_path: Path) -> Path:
    target = tmp_path / "case"
    shutil.copytree(EXAMPLE, target, ignore=shutil.ignore_patterns("output"))
    return target


def read_daily(path: Path) -> tuple[str, list[dict[str, str]]]:
    lines = path.read_text(encoding="utf-8").splitlines()
    return lines[0], list(csv.DictReader(lines[1:]))


def read_parameters(path: Path) -> dict[str, dict[str, str]]:
    lines = path.read_text(encoding="utf-8").splitlines()
    return {row["key"]: row for row in csv.DictReader(lines[1:])}


def test_example_writes_schema_5_with_ten_days(tmp_path: Path) -> None:
    result = run_from_config(copy_example(tmp_path) / "model.yaml")
    meta, rows = read_daily(result.output_path)

    assert "schema_version=5" in meta
    assert "fingerprint=bad5acbbeb557348" in meta
    assert len(rows) == 10
    assert rows[0]["date"] == "2020-01-01"
    assert rows[-1]["date"] == "2020-01-10"


def test_day_one_leaching_matches_hand_calculation(tmp_path: Path) -> None:
    result = run_from_config(copy_example(tmp_path) / "model.yaml")
    _, rows = read_daily(result.output_path)

    expected = PERCOLATION * START_CD / KD
    assert float(rows[0]["leaching_Cd_mg_m2_d"]) == pytest.approx(expected, rel=1e-12)
    assert float(rows[0]["harvest_Cd_mg_m2_d"]) == 0.0


def test_day_ten_harvest_matches_hand_calculation(tmp_path: Path) -> None:
    result = run_from_config(copy_example(tmp_path) / "model.yaml")
    _, rows = read_daily(result.output_path)

    harvest = float(rows[-1]["harvest_Cd_mg_m2_d"])
    assert harvest > 0.0
    # 收获前后的储量差 == 当日收获通量（当日下渗为 0）
    before = float(rows[-2]["soil_mass_Cd_L1_mg_m2"])
    after = float(rows[-1]["soil_mass_Cd_L1_mg_m2"])
    assert before - after == pytest.approx(harvest, rel=1e-9)
    assert harvest == pytest.approx(
        YIELD * BCF * (before / SOIL_MASS) / 10000.0, rel=1e-9
    )


def test_derived_kd_and_bcf_are_recorded(tmp_path: Path) -> None:
    result = run_from_config(copy_example(tmp_path) / "model.yaml")
    rows = read_parameters(result.parameters_path)

    kd = rows["kd.Cd"]
    assert kd["tier_label"] == "derived"
    assert float(kd["value"]) == pytest.approx(KD, rel=1e-9)

    bcf = rows["bcf.rice.grain.Cd"]
    assert bcf["tier_label"] == "derived"
    assert float(bcf["value"]) == pytest.approx(BCF, rel=1e-9)


def test_mass_balance_matches_accumulated_output(tmp_path: Path) -> None:
    result = run_from_config(copy_example(tmp_path) / "model.yaml")
    _, rows = read_daily(result.output_path)

    losses = sum(float(row["out_total_Cd_mg_m2_d"]) for row in rows)
    start_mass = START_CD * SOIL_MASS
    assert start_mass - result.state.total_mass("Cd") == pytest.approx(losses, rel=1e-12)
    assert float(rows[-1]["closure_error_Cd_mg_m2"]) == pytest.approx(0.0, abs=1e-9)
