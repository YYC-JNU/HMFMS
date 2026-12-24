# 默认参数与来源

本文件列出随仓库提供的默认参数，以及必须由用户自行提供的参数。

三条规则：

1. **每条默认值都有出处**。参数库中 `source` 为空的条目会被忽略并告警。
2. **默认值只是起点**。任何正式模拟都应当用本地实测值覆盖它们。
3. **单位与口径必须对齐**。同一份文献里的数值换个口径就可能差一个数量级，见文末的"口径提示"。

---

## 1. 随仓库提供的默认值

`examples/minimal/defaults/soil_params.yaml` 中的条目：

| 参数键 | 默认值 | 单位 | 适用条件 | 来源 |
|---|---|---|---|---|
| `soil.ph` | 6.62 | — | 湖南祁阳稻田，n = 56，2019 | J. Hazard. Mater. 2025, 499:140030, Table S4 |
| `fert.compound_npk.Cd` | 1.31 | mg/kg | 湖南祁阳，NPK 复合肥 | 同上, Table S2 |
| `fert.pig_manure.Cd` | 1.63 | mg/kg | 湖南祁阳，猪粪（鲜重） | 同上, Table S2 |
| `crop.rice.grain.Cd` | 0.25 | mg/kg | 湖南祁阳稻田稻米 | 同上, Table S4 |
| `crop.rice.straw.Cd` | 0.78 | mg/kg | 湖南祁阳稻田秸秆 | 同上, Table S4 |
| `irr.canal.Cd` | 0.00013 | mg/L | 浙江稻区地表水（= 0.13 μg/L） | Fu et al. 2021, J. Hazard. Mater. 412:125203，引述 Shi et al. 2019 |

> 这些值只用于让示例算例能跑起来，**不代表任何具体田块**。

## 2. 必须由用户提供的参数

以下参数没有随附默认值——它们要么田块特异，要么公开数据不足以支撑一个可信的默认值。
缺失时模型会报错并指出键名与位置，不会静默取 0。

| 参数键 | 含义 | 为什么没有默认值 |
|---|---|---|
| `soil.bulk_density` | 容重（kg·m⁻³） | 田块特异，建议直接填入土壤三普或剖面实测 |
| `soil.organic_matter` / `soil.clay` / `soil.cec` | 有机质、黏粒、CEC | 同上 |
| `soil.initial.<元素>` | 土壤初始含量（mg·kg⁻¹） | 只能来自实测 |
| `fert.<品类>.Pb` | 肥料 Pb 含量 | 品类间差异达数十倍，给单一值会误导 |
| `crop.<作物>.<器官>.Pb` | 作物器官 Pb 含量 | 同上 |
| `bcf.<作物>.<器官>.<元素>` | 富集系数（器官 mg/kg ÷ 土壤 mg/kg） | 田间与盆栽值差 1–2 个数量级；仅当该元素切到 `bcf` 模式时需要 |
| `irr.<水源>.Pb` | 灌溉水 Pb 浓度 | 缺乏可核验的区域调查值 |
| `kd.<元素>` | 土壤-水分配系数（L·kg⁻¹） | 三种口径（labile / 全量 / 全固相）相差两个数量级，给默认值等于替用户选口径（ADR-0011）；淋溶与径流共用 |
| `f_exch.<元素>` | 可交换态占全量比例（BCR F1） | 仅在 `kd_basis: labile` 时需要；与 DTPA 提取比例不是同一口径 |
| `soil.ph_cacl2` | 0.01 mol/L CaCl₂ 浸提的 pH（式 19 用） | 只在 `kd_source: ph_oc` 时需要；与水浸提 pH 差 0.5–1.0，**不可换算**（ADR-0013 §1） |
| `soil.organic_carbon` | 土壤有机碳 SOC（**百分数**，2.5 表示 2.5%） | 只在 `ph_oc` / `bcf_pH` 时需要；`organic_matter` 是有机质，相差约 1.724 倍，代码不换算 |
| `kd_ph_oc.a.<元素>` / `kd_ph_oc.b.<元素>` / `kd_ph_oc.c.<元素>` | 式 19 的三个回归系数 | 目前只有 Cd 有文献值（§2.4）；其它元素需自备来源，缺失即报错 |
| `bcf_ph.{alpha,beta,gamma,delta,eta}.<作物>.<器官>.<元素>` | 式 16 的五个回归系数 | 目前只有水稻 Cd 有文献值（§2.4）；按（作物, 器官, 元素）显式给，不做回退 |
| `hydrology.runoff_fraction` | 地表径流占降水盈余的比例（0–1） | 中国农田径流系数随地形、土壤、降雨强度可差一个量级，没有可引用的默认值（ADR-0012） |
| `erosion.rate` | 土壤侵蚀速率（t·ha⁻¹·a⁻¹） | 区域间差两个数量级：稻田取南方红壤 1–6，套用黄土高原 68–126 会放大约 20–100 倍 |
| `erosion.er.<元素>` | 侵蚀富集比 ER | Cd 无中国实测值；3.98 是 Cr/Cu/Pb/Ni 通用值，不得声称是 Cd 实测（`PARAMS_SOURCE.md` §5.4） |
| `k_loss` | 综合损失系数（d⁻¹） | 经验项，只能由本地观测率定 |

