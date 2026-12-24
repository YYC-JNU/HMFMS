"""pH 口径与有机碳的按需解析（ADR-0013）。

两个 pH 口径不可互换：

* ``ph``       —— pH_H2O（水土比 2.5:1 水浸提），式 16（``bcf_pH``）用；
* ``ph_cacl2`` —— 0.01 mol/L CaCl₂ 浸提，式 19（Kd 的 pH–OC 回归）用。

``organic_carbon`` 是 SOC，**按百分数**记（2.5 表示 2.5%）；``organic_matter`` 是
有机质，两者不是一回事，代码里不做 ``OM / 1.724`` 之类的换算。

`soil.csv` 的 `ph_cacl2` / `organic_carbon` 是可选列：装载期只在单元格有值时登记
溯源并留成数值，空/缺列时留 ``None``；真正用到（``kd_source: ph_oc`` /
``crop_uptake.mode: bcf_pH``）时才在这里按需回落参数库条目，仍没有就报错。
"""

from __future__ import annotations

import logging
from dataclasses import replace

from hmfms.config.field import SoilLayer, SoilProfile
from hmfms.config.models import SoilConversionsConfig
from hmfms.parameters.resolver import ParameterRequest, ParameterResolver

logger = logging.getLogger(__name__)

SOIL_DOC = "docs/parameters.md §2（土壤属性与初始含量）"
PH_CACL2_KEY = "soil.ph_cacl2"
ORGANIC_CARBON_KEY = "soil.organic_carbon"

# 显式换算（ADR-0014）。系数一律来自参数库，src 里没有数值。
PH_H2O_TO_CACL2 = "h2o_to_cacl2"
OC_FROM_OM = "from_organic_matter"
PH_CONVERSION_A_KEY = "soil.ph_conversion.a"
PH_CONVERSION_B_KEY = "soil.ph_conversion.b"
OM_TO_OC_KEY = "soil.om_to_oc"
PH_CONVERSION_CHOICE_KEY = "soil.ph_conversion"
OC_CONVERSION_CHOICE_KEY = "soil.organic_carbon_conversion"


def _require(
    *,
    value: float | None,
    key: str,
    context: str,
    suggestions: tuple[str, ...],
    resolver: ParameterResolver,
) -> float:
    if value is not None:
        return value
    return resolver.resolve(
        ParameterRequest(
            key=key,
            unit="-",
            dimension="dimensionless",
            doc_section=SOIL_DOC,
            context=context,
            suggestions=suggestions,
        )
    )


def ph_cacl2(layer: SoilLayer, resolver: ParameterResolver, *, context: str) -> float:
    """0.01 mol/L CaCl₂ 浸提的 pH（式 19 用）。不做任何从 pH_H2O 的换算。"""
    return _require(
        value=layer.ph_cacl2,
        key=PH_CACL2_KEY,
        context=context,
        suggestions=(
            "在 soil.csv 增加 ph_cacl2 列（0.01 mol/L CaCl₂ 浸提；"
            "水浸提的 ph 不可换算，ADR-0013 §1）",
            f"或在参数库中新增键 {PH_CACL2_KEY!r}，unit 写 '-' 并写明测定方法",
        ),
        resolver=resolver,
    )


def organic_carbon(
    layer: SoilLayer, resolver: ParameterResolver, *, context: str
) -> float:
    """土壤有机碳 SOC，按百分数（2.5 表示 2.5%）；必须 > 0（回归里要取 log10）。"""
    value = _require(
        value=layer.organic_carbon,
        key=ORGANIC_CARBON_KEY,
        context=context,
        suggestions=(
            "在 soil.csv 增加 organic_carbon 列（按百分数写，2.5 表示 2.5%；"
            "organic_matter 是有机质，不能直接代）",
            f"或在参数库中新增键 {ORGANIC_CARBON_KEY!r}，unit 写 '-' 并写明来源",
        ),
        resolver=resolver,
    )
    if value <= 0.0:
        raise ValueError(
            f"{context} 的 organic_carbon={value} 必须 > 0：式 19 / 式 16 里要取 log10，"
            "且按百分数记（2.5 表示 2.5%）。"
        )
    return value


