"""T19 验收测试：土壤属性显式换算（LIT-1 / LIT-2，ADR-0014）。

- `ph: h2o_to_cacl2`：用 `pH_H2O = a·pH_CaCl2 + b` 反解（例：李朝英 2021 的
  a=0.986、b=1.018，R²=0.990，n=21，广西人工林土 pH 4–9）；
- `organic_carbon: from_organic_matter`：`OC = k·OM`（例：刘虎 2023 的 k=0.665，
  R²=0.802，山西万荣 76 个农田样）。

系数只放在测试参数库里，`src/` 不含任何数值。
"""

from __future__ import annotations

import csv
import logging
import math
from pathlib import Path

import pytest
import yaml

from hmfms.cli import run_from_config
from hmfms.core.errors import ParameterSourceError

FIELD = "field_id: f\narea_ha: 1.0\nlocation:\n  latitude: 26.5\n  longitude: 111.8\n"
SOIL = (
    "layer_id,top,bottom,bulk_density,ph,organic_matter,clay,cec,initial_Cd\n"
    "1,0,20,1300,6.2,4.31,12.0,193,0.35\n"
)

PH_A = 0.986
PH_B = 1.018
OM_TO_OC = 0.665
KD_COEFFICIENTS = {"a": -0.94, "b": 0.51, "c": 0.79}

PH_CACL2 = (6.2 - PH_B) / PH_A
ORGANIC_CARBON = OM_TO_OC * 4.31
KD = 10 ** (
    KD_COEFFICIENTS["a"]
    + KD_COEFFICIENTS["b"] * PH_CACL2
    + KD_COEFFICIENTS["c"] * math.log10(ORGANIC_CARBON)
)
PERCOLATION = 10.0 - 4.0
START_CD = 0.35


