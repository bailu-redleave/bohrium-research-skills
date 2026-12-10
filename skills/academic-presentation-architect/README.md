# academic-presentation-architect

面向 **Bohrium Skill Arena（学术汇报内容组织，`challenge-20870c35`）** 的循证学术演示文稿组织、母版适配与审计 Skill。

## 核心能力
- **`init`**：纯标准库 OOXML ZIP/XML 体检 `.pptx`/`.potx`（尺寸、母版、全部 `slideLayout`、起始稿页预览、备注数、字体），索引论文段落与图片资产，写出 `case-brief.md`、`deck-spec.starter.json` 与早期 `partial` 检查点。
- **`build`**：基于真实母版新建或保留起始稿改编 `.pptx`（`python-pptx` 可选）、调用 LibreOffice + `pdftoppm`/`PyMuPDF` 渲染真实 PDF/PNG 预览、同步输出 16:9 HTML 预览、`slide-evidence-map.csv`、`speaker-notes.md`、`qa-prep.md`、`deck-audit-report.md`、`validation.json` 与合规 `result.json`。
- **8 项确定性审计**：页数硬约束、时长配速（`±12%`）、唯一行动标题、听众自适应字数密度、备注防复读（Jaccard）、图表引用存在性、5 级原文短引对齐与 Q&A 预案覆盖。

## 快速验证
```bash
python3 -B scripts/deck_engine.py --help
python3 -B -m unittest discover -s tests -v
python3 -B benchmarks/run_ablation.py
```
