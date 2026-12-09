# Reviewer Guide（5 分钟离线复核手册）

本手册用于快速核验 `scientific-data-figure-studio` **v2.0.0** 的可编辑矢量输出、外科手术式 SVG 保源编辑、双向数值溯源、六类检查点审计与独立复现能力。

## 1. CLI 冒烟与只读目录防呆（~10 秒）

```bash
python3 scripts/chart_engine.py --help
python3 scripts/chart_engine.py init --help
python3 scripts/chart_engine.py edit-svg --help
python3 scripts/chart_engine.py build --help
```

- 全部返回 `exit 0`（兼容 Python 3.9–3.14，`argparse` 无裸 `%`）；入口首行设 `sys.dont_write_bytecode = True`，不加 `-B` 也不写入 `__pycache__` / `.pyc`。

## 2. 全量离线回归单元测试（~15 秒）

```bash
python3 -B -m unittest discover -s tests -v
```

覆盖 8 组测试：
1. `test_cli_help_and_zero_pycache`：全子命令 `--help` 与零 `.pyc` 校验；
2. `test_stdlib_svg_build_and_provenance`：强制 `--stdlib-svg` 验证零 Matplotlib 下分层可编辑 SVG、双向 `element-provenance.csv`（`max_abs_diff == 0`）与严格 `additionalProperties: false` 契约；
3. `test_surgical_edit_svg_all_ops_and_preservation_diff`：验证 `replace_text`、`replace_color`、`set_text_italic`、`scale_rect_bar`、`add_text`、`svg_changelog_path` 自动合并、`svg_preservation_diff` 未改图层 100% 保留及 `edited_svg` 模式下溯源表输出；
4. `test_cp_audits_catch_path_text_truncation_entity_overlap_redgreen`：对抗验证 CP1–CP5 同时拦截实体拼错、SVG 文本碰撞、截断基线、未标单位误标无量纲、红绿配色与转曲 SVG；
5. `test_jats_xml_table_wrap_ingestion`：验证从生物/科研 JATS XML 自动解析 `<table-wrap>` 画像；
6. `test_matplotlib_advanced_charts_and_brackets`：验证 `horizontal_bar`、`stacked_bar`、`heatmap`、`violin`、`boxplot` 与显著性括号 `x1,x2,y,text` 输出可编辑 SVG + `300 DPI` PNG + `%PDF-`；
7. `test_minimal_demo_and_reproduce_figure_py`：运行 `examples/minimal-demo/` 合成样例并实际子进程执行 `reproduce_figure.py` 验证 **SVG SHA-256 精确一致**；
8. `test_ablation_passes`：校验 `7/7 PASS` 离线同输入消融基准。

## 3. 同输入离线消融基准（~5 秒，合成样本，非正式评测案例）

```bash
python3 -B benchmarks/run_ablation.py
```

## 4. 最小合成示例体验

见 [examples/minimal-demo/README.md](examples/minimal-demo/README.md)（明示合成演示数据）。
