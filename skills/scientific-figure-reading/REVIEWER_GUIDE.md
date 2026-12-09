# Reviewer Guide（5 分钟离线复核手册）

本手册用于快速核验 `scientific-figure-reading` v2.0.0 的运行可靠性、离线自包含性与保真增益。

## 1. CLI 冒烟与只读防呆检查
```bash
python3 -B scripts/figure_engine.py --help
python3 -B scripts/figure_engine.py init --help
python3 -B scripts/figure_engine.py digitize --help
python3 -B scripts/figure_engine.py build --help
```
所有入口脚本首行设置 `sys.dont_write_bytecode = True`，不加 `-B` 也不会在 `/skills/weekly-skill` 写入 `__pycache__`。

## 2. 运行全量离线单元测试
```bash
python3 -B -m unittest discover -s tests -v
```
覆盖：
1. `organizer_supplied_scope` 照片/示意图 + 字面原表 + 未供像素图缺口（验证 `status == "answered"` 与 SHA-256 核验）；
2. 定量对数轴（`log10`）+ 误差线 + 双 Y 轴 + 显微比例尺 OLS 标定与不确定度传播；
3. 缺失必做图片 / 损坏空图片降级（验证 `status == "partial"` 与 `runtime_blocked`）；
4. 严格 JSON Schema 契约（`additionalProperties: false`、`case_id` 类型保真、`True != 1`、重复 JSON 键拒绝、未替换 `.checkpoint_sha` 拦截）；
5. 5 级引文对齐、跨段 `suggested_paragraph_id` 提示、原表 `1.50 -> 1.5` 有效数字漂移拦截与 README 示例命令实跑。

## 3. 运行同输入离线消融基准（合成样本，非正式案例）
```bash
python3 -B benchmarks/run_ablation.py
```
核验 7 组基础 Agent 高发缺陷（含光谱峰位检测、柱高换算与 JATS XML 图表提取）在加载本 Skill 引擎前后的量化对比。
