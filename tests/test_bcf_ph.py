"""T18 验收测试：式 16 的 ``bcf_pH``（ADR-0013）。

手算锚点：pH（水浸提）6.2、Clay 12.0%、SOC 2.5%、CEC 193
→ log10 BCF = 3.39 − 0.36×6.2 + 0.20×log10(12) − 0.27×log10(2.5) − 0.75×log10(193)
→ BCF = 0.356635。所有断言都走运行接缝。
"""

from __future__ import annotations

import csv
import math
from pathlib import Path

import pytest
import yaml
from pydantic import ValidationError

from hmfms.cli import run_from_config
from hmfms.core.errors import ParameterSourceError

FIELD = "field_id: f\narea_ha: 1.0\nlocation:\n  latitude: 26.5\n  longitude: 111.8\n"
SOIL = (
    "layer_id,top,bottom,bulk_density,ph,organic_matter,clay,cec,"
    "organic_carbon,initial_Cd\n"
    "1,0,20,1300,6.2,4.31,12.0,193,2.5,0.35\n"
)
HARVEST = (
    "event_id,date,crop_id,organ,yield,removal_fraction\n"
    "H1,2020-01-02,rice,grain,6700,1.0\n"
)

SOIL_MASS = 1300.0 * 0.2
YIELD = 6700.0
START_CD = 0.35
COEFFICIENTS = {
    "alpha": 3.39,
    "beta": -0.36,
    "gamma": 0.20,
    "delta": -0.27,
    "eta": -0.75,
}
BCF_ANCHOR = 10 ** (
    3.39
    - 0.36 * 6.2
    + 0.20 * math.log10(12.0)
    - 0.27 * math.log10(2.5)
    - 0.75 * math.log10(193.0)
)


def make_case(
    base: Path,
    *,
    mode: str | list[str] = "bcf_pH",
    soil: str = SOIL,
    harvest: str = HARVEST,
    coefficients: dict[str, float] | None = None,
    basis: str = "total",
) -> Path:
    base.mkdir(parents=True, exist_ok=True)
    (base / "soil.csv").write_text(soil, encoding="utf-8")
    (base / "field.yaml").write_text(FIELD, encoding="utf-8")
    (base / "harvest_events.csv").write_text(harvest, encoding="utf-8")

    values = COEFFICIENTS if coefficients is None else coefficients
    library = [
        {
            "key": f"bcf_ph.{name}.rice.grain.Cd",
            "value": value,
            "unit": "-",
            "confidence": "high",
            "source": "J. Hazard. Mater. 2025 Table S5（test fixture）",
        }
        for name, value in values.items()
    ]
    (base / "params.yaml").write_text(
        yaml.safe_dump({"parameters": library}, allow_unicode=True, sort_keys=False),
        encoding="utf-8",
    )

    (base / "elements").mkdir(exist_ok=True)
    (base / "elements" / "Cd.yaml").write_text(
        yaml.safe_dump(
            {
                "element": "Cd",
                "crop_uptake": {"mode": mode, "basis": basis},
            },
            sort_keys=False,
        ),
        encoding="utf-8",
    )

    config = {
        "name": "bcf-ph-test",
        "version": "0.1.0",
        "time": {"start": "2020-01-01", "end": "2020-01-02", "timestep": "1D"},
        "elements": ["Cd"],
        "element_configs": {"Cd": "elements/Cd.yaml"},
        "field": "field.yaml",
        "inputs": {
            "soil": {
                "file": "soil.csv",
                "units": {
                    "depth": "cm",
                    "bulk_density": "kg/m3",
                    "concentration": "mg/kg",
                },
            }
        },
        "management": {"harvest_events": {"file": "harvest_events.csv"}},
        "parameters": {"library": "params.yaml"},
        "output": {"directory": "output", "interval": ["daily"]},
    }
    path = base / "model.yaml"
    path.write_text(
        yaml.safe_dump(config, allow_unicode=True, sort_keys=False), encoding="utf-8"
    )
    return path


def read_daily(path: Path) -> list[dict[str, str]]:
    lines = path.read_text(encoding="utf-8").splitlines()
    return list(csv.DictReader(lines[1:]))


def read_parameters(path: Path) -> dict[str, dict[str, str]]:
    lines = path.read_text(encoding="utf-8").splitlines()
    return {row["key"]: row for row in csv.DictReader(lines[1:])}


# ------------------------------------------------------------ 式 16 与溯源


def test_bcf_ph_flux_matches_hand_calculation(tmp_path: Path) -> None:
    rows = read_daily(run_from_config(make_case(tmp_path)).output_path)

    expected = YIELD * BCF_ANCHOR * START_CD / 10000.0
    assert float(rows[0]["harvest_Cd_mg_m2_d"]) == 0.0
    assert float(rows[1]["harvest_Cd_mg_m2_d"]) == pytest.approx(expected, rel=1e-12)

    # 储量下降量 = 当日收获通量（无其它过程）
    assert float(rows[1]["soil_concentration_Cd_L1_mg_kg"]) == pytest.approx(
        START_CD - expected / SOIL_MASS, rel=1e-12
    )


