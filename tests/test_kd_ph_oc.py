"""T18 验收测试：式 19 的 Kd（``kd_source: ph_oc``）与 `ph_cacl2` / `organic_carbon` 口径。

口径决策见 ADR-0013；锚点来自 PARAMS_SOURCE.md §5.2.1：
pH_CaCl2 5.5、OC 2.5% → Kd = 10^(−0.94 + 0.51×5.5 + 0.79×log10(2.5)) = 151.1376 L/kg。
所有断言都走运行接缝。
"""

from __future__ import annotations

import csv
import logging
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
    "ph_cacl2,organic_carbon,initial_Cd\n"
    "1,0,20,1300,6.2,4.31,12.0,193,5.5,2.5,0.35\n"
)
SOIL_NO_CACL2 = (
    "layer_id,top,bottom,bulk_density,ph,organic_matter,clay,cec,"
    "organic_carbon,initial_Cd\n"
    "1,0,20,1300,6.2,4.31,12.0,193,2.5,0.35\n"
)
SOIL_NO_OC = (
    "layer_id,top,bottom,bulk_density,ph,organic_matter,clay,cec,"
    "ph_cacl2,initial_Cd\n"
    "1,0,20,1300,6.2,4.31,12.0,193,5.5,0.35\n"
)

PERCOLATION = 10.0 - 4.0
START_CD = 0.35
KD_ANCHOR = 10 ** (-0.94 + 0.51 * 5.5 + 0.79 * math.log10(2.5))
COEFFICIENTS = {"a": -0.94, "b": 0.51, "c": 0.79}


def make_case(
    base: Path,
    *,
    kd_source: str = "ph_oc",
    kd_basis: str = "total",
    soil: str = SOIL,
    coefficients: dict[str, float] | None = None,
    extra_library: list[dict] | None = None,
    leaching_enabled: bool = True,
    runoff_enabled: bool = False,
    runoff_source: str = "fixed",
) -> Path:
    base.mkdir(parents=True, exist_ok=True)
    (base / "soil.csv").write_text(soil, encoding="utf-8")
    (base / "field.yaml").write_text(FIELD, encoding="utf-8")
    (base / "weather.csv").write_text(
        "date,precipitation_mm,et_mm\n2020-01-01,10,4\n2020-01-02,10,4\n",
        encoding="utf-8",
    )

    values = COEFFICIENTS if coefficients is None else coefficients
    library = [
        {
            "key": f"kd_ph_oc.{name}.Cd",
            "value": value,
            "unit": "-",
            "confidence": "high",
            "source": "Six & Smolders 2014, Table 4 Model 5（test fixture）",
        }
        for name, value in values.items()
    ]
    library.extend(extra_library or [])
    (base / "params.yaml").write_text(
        yaml.safe_dump({"parameters": library}, allow_unicode=True, sort_keys=False),
        encoding="utf-8",
    )

    (base / "elements").mkdir(exist_ok=True)
    (base / "elements" / "Cd.yaml").write_text(
        yaml.safe_dump(
            {
                "element": "Cd",
                "leaching": {
                    "enabled": leaching_enabled,
                    "kd_basis": kd_basis,
                    "kd_source": kd_source,
                },
                "runoff": {
                    "enabled": runoff_enabled,
                    "kd_basis": kd_basis,
                    "kd_source": runoff_source,
                },
            },
            sort_keys=False,
        ),
        encoding="utf-8",
    )

    config: dict = {
        "name": "kd-ph-oc-test",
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
            },
            "weather": {
                "file": "weather.csv",
                "units": {
                    "precipitation": "mm/day",
                    "evapotranspiration": "mm/day",
                },
            },
        },
        "parameters": {"library": "params.yaml"},
        "output": {"directory": "output", "interval": ["daily"]},
    }
    if runoff_enabled:
        config["hydrology"] = {"runoff_fraction": 0.5}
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


# ------------------------------------------------------------ 式 19 与锚点


def test_kd_from_ph_oc_matches_hand_calculation(tmp_path: Path) -> None:
    config = make_case(tmp_path)
    rows = read_daily(run_from_config(config).output_path)

    expected = PERCOLATION * START_CD / KD_ANCHOR
    assert float(rows[0]["leaching_Cd_mg_m2_d"]) == pytest.approx(expected, rel=1e-12)