### 2.1 切换到 BCF 模式

默认的吸收模式是 `concentration`（器官含量取固定值）。要让某个元素的器官含量随土壤含量变化，
在 `model.yaml` 里为该元素指向一个元素配置文件：

```yaml
elements:
  - Cd
  - Pb
element_configs:
  Cd: elements/Cd.yaml          # 只有 Cd 切到 BCF；Pb 保持 concentration
```

```yaml
# elements/Cd.yaml
element: Cd
crop_uptake:
  mode: bcf                     # concentration | bcf | bcf_pH，三选一
  basis: total                  # v1 只支持 total；available 会报错
```

然后在参数库里给出 `bcf.rice.grain.Cd` 等条目，或在收获事件表用 `Cd_bcf_override` 列覆盖。
同一元素同时写两种模式、或使用 `basis: available`，都会在装载期直接报错。
注意 v1 的 BCF 只作用于收获表；秸秆表仍按 `crop.<作物>.<器官>.<元素>` 的固定浓度计算。

### 2.2 使用 NetCDF 沉降

格点 NetCDF 不需要先手工转 CSV：把 `format` 设为 `netcdf`，并给出维度名与变量名。

```yaml
inputs:
  deposition:
    file: grid.nc
    format: netcdf
    units: mg/m2/day
    dry_columns: {Cd: dry_dep_Cd}      # 元素 → 变量名
    wet_columns: {Cd: wet_dep_Cd}
    netcdf:
      cache: extracted.csv             # 提取产物
      time_dim: time
      lat_dim: latitude
      lon_dim: longitude
      time_variable: time
      latitude_variable: latitude
      longitude_variable: longitude
```

适配器按 `field.yaml` 的 `location` 做最近邻提取，并把单点序列写成与直接 CSV 完全
相同的格式。之后可以直接把 `format` 改为 `csv`、`file` 指向 `extracted.csv` 复用。
坐标超出网格范围、变量或维度缺失时，模型会直接报错并列出实际存在的名字与范围。

### 2.3 淋溶、径流与侵蚀

三个水文过程都需要**没有文献默认值**的参数，因此必须显式配置；
缺任何一个都会在装载期报 `ParameterSourceError`，不会静默取 0。

#### 2.3.1 气象与水量分配

```yaml
inputs:
  weather:
    file: weather.csv      # 必需列：date、precipitation_mm；可选列：et_mm
    units:
      precipitation: mm/day
      evapotranspiration: mm/day
    gap_policy: error      # error | interpolate
    magnitude_check:
      precipitation: {min: 0.0, max: 200.0}

hydrology:
  runoff_fraction: 0.2     # 0–1；启用 runoff 时必须给，且不能与 runoff 分离
```

- 当日：`excess = max(0, P + I − ET)`，`Q_runoff = runoff_fraction × excess`，
  `q_leach = excess − Q_runoff`。
- 未配置 `hydrology` 时按 0 处理（全部下渗），这是只做淋溶时的行为。
- 启用 `runoff` 却没给比例、或给了比例却没有元素启用 `runoff`，都会报错。

#### 2.3.2 元素开关

```yaml
# elements/Cd.yaml
element: Cd
leaching:
  enabled: true
  kd_basis: total          # total | labile
runoff:
  enabled: true
  kd_basis: total          # 必须与 leaching 一致（Kd 是元素属性）
erosion:
  enabled: true
```

#### 2.3.3 参数库

