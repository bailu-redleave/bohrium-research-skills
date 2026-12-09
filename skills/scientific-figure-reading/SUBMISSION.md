# SUBMISSION — 科研图表解析与溯源引擎（`scientific-figure-reading` v2.0.0）

## 1. 好任务

科研论文中大量关键实验证据承载在图表（曲线图、光谱图、统计柱状/箱线图、显微比例尺图像、实物照片与剖视示意图）及配套数据表中。通用基础 Agent 在真实论文读图任务中高频出现五类隐蔽失真：
1. **量级与坐标轴误判**：将对数轴（`log10`）按线性插值，或混淆 `mV/V`、`μm/nm`、`kPa/MPa`；
2. **肉眼估数无误差口径**：给出看似精确的“单点数字”，既无像素标定依据也无不确定度区间；
3. **语义与单位越界**：把未标注单位擅自标为“无量纲”，或对实物照片/示意图硬套定量坐标，甚至凭直觉改动原表有效数字/调换列；
4. **范围与完成状态混淆**：论文文字提及了多张图但材料仅提供部分真实像素图时，要么凭图注编造曲线数据，要么因未提供其他图而把已完成的任务误标为 `partial`；
5. **证据不可回溯**：文字总结脱离 `paragraph_id`、原图位置与认知标签，无法区分“直接可读”“像素近似”“合理推断”与“无法判断”。

本 Skill 针对 `阅读 02｜科研图表解析`（`challenge-f35e4ca5`），构建离线可复跑、严格溯源的图表与原表联合解析引擎。

## 2. 好作品

- **零依赖确定性核心**：[scripts/figure_engine.py](scripts/figure_engine.py) 与 [scripts/core_guardrails.py](scripts/core_guardrails.py) 仅依赖 Python 3.9+ 标准库（纯离线、首行 `sys.dont_write_bytecode = True` 兼容只读 `/skills/weekly-skill`）；可选 Pillow / NumPy / Tesseract 自动增强像素网格图、四象限放大裁图、主曲线 RGB 色彩与过曝画像、OCR 文字线索、RGB 曲线追踪与叠点核验图，缺库时优雅降级。
- **2+1 极简命令闭环**（适配 64 请求 / 900s / 16,384 tokens 预算）：
  1. `init`：扫描真实图片（纯标准库解析 PNG/JPEG/GIF/BMP/SVG 宽高与 SHA-256）、支持 JATS XML `<table-wrap>`/`<fig>` 图注、校验 `organizer_supplied_scope` 必做图片与原表清单、自动分拣“仅图注未给像素图”缺口、生成像素刻度网格/放大图与色彩/过曝/OCR 画像、逐字原表视图、预填 `figure-spec.starter.json` 与带 `.checkpoint_sha` 防绕过的早期 `partial` 检查点；
  2. `digitize`（定量图可选）：纯标准库 OLS 标定线性 / `log10` / `ln` / 双 Y 轴 / 误差线 / **柱图基线高度换算（`bar_measurements`）** / 显微比例尺与**光谱局部峰位自动检测（`peaks_detected`）**，输出 $R^2$、RMS 残差与 `±px` 传播误差范围（CSV + JSON + 可选叠点核验 PNG）；
  3. `build`：对每条 claim 执行 5 级无损原文短引对齐（带跨段 `suggested_paragraph_id` 提示）、运行 12 项确定性保真与范围审计（默认非阻断 `rc=0`）、严格适配 `output_contract`（含 `status` 管道枚举与 `additionalProperties: false`）并导出 `result.json`、`figure-analysis-report.md`、`claims-evidence.csv`、`tables-literal.csv`、`extracted-series.csv`、`reproduce_calibration.py`、`validation.json`。
- **适用边界**：适用于单图/多图与配套原表的结构化解析与溯源；不适用于从零绘制新图、文献检索或纯文本润色；所有像素读数明确标注近似与误差范围，图中字形不等同真实峰形。

## 3. 好效果

内置离线可复跑同输入消融基准 [benchmarks/run_ablation.py](benchmarks/run_ablation.py)（基于合成对照样本，非正式评测案例），在 **7 类**基础 Agent 高发失败模式上实测量化对比（**7/7 PASS**）：
- **对数轴标定**：线性误插值在中点相对误差 `> 1000%` → `digitize(log10)` 精确还原且 RMS `= 0`（给出 `±px` 误差区间）；
- **未标注单位防误标**：拦截将 `unlabeled` 擅自标为 `dimensionless`（检出 `1/1`）；
- **范围完成态判别**：全部已供图片与必做原表解析完成且存在仅图注未给像素图时，自动纠正误降级 `partial -> answered` 并完整保留缺口记录；
- **原表字面数字保真**：精确检出 `1.50 -> 1.5` 有效数字截断与数值篡改（`exact=False` 并列出缺失/新增 token）；
- **5 级无损引文回贴与错段提示**：兼容 JATS 上下标空格（`CO 2` ↔ `CO2`）与跨行连字符，并在 `paragraph_id` 错配时自动定位 `suggested_paragraph_id`，同时拒绝对 `15.5` 中的 `5.5` 误匹配；
- **光谱局部峰位检测与柱图基线高度换算**：自动检出拉曼/光谱局部峰位及突出度，精确还原柱高与误差棒跨度；
- **JATS XML 原表与图注提取**：原生索引出版商 XML `<table-wrap>` 与 `<fig>` 图注。

全量离线回归测试（[tests/test_workflow.py](tests/test_workflow.py)）覆盖标准定量图、照片/示意图 + `organizer_supplied_scope`、缺失/损坏文件降级、严格 JSON Schema 契约、`--help` 冒烟与零 `__pycache__` 校验。
