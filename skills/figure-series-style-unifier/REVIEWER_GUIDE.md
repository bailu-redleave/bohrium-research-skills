# Reviewer Guide — 5 分钟离线复核手册（`figure-series-style-unifier` v2.0.0）

## 1. 运行全量单元测试与消融探针
```bash
python3 -B -m unittest discover -s tests -v
python3 -B benchmarks/run_ablation.py
```
预期：全部单元测试 `OK`（`skipped=0`），消融探针 `6/6 PASS`，零 `__pycache__`。

## 2. 关键核查点
1. **自动画像与 `terms.csv` 导入（`test_v2_features.py`）**：确认 `init` 自动识别 SVG 颜色/字体/槽位，并将 `terms.csv` 预填进 `series-spec.starter.json`。
2. **颜色格式归一与组槽位绑定（`test_v2_features.py`）**：验证 `#f00` 与 `rgb(255, 0, 0)` 均映射到目标色，并验证显式 `<g>` 占位组绑定与 `series_contact_sheet.png` 联图生成。
3. **科学内容防篡改（`test_regression.py` & `test_integrity.py`）**：验证 `CO2→CO3`、`mg→Mg`、嵌套变换篡改、跨标签短语拼凑与箭头方向反转均被拦截。
4. **交付防篡改（`verify_series_style.py`）**：修改输出目录任一已交付图稿后运行 `verify_series_style.py`，返回非零退出码。
