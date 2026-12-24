# minimal-ph：pH 依赖参数的最小算例

**用途**：用 10 天、单元素、单层的数据，验证两个 pH 依赖参数：

- **式 19**：`log10 Kd = a + b·pH_CaCl2 + c·log10(OC%)`（`leaching.kd_source: ph_oc`）；
- **式 16**：`log10 BCF = α + β·pH + γ·log10(Clay%) + δ·log10(SOC%) + η·log10(CEC)`（`crop_uptake.mode: bcf_pH`）。

**这不是任何田块的预测值。** 土壤属性是刻意选定的：`ph_cacl2 = 5.5`、`organic_carbon = 2.5%`
正好落在 `PARAMS_SOURCE.md` §5.2.1 的锚点上（Kd = 151.14 L/kg），便于手算复核。

---

## 1. 运行

```powershell
python -m hmfms run examples/minimal-ph/model.yaml
```

预期末行：

```text
Cd: 期末储量 {1: 90.80537351831805} mg/m2；累积输入 0 mg/m2；累积输出 0.194626 mg/m2；闭合误差 -1.12e-14 mg/m2
```

首行元信息：`# schema_version=5 fingerprint=bad5acbbeb557348 frequency=daily`

---

## 2. 文件

```text
minimal-ph/
├─ model.yaml                     # 时间、元素、气象与收获事件接线
├─ field.yaml                     # 田块坐标（必填）
├─ soil.csv                       # 含新增两列 ph_cacl2、organic_carbon
├─ weather.csv                    # 前 8 天 P=10/ET=4；后 2 天 P=0/ET=4
├─ elements/Cd.yaml               # kd_source: ph_oc；crop_uptake.mode: bcf_pH
├─ management/harvest_events.csv  # 第 10 天收水稻籽粒 6700 kg/ha
└─ defaults/params.yaml           # 式 19 的 3 个系数 + 式 16 的 5 个系数
```

---

## 3. 输入假设（每条都要能追溯）

| 输入 | 取值 | 性质 | 说明 |
|---|---|---|---|
| `ph`（水浸提，式 16 用） | 6.2 | **示例构造** | 与 `ph_cacl2` 差 0.7，符合水浸提偏高的常见幅度 |
| `ph_cacl2`（0.01 M CaCl₂，式 19 用） | 5.5 | **锚点值** | `PARAMS_SOURCE.md` §5.2.1 表里的 5.5 → Kd 151 |
| `organic_carbon`（SOC，%） | 2.5 | **锚点值** | 同上表 OC 2.5% |
| `organic_matter`（有机质，%） | 4.31 | 仅为填满必需列 | = 2.5 × 1.724；式 19/16 **不用它** |
| `clay`（%）、`cec` | 12.0、193 | 借用 `PARAMS_SOURCE.md` §13.4 | 祁阳稻田均值量级 |
| `kd_ph_oc.{a,b,c}.Cd` | −0.94 / 0.51 / 0.79 | **文献值（F）** | Six & Smolders 2014 Model 5 |
| `bcf_ph.{alpha…eta}.rice.grain.Cd` | 3.39 / −0.36 / 0.20 / −0.27 / −0.75 | **文献值（F）** | J. Hazard. Mater. 2025 Table S5 |
| 降水 / 蒸散 | 10 / 4 mm·d⁻¹（前 8 天） | **示例构造** | 只为让下渗 = 6 mm·d⁻¹ |
| 籽粒产量 | 6700 kg·ha⁻¹ | 借用 §13.6 | 第 10 天一次收获，`removal_fraction = 1` |
| `hydrology.runoff_fraction` | 未配置 | — | 没有径流，下渗量 = 降水盈余（**上限**） |

---

## 4. 手算复核

土壤质量 `1300 × 0.2 = 260 kg·m⁻²`；初始储量 `0.35 × 260 = 91 mg·m⁻²`。

### 4.1 式 19 → Kd（装载期一次算出）

```text
log10 Kd = −0.94 + 0.51×5.5 + 0.79×log10(2.5)
         = −0.94 + 2.805 + 0.31437 = 2.17937
Kd       = 151.1376 L/kg
```