```yaml
parameters:
  - key: kd.Cd
    value: 151
    unit: L/kg
    applicability: "全量口径；pH_CaCl2 5.5、OC 2.5% 的农田（Six & Smolders 2014 Model 5 换算）"
    source: "Six & Smolders 2014, Sci. Total Environ. 485-486:319-328, Table 4 / Eq.(5)"

  - key: erosion.rate
    value: 1.07
    unit: t/ha/a
    applicability: "浙江红壤 8–15°，等高耕作，14 年定位小区"
    source: "水建国等，中国农业科学 36 卷（PARAMS_SOURCE.md §5.4）"

  - key: erosion.er.Cd
    value: 1.0
    unit: "-"
    applicability: "保守取 1.0；Cd 无中国实测 ER，敏感性建议 1–4"
    source: "PARAMS_SOURCE.md §5.4（3.98 为 Cr/Cu/Pb/Ni 通用值，非 Cd 实测）"
```

规则：

- `kd_basis: total` 时 `f_exch = 1`；`labile` 时还须给 `f_exch.<元素>`，
  写**比例**（0.08）而不是百分数（8）。
- `runoff` 只记**溶解态**；随泥沙流失的颗粒态记在 `erosion` 列，
  两列不能相加（ADR-0012）。
- `erosion.rate` 按年值均匀摊到每日：年总量严格等于该速率，
  但单次暴雨事件无法解释。稻田取南方红壤 1–6，禁止套用黄土高原 68–126。
- 侵蚀不依赖气象；只有 `leaching` / `runoff` 需要 `inputs.weather`。
- 蒸散列整列缺失时按 0 处理并警告；降水缺日按 `gap_policy` 报错或插值。

### 2.4 pH 依赖参数（式 19 的 Kd、式 16 的 `bcf_pH`）

默认关闭。开启后 Kd / BCF 不再是手填常数，而是由土壤属性算出（ADR-0013）。

**新增两列（`soil.csv`，可选）**

| 列 | 含义 | 写法 |
|---|---|---|
| `ph_cacl2` | 0.01 mol/L CaCl₂ 浸提的 pH（式 19 用） | `5.5` |
| `organic_carbon` | SOC（式 19、式 16 用） | **百分数**，`2.5` 表示 2.5% |

`ph` 列解释为 pH_H2O（水土比 2.5:1，式 16 用）。这两列也可在参数库给
`soil.ph_cacl2` / `soil.organic_carbon`；都没有就报错，**不做任何换算**（除非显式开启下一节的 `conversions`）。

**显式换算（`inputs.soil.conversions`，默认 `none`；ADR-0014 / T19）**

```yaml
inputs:
  soil:
    file: soil.csv
    conversions:
      ph: h2o_to_cacl2                    # 用 pH_H2O = a·pH_CaCl2 + b 反解；需下方两系数
      organic_carbon: from_organic_matter # OC = k·OM；需下方 k
```

| 系数键 | 含义 | 取值要求 | 可用来源（详见 `PARAMS_SOURCE.md` §15） |
|---|---|---|---|
| `soil.ph_conversion.a` / `.b` | `pH_H2O = a·pH_CaCl2 + b` | `a > 0` | 候选（互相冲突，按土壤/盐分选，见 `PARAMS_SOURCE.md` §15.1）：① 李朝英 2021：**0.986 / 1.018**（21 个人工林土，pH 4–9，`F`）；② 王嫒华 2014（0 g/kg）：**1.1635 / −0.4646**（4 类农田土合并，`F`）；③ 王嫒华 2014（6.9 g/kg）：**1.0861 / −0.4197**（积盐农田）；④ **1 / 0.54**（`pH_CaCl2=pH_H2O−0.54`，Mi 2025 转引，`A`） |
| `soil.om_to_oc` | `OC = k·OM`（OC/OM 比值） | `0 < k ≤ 1` | 刘虎 2023：0.665（万荣农田，`F`）；或 1/1.724=0.580（国家监测实践）；综述中位 1/1.9=0.526（Pribyl 2010） |

- 启用换算时 `soil.csv` 的 `ph_cacl2` / `organic_carbon` 必须为空或缺列；两者都写会报错（不静默覆盖）。
- 换算结果记 `derived` 行（note 写代入的 pH、OM 与系数）；只做线性近似，
  **ΔpH 随 pH 与可溶盐变化**，选系数必须写明适用土类/区域。
- 只支持 `h2o_to_cacl2`；反方向请手工换算后写入 `ph` 列。
- 关闭时（默认）整块不计入配置指纹，旧配置的指纹不变。

**元素配置**

