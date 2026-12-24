"""田块配置与土壤剖面的数据模型。"""

from __future__ import annotations

from dataclasses import dataclass

from pydantic import BaseModel, ConfigDict, Field


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Location(_Strict):
    latitude: float = Field(ge=-90.0, le=90.0)
    longitude: float = Field(ge=-180.0, le=180.0)


class FieldConfig(_Strict):
    """田块属性。数据接线（哪份文件喂哪个过程）在 model.yaml，这里只管田块本身。"""

    field_id: str = Field(min_length=1)
    area_ha: float = Field(gt=0.0)
    location: Location
    notes: str | None = None


@dataclass(frozen=True)
class SoilLayer:
    """一层土壤。深度已换算为 m，容重为 kg·m⁻³，含量为 mg·kg⁻¹。

    ``ph`` 是 pH_H2O（水土比 2.5:1 水浸提，式 16 用）；``ph_cacl2`` 是 0.01 mol/L
    CaCl₂ 浸提值（式 19 用），两者**不可互换**（ADR-0013 §1）。

    ``clay_fraction`` 按**百分数**存储（12.0 表示 12%），名字沿用历史命名；
    式 16 的 ``log10(Clay%)`` 直接用它。``organic_carbon`` 也按百分数
    （2.5 表示 2.5%），与 ``organic_matter``（有机质）不是同一个量。
    """

    layer_id: int
    top_m: float
    bottom_m: float
    bulk_density_kg_m3: float
    ph: float
    organic_matter: float
    clay_fraction: float
    cec: float
    # 可选列（ADR-0013）：未提供时为 None，用到时才按需回落参数库/报错。
    ph_cacl2: float | None = None
    organic_carbon: float | None = None

    @property
    def thickness_m(self) -> float:
        return self.bottom_m - self.top_m


@dataclass(frozen=True)
class SoilProfile:
    """整份剖面。

    ``initial_mg_kg`` 始终保持「元素 → 土层 → 含量」两层结构；
    即使只有一层，也不得压平成 ``元素 → 含量``（T02 验收标准）。
    """

    layers: tuple[SoilLayer, ...]
    initial_mg_kg: dict[str, dict[int, float]]

    @property
    def layer_ids(self) -> tuple[int, ...]:
        return tuple(layer.layer_id for layer in self.layers)

    def layer(self, layer_id: int) -> SoilLayer:
        for layer in self.layers:
            if layer.layer_id == layer_id:
                return layer
        raise KeyError(f"剖面中不存在土层 {layer_id}")