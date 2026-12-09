# Reviewer Guide（5 分钟离线复核手册）

本手册用于快速核验 `academic-presentation-architect` **v2.0.0** 的纯离线 OOXML 体检、动态母版/起始稿改编、12 项确定性审计与可复核交付能力。

## 1. CLI 冒烟与只读目录防呆（~10 秒）

```bash
python3 scripts/deck_engine.py --help
python3 scripts/deck_engine.py init --help
python3 scripts/deck_engine.py build --help
```

- 全部返回 `exit 0`（兼容 Python 3.9–3.14，`argparse` 无裸 `%`）；入口首行设 `sys.dont_write_bytecode = True`，不加 `-B` 也不生成 `__pycache__` / `.pyc`。

## 2. 全量离线回归单元测试（~15 秒）

```bash
python3 -B -m unittest discover -s tests -v
```

覆盖 8 组测试：
1. `test_cli_help_and_zero_pycache`：全子命令 `--help` 与零字节码写入校验；
2. `test_bilingual_bigram_jaccard_and_word_count`：验证中英双语 Bigram-Jaccard 避免中文单字误判，并精准识别复读讲稿；
3. `test_ooxml_inspector_detects_bounds_and_overlap`：构造含越界与重叠图形的合成 OOXML `.pptx` ZIP，验证纯标准库 `inspect_pptx_ooxml` 精确捕获 `oob_issues` 与 `overlap_issues`；
4. `test_12_point_audit_catches_generic_title_overclaim_and_numeric_drift`：验证 A1–A11 拦截目录词标题、弱证据夸大、页内数字漂移（`94.7%`）、错段 `suggested_location` 与缺失 Q&A；
5. `test_jats_xml_and_nested_json_ingestion`：验证递归嵌套 JSON 与 JATS XML `<p>/<table-wrap>`（排除 `<ref-list>`）索引；
6. `test_dynamic_4_3_template_portrait_image_table_and_adapt_trim`：若已装 `python-pptx`（否则纯标准库降级路径仍受测，绝不假绿），实测 **4:3 母版**动态缩放、**竖向高图**等比缩放不越界、原生表格/KPI/双栏、`adapt_existing` 清理旧文本框与裁除多余尾页，验证 **0 越界、0 重叠**；
7. `test_minimal_demo_fixture_runs_end_to_end`：直接运行 `examples/minimal-demo/` 合成样例并核验 `content-selection-matrix.csv`、`slide-evidence-map.csv`、`speaker-notes.md`、`qa-prep.md` 与 HTML 预览；
8. `test_ablation_passes`：校验 `7/7 PASS` 离线同输入消融基准。

## 3. 同输入离线消融基准（~5 秒，合成样本，非正式评测案例）

```bash
python3 -B benchmarks/run_ablation.py
```

## 4. 最小合成示例体验（~10 秒）

见 [examples/minimal-demo/README.md](examples/minimal-demo/README.md)（明示合成非正式样例）。

## 5. 可选工具诚实降级核查

- 未安装 `python-pptx` 或 LibreOffice 时，引擎绝不崩溃或伪造渲染预览，而是如实写入 `uncertainties.runtime_blocked` 并完整交付 HTML 16:9 交互预览、CSV 映射/取舍矩阵、讲稿、Q&A 与合规 `result.json`。