def test_bcf_ph_is_recorded_as_derived_row(tmp_path: Path) -> None:
    result = run_from_config(make_case(tmp_path))
    rows = read_parameters(result.parameters_path)

    mode = rows["crop_uptake.mode.Cd"]
    assert mode["note"].startswith("bcf_pH")

    bcf = rows["bcf.rice.grain.Cd"]
    assert bcf["tier"] == "5"
    assert bcf["tier_label"] == "derived"
    assert bcf["unit"] == "1"
    assert float(bcf["value"]) == pytest.approx(BCF_ANCHOR, rel=1e-9)
    assert "式 16" in bcf["source"]
    assert "bcf_pH" in bcf["note"]
    assert "pH=6.2" in bcf["note"]
    assert "Clay=12%" in bcf["note"]
    assert "SOC=2.5%" in bcf["note"]
    assert "CEC=193" in bcf["note"]

    for name, value in COEFFICIENTS.items():
        record = rows[f"bcf_ph.{name}.rice.grain.Cd"]
        assert record["tier"] == "4"
        assert float(record["value"]) == pytest.approx(value)


def test_bcf_ph_scales_with_soil_concentration(tmp_path: Path) -> None:
    low = read_daily(run_from_config(make_case(tmp_path / "low")).output_path)
    high = read_daily(
        run_from_config(
            make_case(
                tmp_path / "high",
                soil=SOIL.replace("2.5,0.35", "2.5,0.70"),
            )
        ).output_path
    )

    low_flux = float(low[1]["harvest_Cd_mg_m2_d"])
    assert float(high[1]["harvest_Cd_mg_m2_d"]) == pytest.approx(
        2.0 * low_flux, rel=1e-12
    )


def test_bcf_ph_uses_water_ph_not_cacl2(tmp_path: Path) -> None:
    """式 16 的 pH 是水浸提值（ph 列）；ph_cacl2 列不参与。"""
    soil = (
        "layer_id,top,bottom,bulk_density,ph,organic_matter,clay,cec,"
        "ph_cacl2,organic_carbon,initial_Cd\n"
        "1,0,20,1300,6.2,4.31,12.0,193,4.0,2.5,0.35\n"
    )
    rows = read_daily(run_from_config(make_case(tmp_path, soil=soil)).output_path)

    expected = YIELD * BCF_ANCHOR * START_CD / 10000.0
    assert float(rows[1]["harvest_Cd_mg_m2_d"]) == pytest.approx(expected, rel=1e-12)


# ----------------------------------------------------------------- 配置与缺失


def test_bcf_ph_rejects_override_columns(tmp_path: Path) -> None:
    harvest = (
        "event_id,date,crop_id,organ,yield,removal_fraction,Cd_bcf_override\n"
        "H1,2020-01-02,rice,grain,6700,1.0,0.5\n"
    )
    config = make_case(tmp_path, harvest=harvest)

    with pytest.raises(ValueError) as excinfo:
        run_from_config(config)
    message = str(excinfo.value)
    assert "bcf_pH" in message and "bcf 模式" in message


def test_missing_coefficient_errors_with_key(tmp_path: Path) -> None:
    coefficients = {k: v for k, v in COEFFICIENTS.items() if k != "eta"}
    config = make_case(tmp_path, coefficients=coefficients)

    with pytest.raises(ParameterSourceError) as excinfo:
        run_from_config(config)
    message = str(excinfo.value)
    assert "bcf_ph.eta.rice.grain.Cd" in message
    assert "docs/parameters.md" in message


def test_missing_organic_carbon_errors(tmp_path: Path) -> None:
    soil = (
        "layer_id,top,bottom,bulk_density,ph,organic_matter,clay,cec,initial_Cd\n"
        "1,0,20,1300,6.2,4.31,12.0,193,0.35\n"
    )
    config = make_case(tmp_path, soil=soil)

    with pytest.raises(ParameterSourceError) as excinfo:
        run_from_config(config)
    assert "soil.organic_carbon" in str(excinfo.value)


def test_zero_clay_rejected(tmp_path: Path) -> None:
    soil = SOIL.replace("6.2,4.31,12.0,193", "6.2,4.31,0.0,193")
    config = make_case(tmp_path, soil=soil)

    with pytest.raises(ValueError) as excinfo:
        run_from_config(config)
    message = str(excinfo.value)
    assert "clay" in message and "log10" in message


def test_bcf_ph_conflicts_with_bcf_mode(tmp_path: Path) -> None:
    config = make_case(tmp_path, mode=["bcf", "bcf_pH"])

    with pytest.raises(ValidationError) as excinfo:
        run_from_config(config)
    message = str(excinfo.value)
    assert "bcf_pH" in message


def test_bcf_ph_rejects_available_basis(tmp_path: Path) -> None:
    config = make_case(tmp_path, basis="available")

    with pytest.raises(ValidationError) as excinfo:
        run_from_config(config)
    message = str(excinfo.value)
    assert "available" in message and "未实现" in message