def make_case(
    base: Path,
    *,
    soil: str = SOIL,
    conversions: dict | None = None,
    library: list[dict] | None = None,
    kd_source: str = "ph_oc",
) -> Path:
    base.mkdir(parents=True, exist_ok=True)
    (base / "soil.csv").write_text(soil, encoding="utf-8")
    (base / "field.yaml").write_text(FIELD, encoding="utf-8")
    (base / "weather.csv").write_text(
        "date,precipitation_mm,et_mm\n2020-01-01,10,4\n2020-01-02,10,4\n",
        encoding="utf-8",
    )

    if library is None:
        library = [
            {
                "key": f"kd_ph_oc.{name}.Cd",
                "value": value,
                "unit": "-",
                "confidence": "high",
                "source": "Six & Smolders 2014 Model 5（test fixture）",
            }
            for name, value in KD_COEFFICIENTS.items()
        ] + [
            {
                "key": "soil.ph_conversion.a",
                "value": PH_A,
                "unit": "-",
                "confidence": "low",
                "source": "李朝英 2021（test fixture）",
            },
            {
                "key": "soil.ph_conversion.b",
                "value": PH_B,
                "unit": "-",
                "confidence": "low",
                "source": "李朝英 2021（test fixture）",
            },
            {
                "key": "soil.om_to_oc",
                "value": OM_TO_OC,
                "unit": "-",
                "confidence": "low",
                "source": "刘虎 2023（test fixture）",
            },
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
                "leaching": {
                    "enabled": True,
                    "kd_basis": "total",
                    "kd_source": kd_source,
                },
            },
            sort_keys=False,
        ),
        encoding="utf-8",
    )

    soil_block: dict = {
        "file": "soil.csv",
        "units": {"depth": "cm", "bulk_density": "kg/m3", "concentration": "mg/kg"},
    }
    if conversions is not None:
        soil_block["conversions"] = conversions
    config = {
        "name": "soil-conversion-test",
        "version": "0.1.0",
        "time": {"start": "2020-01-01", "end": "2020-01-02", "timestep": "1D"},
        "elements": ["Cd"],
        "element_configs": {"Cd": "elements/Cd.yaml"},
        "field": "field.yaml",
        "inputs": {
            "soil": soil_block,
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


BOTH = {"ph": "h2o_to_cacl2", "organic_carbon": "from_organic_matter"}


# ----------------------------------------------------------- 端到端与手算


def test_converted_inputs_drive_kd_and_leaching(tmp_path: Path) -> None:
    config = make_case(tmp_path, conversions=BOTH)
    rows = read_daily(run_from_config(config).output_path)

    expected = PERCOLATION * START_CD / KD
    assert float(rows[0]["leaching_Cd_mg_m2_d"]) == pytest.approx(expected, rel=1e-12)


def test_conversion_rows_are_recorded(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.WARNING, logger="hmfms.parameters.soil"):
        result = run_from_config(make_case(tmp_path, conversions=BOTH))
    rows = read_parameters(result.parameters_path)

    ph = rows["soil.ph_cacl2"]
    assert ph["tier"] == "5" and ph["tier_label"] == "derived"
    assert float(ph["value"]) == pytest.approx(PH_CACL2, rel=1e-9)
    assert "pH_H2O=6.2" in ph["note"]
    assert "a=0.986" in ph["note"] and "b=1.018" in ph["note"]

    oc = rows["soil.organic_carbon"]
    assert oc["tier"] == "5" and oc["tier_label"] == "derived"
    assert float(oc["value"]) == pytest.approx(ORGANIC_CARBON, rel=1e-9)
    assert "organic_matter=4.31" in oc["note"]
    assert "k=0.665" in oc["note"]

    choice = rows["soil.ph_conversion"]
    assert choice["dimension"] == "choice"
    assert "h2o_to_cacl2" in choice["note"]
    oc_choice = rows["soil.organic_carbon_conversion"]
    assert "from_organic_matter" in oc_choice["note"]

    assert "已按 inputs.soil.conversions 做土壤属性换算" in caplog.text


def test_kd_uses_converted_values(tmp_path: Path) -> None:
    result = run_from_config(make_case(tmp_path, conversions=BOTH))
    rows = read_parameters(result.parameters_path)

    assert float(rows["kd.Cd"]["value"]) == pytest.approx(KD, rel=1e-9)


# ------------------------------------------------------------- 冲突与缺失


def test_conflict_with_measured_ph_cacl2_errors(tmp_path: Path) -> None:
    soil = (
        "layer_id,top,bottom,bulk_density,ph,organic_matter,clay,cec,"
        "ph_cacl2,initial_Cd\n"
        "1,0,20,1300,6.2,4.31,12.0,193,5.5,0.35\n"
    )
    config = make_case(tmp_path, soil=soil, conversions=BOTH)

    with pytest.raises(ValueError) as excinfo:
        run_from_config(config)
    message = str(excinfo.value)
    assert "ph_cacl2" in message and "只能留一个" in message


def test_conflict_with_measured_organic_carbon_errors(tmp_path: Path) -> None:
    soil = (
        "layer_id,top,bottom,bulk_density,ph,organic_matter,clay,cec,"
        "organic_carbon,initial_Cd\n"
        "1,0,20,1300,6.2,4.31,12.0,193,2.5,0.35\n"
    )
    config = make_case(tmp_path, soil=soil, conversions=BOTH)

    with pytest.raises(ValueError) as excinfo:
        run_from_config(config)
    message = str(excinfo.value)
    assert "organic_carbon" in message and "只能留一个" in message


def test_missing_ph_conversion_coefficient_errors(tmp_path: Path) -> None:
    library = [
        {
            "key": "soil.ph_conversion.b",
            "value": PH_B,
            "unit": "-",
            "confidence": "low",
            "source": "test fixture",
        }
    ]
    config = make_case(
        tmp_path,
        conversions={"ph": "h2o_to_cacl2"},
        library=library,
        kd_source="fixed",
    )

    with pytest.raises(ParameterSourceError) as excinfo:
        run_from_config(config)
    message = str(excinfo.value)
    assert "soil.ph_conversion.a" in message
    assert "docs/parameters.md" in message


def test_missing_om_to_oc_errors(tmp_path: Path) -> None:
    library = [
        {
            "key": "soil.om_to_oc",
            "value": 0.0,
            "unit": "-",
            "confidence": "low",
            "source": "test fixture",
        }
    ]
    config = make_case(
        tmp_path,
        conversions={"organic_carbon": "from_organic_matter"},
        library=library,
        kd_source="fixed",
    )
    # 0.0 会被库加载，但定义域校验应报错（(0, 1]）
    with pytest.raises(ValueError) as excinfo:
        run_from_config(config)
    message = str(excinfo.value)
    assert "om_to_oc" in message or "换算系数" in message


def test_missing_om_to_oc_key_errors(tmp_path: Path) -> None:
    config = make_case(
        tmp_path,
        conversions={"organic_carbon": "from_organic_matter"},
        library=[],
        kd_source="fixed",
    )

    with pytest.raises(ParameterSourceError) as excinfo:
        run_from_config(config)
    assert "soil.om_to_oc" in str(excinfo.value)


@pytest.mark.parametrize("factor", [1.504, -0.665, 6.65])
def test_om_to_oc_must_be_a_ratio_in_zero_one(tmp_path: Path, factor: float) -> None:
    library = [
        {
            "key": "soil.om_to_oc",
            "value": factor,
            "unit": "-",
            "confidence": "low",
            "source": "test fixture",
        }
    ]
    config = make_case(
        tmp_path,
        conversions={"organic_carbon": "from_organic_matter"},
        library=library,
        kd_source="fixed",
    )

    with pytest.raises(ValueError) as excinfo:
        run_from_config(config)
    assert "(0, 1]" in str(excinfo.value)


def test_non_positive_ph_slope_rejected(tmp_path: Path) -> None:
    library = [
        {
            "key": "soil.ph_conversion.a",
            "value": 0.0,
            "unit": "-",
            "confidence": "low",
            "source": "test fixture",
        },
        {
            "key": "soil.ph_conversion.b",
            "value": PH_B,
            "unit": "-",
            "confidence": "low",
            "source": "test fixture",
        },
    ]
    config = make_case(
        tmp_path,
        conversions={"ph": "h2o_to_cacl2"},
        library=library,
        kd_source="fixed",
    )

    with pytest.raises(ValueError) as excinfo:
        run_from_config(config)
    assert "斜率" in str(excinfo.value)


# ------------------------------------------------------------------ 指纹


def test_inactive_conversions_do_not_change_fingerprint(tmp_path: Path) -> None:
    """全 none 的换算块不计入指纹（否则 schema 加默认字段会让旧配置指纹漂移）。"""
    kd_library = [
        {
            "key": "kd.Cd",
            "value": 300.0,
            "unit": "L/kg",
            "confidence": "low",
            "source": "test fixture",
        }
    ]
    plain = run_from_config(
        make_case(tmp_path / "a", library=kd_library, kd_source="fixed")
    )
    explicit_none = run_from_config(
        make_case(
            tmp_path / "b",
            conversions={"ph": "none", "organic_carbon": "none"},
            library=kd_library,
            kd_source="fixed",
        )
    )

    assert plain.config_fingerprint == explicit_none.config_fingerprint

