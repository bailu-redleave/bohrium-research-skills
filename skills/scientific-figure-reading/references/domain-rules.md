# 科研图表解析领域规则与口径参考（`domain-rules.md`）

## 1. 图型分类与定量适用性矩阵

| `figure_type` | `is_quantitative` | 必查元素 | 不适用项处理 |
|---|---:|---|---|
| `curve` / `scatter` | `true` | X/Y（含双 Y）轴类型（`linear`/`log10`/`ln`）、刻度、单位、图例/系列映射、关键极值/拐点、误差线 | 无误差线标 `error_bar_semantics: "not_reported"` |
| `spectrum` | `true` | 横轴物理量（cm⁻¹ / nm / eV / 2θ）、纵轴（透射率/吸光度/a.u.）、主峰位与相对峰强、基线说明 | 纵轴 `a.u.` 注明相对强度，不凭图像强断物质组成 |
| `bar` / `boxplot` | `true` | 分组/分类标签、柱高或中位数/IQR/须线、误差线语义（SD/SEM/CI95）、显著性标记（`*`/`p`）、样本量 `n` | 未说明误差线含义标 `not_reported` |
| `heatmap` | `true` | 行列标签、色条（colorbar）上下界与单位/尺度（线性/对数/发散） | 无色条刻度则数值标 `undeterminable` |
| `micrograph` | `true` | 比例尺像素长度与物理值/单位、成像模式（SEM/TEM/光学/荧光）、可测目标尺寸/计数 | 无比例尺则物理尺寸标 `undeterminable` |
| `photo` / `schematic` | `false` | 可见实物/部件标注、子图编号、流向/剖视关系、图注对应 | X/Y 轴设 `applicable: false, scale: "not_applicable"` |
| `multipanel` | 按子图 | 列出 `panels: ["a","b",...]`，逐子图绑定类型、轴与结论，严禁跨子图错配编号 | 逐子图分别标注 |

## 2. 像素标定与误差传播公式

- **线性轴**：$y = a \cdot p + b$，由 $\ge 2$ 个刻度锚点最小二乘（OLS）求得；单点传播不确定度 $\sigma_y = \sqrt{(a \cdot \sigma_{\text{px}})^2 + \text{RMS}^2}$（默认 $\sigma_{\text{px}} = 0.75\text{ px}$）。
- **对数轴（`log10`）**：先对正值锚点取 $t = \log_{10}(v)$ 做 OLS，再反变换 $v = 10^{\hat{t}}$，区间为 $[10^{\hat{t}-\sigma_t}, 10^{\hat{t}+\sigma_t}]$（天然不对称）。严禁对 `value <= 0` 的锚点拟合对数轴。
- **比例尺换算**：$k = L_{\text{phys}} / d_{\text{bar,px}}$；线段测量值 $L = d_{\text{px}} \cdot k$，相对误差 $\sigma_L / L = \sqrt{(\sigma_{\text{px}}/d_{\text{px}})^2 + (\sigma_{\text{px}}/d_{\text{bar,px}})^2}$。

## 3. 单位与原表字面保真规则

1. **未标注单位 ≠ 无量纲**：仅当原文/图注明确写明无量纲（如比值、应变 $\text{mm/mm}$、归一化指数、$R^2$）时才可标无量纲；空白表头或未标单位统一设 `unit_status: "unlabeled_not_dimensionless"`、`unit: null`。
2. **量级防错**：自动对照图注/正文检查 `nV/μV/mV/V/kV`、`nA/μA/mA/A`、`nm/μm/mm/cm/m`、`Pa/kPa/MPa/GPa`、`ng/μg/mg/g/kg`、`ns/μs/ms/s/min/h`。
3. **原表零静默修改**：`check_literal_numbers_preserved` 按有效数字 multiset 核对（`1.50` 与 `1.5` 视为不等；千分位逗号 `10,000` 与 `10000` 归一），防止四舍五入、漏行或调列。

## 4. `status` 完成态语义（对齐 `organizer_supplied_scope`）

- `answered`：清单内全部实际提供的图片与必做字面原表均已完成有边界解析（**即使论文文字中另有未提供像素文件的图注，只要已列出缺口且未编造数据，仍应标 `answered`**）。
- `partial`：实际提供的必做图片/原表中存在缺失、损坏、SHA-256 不符或尚未完成解析。
- `insufficient_evidence`：输入中无任何可解析图片与表格，或关键信息全部缺失无法回答。
- `input_error`：输入目录/`case.json` 格式严重损坏。
