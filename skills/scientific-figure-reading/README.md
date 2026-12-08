# scientific-figure-reading

面向 **Bohrium Skill Arena（阅读 02｜科研图表解析）** 的零外部依赖科研图表与配套原表解析 Skill。

## 核心能力
- **范围与完整性校验（`init`）**：纯 Python 3.9+ 标准库读取 PNG/JPEG/GIF/BMP/SVG 宽高与 SHA-256，对齐 `organizer_supplied_scope`（必做图片、必做字面原表、`caption-only` 未供像素图缺口），写出逐字原表 `tables-literal.md`、预填 `figure-spec.starter.json` 及带 `.checkpoint_sha` 防绕过的早期 `partial` 检查点；若安装 Pillow 自动生成像素网格图与四象限放大裁图。
- **定量标定与误差传播（`digitize`）**：纯标准库 OLS 标定线性、`log10`、`ln`、双 Y 轴、误差线与显微比例尺，计算 $R^2$、RMS 残差与 `±px` 传播误差范围；安装 Pillow+NumPy 时支持 RGB 曲线追踪与叠点核验 PNG。
- **保真审计与契约交付（`build`）**：5 级无损原文短引对齐、12 项确定性审计（有效数字 `1.50 != 1.5`、未标注单位 ≠ 无量纲、量级冲突 `mV/V`、对数轴非正值、未供像素图防编造、`answered/partial` 状态判别）、严格 `output_contract` 适配，导出 `result.json`、`figure-analysis-report.md`、`claims-evidence.csv`、`tables-literal.csv`、`extracted-series.csv` 与 `validation.json`。

## 目录结构
- `SKILL.md` — Agent 执行剧本（105 行，兼容 `/skills/weekly-skill` 只读挂载）
- `SUBMISSION.md` — 参赛作品说明（好任务 / 好作品 / 好效果）
- `scripts/figure_engine.py` — 统一三命令引擎（`init` / `digitize` / `build`）
- `scripts/core_guardrails.py` — 严格 JSON、契约校验、5 级引文对齐与数字保真守卫
- `references/domain-rules.md` — 图型分类、标定公式、单位与认知标签规范
- `assets/calib-template.json` — `digitize` 标定输入模板（支持 XY 轴与比例尺）
- `examples/minimal-demo/` — 合成演示说明与示例（**非正式评测案例**）
- `benchmarks/run_ablation.py` — 5 组同输入离线消融对照基准
- `tests/test_workflow.py` — 全量离线单元测试

## 快速验证
```bash
python3 -B scripts/figure_engine.py --help
python3 -B -m unittest discover -s tests -v
python3 -B benchmarks/run_ablation.py
```

## 依赖与限制
- **必需**：Python 3.9+ 标准库（纯离线运行）。
- **可选**：`Pillow`、`numpy`（像素网格/裁图/RGB 曲线追踪/叠点核验）、`pymupdf`（PDF 文本抽取）；缺失时自动安全降级。
- **限制**：像素读数为近似值并附带误差范围；不依据文字图注编造未提供的图片像素；图中字形不等同真实物理峰形。
