# Minimal Runnable Demo（合成示例，非正式评测案例）

> `sample-case.json` 与 `sample-paper.json` 均为**最小合成演示输入**，用于验证 `init -> build` 接口与全套交付物生成，不冒充平台正式案例。

## 运行命令

```bash
python3 -B scripts/deck_engine.py init \
  --case examples/minimal-demo/sample-case.json \
  --input examples/minimal-demo \
  --work /tmp/ppt_demo_work \
  --output /tmp/ppt_demo_out

python3 -B scripts/deck_engine.py build \
  --spec /tmp/ppt_demo_work/deck-spec.starter.json \
  --case examples/minimal-demo/sample-case.json \
  --input examples/minimal-demo \
  --work /tmp/ppt_demo_work \
  --output /tmp/ppt_demo_out --no-render
```

## 示意输出摘要（示例）

- `init` 索引 3 个合成段落，生成 `case-brief.md`、`deck-spec.starter.json`（含 `selection_rationale` 取舍矩阵模板）与早期 `partial` 检查点。
- `build` 生成 `presentation.pptx`（装有 `python-pptx` 时）、`presentation-preview.html`、`content-selection-matrix.csv`、`slide-evidence-map.csv`、`speaker-notes.md`、`qa-prep.md`、`deck-audit-report.md`、`validation.json` 与 `result.json`（去掉 `--no-render` 且装有 LibreOffice 时同步渲染真实 `.pdf` 与 `slide_previews/*.png`）。