def test_kd_ph_oc_is_recorded_as_derived_row(tmp_path: Path) -> None:
    result = run_from_config(make_case(tmp_path))
    rows = read_parameters(result.parameters_path)

    choice = rows["kd_source.Cd"]
    assert choice["dimension"] == "choice"
    assert "ph_oc" in choice["note"]

    kd = rows["kd.Cd"]
    assert kd["tier"] == "5"
    assert kd["tier_label"] == "derived"
    assert kd["unit"] == "L/kg"
    assert float(kd["value"]) == pytest.approx(KD_ANCHOR, rel=1e-9)
    assert "式 19" in kd["source"]
    assert "pH_CaCl2=5.5" in kd["note"]
    assert "organic_carbon=2.5" in kd["note"]

    for name in ("a", "b", "c"):
        record = rows[f"kd_ph_oc.{name}.Cd"]
        assert record["tier"] == "4"
        assert float(record["value"]) == pytest.approx(COEFFICIENTS[name])


# ----------------------------------------------------------------- 口径输入


def test_missing_ph_cacl2_column_errors(tmp_path: Path) -> None:
    config = make_case(tmp_path, soil=SOIL_NO_CACL2)

    with pytest.raises(ParameterSourceError) as excinfo:
        run_from_config(config)
    message = str(excinfo.value)
    assert "soil.ph_cacl2" in message
    assert "ph_cacl2" in message


def test_missing_organic_carbon_column_errors(tmp_path: Path) -> None:
    config = make_case(tmp_path, soil=SOIL_NO_OC)

    with pytest.raises(ParameterSourceError) as excinfo:
        run_from_config(config)
    message = str(excinfo.value)
    assert "soil.organic_carbon" in message
    assert "organic_carbon" in message


def test_ph_cacl2_falls_back_to_library(tmp_path: Path) -> None:
    config = make_case(
        tmp_path,
        soil=SOIL_NO_CACL2,
        extra_library=[
            {
                "key": "soil.ph_cacl2",
                "value": 5.5,
                "unit": "-",
                "confidence": "low",
                "source": "test fixture",
            }
        ],
    )
    result = run_from_config(config)
    rows = read_parameters(result.parameters_path)

    assert rows["soil.ph_cacl2"]["tier"] == "4"
    assert float(rows["kd.Cd"]["value"]) == pytest.approx(KD_ANCHOR, rel=1e-9)


def test_ph_cacl2_outside_calibration_range_warns(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    soil = SOIL.replace("5.5,2.5,0.35", "9.5,2.5,0.35")
    config = make_case(tmp_path, soil=soil)

    with caplog.at_level(logging.WARNING, logger="hmfms.cli"):
        run_from_config(config)
    assert "超出回归标定范围" in caplog.text


def test_ph_cacl2_at_range_edge_does_not_warn(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    soil = SOIL.replace("5.5,2.5,0.35", "8.6,2.5,0.35")
    config = make_case(tmp_path, soil=soil)

    with caplog.at_level(logging.WARNING, logger="hmfms.cli"):
        run_from_config(config)
    assert "超出回归标定范围" not in caplog.text


# ----------------------------------------------------------------- 配置互斥


def test_missing_coefficient_errors_with_key(tmp_path: Path) -> None:
    config = make_case(tmp_path, coefficients={"a": -0.94, "b": 0.51})

    with pytest.raises(ParameterSourceError) as excinfo:
        run_from_config(config)
    message = str(excinfo.value)
    assert "kd_ph_oc.c.Cd" in message
    assert "docs/parameters.md" in message


def test_ph_oc_rejects_labile_basis(tmp_path: Path) -> None:
    config = make_case(tmp_path, kd_basis="labile")

    with pytest.raises(ValidationError) as excinfo:
        run_from_config(config)
    message = str(excinfo.value)
    assert "ph_oc" in message and "total" in message


def test_kd_source_requires_enabled(tmp_path: Path) -> None:
    config = make_case(tmp_path, leaching_enabled=False)

    with pytest.raises(ValidationError) as excinfo:
        run_from_config(config)
    message = str(excinfo.value)
    assert "kd_source" in message and "enabled" in message


def test_kd_source_must_match_between_leaching_and_runoff(tmp_path: Path) -> None:
    config = make_case(tmp_path, runoff_enabled=True, runoff_source="fixed")

    with pytest.raises(ValueError) as excinfo:
        run_from_config(config)
    message = str(excinfo.value)
    assert "kd_source" in message and "不一致" in message