def _convert_ph(
    layer: SoilLayer, resolver: ParameterResolver
) -> SoilLayer:
    """`pH_H2O = a·pH_CaCl2 + b` 反解出 `pH_CaCl2 = (pH_H2O − b) / a`（ADR-0014）。"""
    if layer.ph_cacl2 is not None:
        raise ValueError(
            "已启用 inputs.soil.conversions.ph: h2o_to_cacl2，"
            "但 soil.csv 的 ph_cacl2 列也有实测值。两者只能留一个："
            "删掉换算开关，或清空 ph_cacl2 列。"
        )
    context = "pH_H2O → pH_CaCl2 的线性换算（inputs.soil.conversions.ph）"
    suggestions = (
        f"在参数库中新增键 {PH_CONVERSION_A_KEY!r} 与 {PH_CONVERSION_B_KEY!r}，"
        "写明回归出处与适用 pH/土类范围",
        "若没有可引用的换算关系，把 conversions.ph 改为 none，并在 soil.csv 直接给 ph_cacl2 列",
    )
    a = resolver.resolve(
        ParameterRequest(
            key=PH_CONVERSION_A_KEY,
            unit="-",
            dimension="dimensionless",
            doc_section=SOIL_DOC,
            context=f"{context}：斜率 a（pH_H2O = a·pH_CaCl2 + b）",
            suggestions=suggestions,
        )
    )
    b = resolver.resolve(
        ParameterRequest(
            key=PH_CONVERSION_B_KEY,
            unit="-",
            dimension="dimensionless",
            doc_section=SOIL_DOC,
            context=f"{context}：截距 b（pH_H2O = a·pH_CaCl2 + b）",
            suggestions=suggestions,
        )
    )
    if a <= 0.0:
        raise ValueError(
            f"pH 换算的斜率 a={a} 必须为正：pH_H2O 应随 pH_CaCl2 单调递增，"
            "且 a=0 无法反解。请检查参数库条目。"
        )
    value = (layer.ph - b) / a
    resolver.record_choice(
        key=PH_CONVERSION_CHOICE_KEY,
        choice=PH_H2O_TO_CACL2,
        source="model.yaml:inputs.soil.conversions.ph",
        note=f"ph={PH_H2O_TO_CACL2}；pH_CaCl2 = (pH_H2O − b) / a；a={a:g}；b={b:g}",
    )
    resolver.record_derived(
        key=PH_CACL2_KEY,
        value=value,
        dimension="dimensionless",
        source="pH_H2O = a·pH_CaCl2 + b 反解（ADR-0014）",
        note=f"pH_H2O={layer.ph:g}；a={a:g}；b={b:g}",
    )
    return replace(layer, ph_cacl2=value)


def _convert_organic_carbon(
    layer: SoilLayer, resolver: ParameterResolver
) -> SoilLayer:
    """`OC = k · OM`（ADR-0014）；k 来自参数库 ``soil.om_to_oc``。"""
    if layer.organic_carbon is not None:
        raise ValueError(
            "已启用 inputs.soil.conversions.organic_carbon: from_organic_matter，"
            "但 soil.csv 的 organic_carbon 列也有实测值。两者只能留一个："
            "删掉换算开关，或清空 organic_carbon 列。"
        )
    k = resolver.resolve(
        ParameterRequest(
            key=OM_TO_OC_KEY,
            unit="-",
            dimension="dimensionless",
            doc_section=SOIL_DOC,
            context="有机质 → 有机碳的换算系数 k（OC = k·OM）",
            suggestions=(
                f"在参数库中新增键 {OM_TO_OC_KEY!r}，写明来源与适用土类/区域",
                "若没有可引用的比值，把 conversions.organic_carbon 改为 none，"
                "并在 soil.csv 直接给 organic_carbon 列",
            ),
        )
    )
    if not 0.0 < k <= 1.0:
        raise ValueError(
            f"OM→OC 换算系数 k={k} 必须在 (0, 1] 内：它是 OC/OM 的比值"
            "（例如 0.665），不是 OM/OC（1.504）也不是百分数。"
        )
    value = k * layer.organic_matter
    resolver.record_choice(
        key=OC_CONVERSION_CHOICE_KEY,
        choice=OC_FROM_OM,
        source="model.yaml:inputs.soil.conversions.organic_carbon",
        note=f"organic_carbon={OC_FROM_OM}；OC = k·OM；k={k:g}",
    )
    resolver.record_derived(
        key=ORGANIC_CARBON_KEY,
        value=value,
        dimension="dimensionless",
        source="OC = k·OM（ADR-0014）",
        note=f"organic_matter={layer.organic_matter:g}%；k={k:g}",
    )
    return replace(layer, organic_carbon=value)


def apply_soil_conversions(
    profile: SoilProfile,
    conversions: SoilConversionsConfig,
    resolver: ParameterResolver,
) -> SoilProfile:
    """装载期一次完成 `inputs.soil.conversions` 声明的换算（ADR-0014）。

    未启用时原样返回；启用时逐层换算并写入新的 ``SoilProfile``，
    同时记 choice 行与 derived 行。与实测列冲突会报错（不静默覆盖）。
    """
    if conversions.ph == "none" and conversions.organic_carbon == "none":
        return profile

    layers: list[SoilLayer] = []
    for layer in profile.layers:
        if conversions.ph == PH_H2O_TO_CACL2:
            layer = _convert_ph(layer, resolver)
        if conversions.organic_carbon == OC_FROM_OM:
            layer = _convert_organic_carbon(layer, resolver)
        layers.append(layer)

    logger.warning(
        "已按 inputs.soil.conversions 做土壤属性换算（ph=%s；organic_carbon=%s）。"
        "换算为经验关系，系数与代入值见 resolved_parameters.csv，适用条件见库条目的 applicability。",
        conversions.ph,
        conversions.organic_carbon,
    )
    return SoilProfile(layers=tuple(layers), initial_mg_kg=profile.initial_mg_kg)