```yaml
# elements/Cd.yaml
element: Cd
leaching:
  enabled: true
  kd_basis: total          # ph_oc 只能配 total
  kd_source: ph_oc         # fixed（默认）| ph_oc
runoff:
  enabled: true
  kd_basis: total
  kd_source: ph_oc         # 与 leaching 必须一致
crop_uptake:
  mode: bcf_pH             # concentration | bcf | bcf_pH
```

**参数库键（无默认值）**

| 键 | 公式 | 现有文献系数 |
|---|---|---|
| `kd_ph_oc.a.<元素>` / `.b.<元素>` / `.c.<元素>` | `log10 Kd = a + b·pH_CaCl2 + c·log10(OC%)` | Cd：−0.94 / 0.51 / 0.79（`PARAMS_SOURCE.md` §5.2.1，Model 5） |
| `bcf_ph.alpha.<作物>.<器官>.<元素>` | `α`（截距） | 水稻 Cd：3.39（籽粒）/ 3.86（秸秆） |
| `bcf_ph.beta.<作物>.<器官>.<元素>` | `β`（pH） | −0.36 |
| `bcf_ph.gamma.<作物>.<器官>.<元素>` | `γ`（log10 Clay%） | 0.20 |
| `bcf_ph.delta.<作物>.<器官>.<元素>` | `δ`（log10 SOC%） | −0.27 |
| `bcf_ph.eta.<作物>.<器官>.<元素>` | `η`（log10 CEC） | −0.75 |

来源：`PARAMS_SOURCE.md` §13.1（J. Hazard. Mater. 2025 Table S5）。

要点：

- 五个 BCF 系数全部按（作物, 器官, 元素）给；论文里跨器官共享的斜率在库里显式重复，
  不做"找不到就退到元素级"的回退。
- 目前只有 Cd（式 19）与水稻 Cd（式 16）有文献系数；其它元素/作物需自备来源，否则装载期报错。
- `ph_cacl2` 超出 3.0–8.6 时只**警告**（外推），不报错。
- `bcf_pH` 模式下不接受 `*_mg_kg_override` / `*_bcf_override` 覆盖列；有实测 BCF 请改用 `mode: bcf`。
- 溯源表用 tier `5 / derived` 记录算出来的 `kd.<元素>` 与 `bcf.<作物>.<器官>.<元素>`，
  `note` 写代入的 `pH_CaCl2 / pH / Clay / SOC / CEC`。
- 完整算例见 `examples/minimal-ph/`。

## 3. Cd 与 Pb 的量级参考

用于判断自己的输入是否在合理范围内（换算为日均通量）：

| 途径 | Cd | Pb | 说明 |
|---|---|---|---|
| 大气沉降 (mg·m⁻²·a⁻¹) | 0.06 – 0.84，全国均值 0.49 | 4.1 – 30.2，全国均值 20.6 | 分区域差异大，西北最低、四川盆地最高 |

来源：Land 2023, 12(6):1240, Table 3（2000–2021 中国 9 大区）。

作物吸收的文献区间跨度很大，取决于土壤是否为新近污染：

| 作物 | 器官 | 富集系数（器官 mg/kg ÷ 土壤 mg/kg） |
|---|---|---|
| 水稻 | 籽粒（盆栽，新加 Cd） | 0.30 – 1.11 |
| 水稻 | 籽粒（田间，老化后） | 0.007 – 0.13 |
| 小麦 | 籽粒（田间） | 0.03 – 0.40 |

来源：J. Integr. Agric. 2014（10.1016/S2095-3119(14)60926-6）；Ecotoxicol. Environ. Saf. 2022（10.1016/j.ecoenv.2022.114244）；Environ. Sci. 2020, 41(3):1482–1490。

**这两组相差一个数量级以上不是数据错误**，而是"新加入的 Cd"与"老化后的 Cd"在有效性上的真实差异。
用错会让作物移除量高估或低估十倍。建议用本地观测率定。

## 4. 口径提示

代入前请核对这四项，它们是最常见的错误来源：

1. **pH 的测定方法**。水浸提（水土比 2.5:1）与 0.01 mol/L CaCl₂ 浸提的数值差 0.5–1.0 个单位，
   不可互换。参数库的 `applicability` 字段应写明用的是哪一种。