### 4.2 式 16 → BCF（第 10 天收获事件）

```text
log10 BCF = 3.39 + (−0.36)(6.2) + (0.20)log10(12.0)
                + (−0.27)log10(2.5) + (−0.75)log10(193)
          = 3.39 − 2.232 + 0.21584 − 0.10744 − 1.71417 = −0.44778
BCF       = 0.356635
```

### 4.3 第 1 天（P=10, ET=4 → 下渗 6 mm）

```text
C_sol   = C_total / Kd = 0.35 / 151.1376 = 2.31577e-3 mg/L
淋溶    = 6 × 2.31577e-3 = 0.0138946 mg·m⁻²·d⁻¹
第 1 天末含量 = 0.35 − 0.0138946 / 260 = 0.34994656 mg/kg
```

第 9–10 天 P=0、ET=4 → 盈余为 0 → 淋溶为 0。

### 4.4 第 10 天（收获）

```text
收获 = 6700 × 0.356635 × C(第 10 天初) / 10000
     = 6700 × 0.356635 × 0.34957270 / 10000 = 0.0835289 mg·m⁻²·d⁻¹
```

### 4.5 10 天汇总

```text
期末储量  90.8053735 mg/m²
期末含量  0.3492514 mg/kg
累积输出  0.1946265 mg/m²（淋溶 0.1111 + 收获 0.0835）
闭合残差  ~1e-14 mg/m²
```

---

## 5. 溯源表里看什么

`output/resolved_parameters.csv` 中有三类行：

| key | tier | 说明 |
|---|---|---|
| `soil.ph_cacl2` / `soil.organic_carbon` | 2 `local-measured` | 来自 `soil.csv:2` |
| `kd_source.Cd` | 2 `local-config`（choice） | note 写 `kd_source=ph_oc` |
| `kd_ph_oc.{a,b,c}.Cd`、`bcf_ph.*.rice.grain.Cd` | 4 `literature-default` | 系数及其出处 |
| `kd.Cd`、`bcf.rice.grain.Cd` | 5 `derived` | **算出来的数**，source 写公式、note 写代入的输入 |

---

## 6. 三个必须注意的口径

1. **两个 pH 不能互换**：`ph` 是水浸提（式 16 用），`ph_cacl2` 是 CaCl₂ 浸提（式 19 用）。
   把水浸提 pH 代进式 19 会让 Kd 高估约 1.8–3.2 倍。
2. **`organic_carbon` 不是 `organic_matter`**：前者按百分数写 SOC（2.5 表示 2.5%），
   两者相差约 1.724 倍；代码不做换算（ADR-0013 §1）。
3. **没开的东西不参与**：本算例未配置 `hydrology.runoff_fraction`，下渗量是降水盈余全量，
   因此淋溶是**上限**；`erosion`、`runoff` 也是关闭的。

---

## 7. 改成自己的算例

1. 用实测的 `ph_cacl2`（0.01 M CaCl₂）与 `organic_carbon`（%）替换 `soil.csv` 的两列；
2. 把 `defaults/params.yaml` 的系数换成适合自己区域的来源（Pb、其它作物目前没有文献系数，
   需要自备；不提供就报错，不会退回固定值）；
3. 若只有水浸提 `ph` 与 `organic_matter`：在 `model.yaml` 的 `inputs.soil` 加
   `conversions: {ph: h2o_to_cacl2, organic_carbon: from_organic_matter}`，并在参数库给出
   `soil.ph_conversion.a/b` 与 `soil.om_to_oc`（候选来源见 `PARAMS_SOURCE.md` §15）；
4. 若要保留固定 Kd/BCF：把 `elements/Cd.yaml` 的 `kd_source` 改回 `fixed`
   （并给出 `kd.Cd`）、`crop_uptake.mode` 改回 `concentration` 或 `bcf`；
5. 想同时看溶解态径流：加 `runoff.enabled: true`、`runoff.kd_source: ph_oc`（必须一致）
   与 `hydrology.runoff_fraction`（0–1，无默认值）。