2. **干重 / 鲜重**。作物器官与粪肥含量必须注明；两者可差 5–20 倍。
3. **CEC 的单位**。`cmol·kg⁻¹` 与 `meq·kg⁻¹` 数值相同，但与 `mmol·kg⁻¹` 不同。
4. **沉降是通量还是浓度**。`mg·m⁻²·d⁻¹` 是通量；`μg·L⁻¹` 是浓度，需要乘以降水量才能得到通量。
5. **Kd 的口径**。`kd.<元素>` 必须与 `kd_basis` 一致：`total` 指全量含量 / 孔隙水浓度，
   `labile` 指可交换态含量 / 孔隙水浓度。两者可差 10–100 倍，换用前先看 `applicability`。
   `f_exch` 是 BCR F1 可交换态比例，与 DTPA 提取比例不可互换（见 `PARAMS_SOURCE.md` §5.5）。
   淋溶与径流共用同一个 Kd，两个过程不能各写一个口径。
6. **pH 依赖参数的两个 pH**：式 19 要 `ph_cacl2`（CaCl₂ 浸提），式 16 要 `ph`（水浸提）；
   `organic_carbon`（SOC）也不是 `organic_matter`（有机质）。两对都不可互换（ADR-0013 §1）。

## 5. 占位模式（仅用于结构演示）

缺失参数默认会直接报错。加 `--allow-placeholder` 可让模型用占位值 0 继续跑，但：

- 输出 CSV 的每一个数值列都带 `_PLACEHOLDER` 后缀（`date` 除外）；
- 参数溯源表中对应行记为 `tier=0`、`tier_label=PLACEHOLDER`；
- 日志逐条列出所有占位参数。

这类结果只用于检查配置结构与输出列，**不能用于任何结论**。

注意：容重、层厚这类必须有正值的量即使占位也仍会触发校验错误——占位模式解决的是
"参数缺失"，不是"输入结构无效"。

## 6. 观测对比（validate）

`hmfms validate validation.yaml` 只读**已经生成**的模拟 CSV 与观测表，不重跑模型，
也不需要主模型配置。全部接线都在这个文件里：

```yaml
element: Cd
layer_id: 1
simulation:
  file: output/daily.csv
  date_column: date
observations:
  file: observations.csv
  date_column: sample_date
  value_column: cd_mg_kg
  units: mg/kg
match:
  rule: nearest       # exact | nearest | linear
  tolerance_days: 30  # 非 exact 规则必须给出
metrics:
  trend_min_points: 3
output:
  directory: validation
```

- 模拟数值列由 `element` 与 `layer_id` 从输出契约推导；观测列名必须显式写出。
- 匹配规则：`exact` 缺日期报错；`nearest` 超出容差报错；`linear` 在相邻模拟日之间插值，
  区间跨度超容差报错。每个匹配点的 `method` 与 `sim_date` 写入 `matched_points.csv`。
- 指标：MAE、RMSE、平均相对误差、期末误差、年际趋势误差（模拟与观测斜率的差，mg/kg/a）。
- 匹配点少于 `trend_min_points` 或没有跨至少两个日历年时，报告给出不确定性说明，
  不强行计算趋势。
- 产物：`report.md`、`comparison.png`、`matched_points.csv`。

## 7. 引用

1. Liu P., Xu D., Zhu Q. 等 (2025). Model-based spatio-temporal cadmium health risk assessment by
   rice consumption and management at regional scale in China. *J. Hazard. Mater.*, 499: 140030.
   DOI: 10.1016/j.jhazmat.2025.140030
2. (2023). Input Flux and the Risk of Heavy Metal(Loid) of Agricultural Soil in China: Based on
   Spatiotemporal Heterogeneity from 2000 to 2021. *Land*, 12(6): 1240. DOI: 10.3390/land12061240
3. Shi T., Ma J., Wu F. 等 (2019). Mass balance-based inventory of heavy metals inputs to and
   outputs from agricultural soils in Zhejiang Province, China. *Sci. Total Environ.*, 649: 1269–1280.
   DOI: 10.1016/j.scitotenv.2018.08.414
4. Fu Y. 等 (2021). Cadmium concentration and its typical input and output fluxes in agricultural
   soil. *J. Hazard. Mater.*, 412: 125203.
5. (2014). Variation of Cd concentration in various rice cultivars and derivation of cadmium
   toxicity thresholds for paddy soil by species-sensitivity distribution. *J. Integr. Agric.*
   DOI: 10.1016/S2095-3119(14)60926-6
6. (2022). Selection of rice and maize varieties with low cadmium accumulation and derivation of
   soil environmental thresholds in karst. *Ecotoxicol. Environ. Saf.*, 114244.
   DOI: 10.1016/j.ecoenv.2022.114244