# academic-presentation-architect

面向 **Bohrium Skill Arena（学术汇报内容组织，`challenge-20870c35`）** 的循证学术演示文稿组织、母版适配与真实渲染修复 Skill（v4.0.0）。

## 核心能力
- **`init`**：纯标准库 OOXML ZIP/XML 体检 `.pptx`/`.potx`（尺寸、母版、全部 `slideLayout`、起始稿页预览、备注数、字体），索引论文段落与图片资产，写出 `case-brief.md`、零转义 `deck-blocks.starter.txt`、`deck-spec.starter.json` 与早期 `partial` 检查点。
- **`build`**：支持零转义多文件 `===` 块（`--blocks`，同 ID 幂等覆盖）及 `--spec` / `--answers`，基于真实母版新建或保留起始稿改编 `.pptx`（`python-pptx` 可选）、调用 LibreOffice + PyMuPDF 执行 **2 轮真实 PDF 渲染回检与溢出文本框字号/行距自动修复（fixfit）**、同步输出 `time-plan.md`、`content-selection-matrix.csv`、`slide-evidence-map.csv`、`speaker-notes.md`、`qa-prep.md`、`deck-audit-report.md`、16:9 HTML 预览、`validation.json` 与合规 `result.json`。
- **16 项确定性审计（A1–A16）**：页数硬约束、Q&A 缓冲分秒配速与超语速拦截、唯一行动标题、听众自适应字数密度、三段式讲稿备注防复读（CJK Bigram Jaccard）、图表存在性、5 级原文短引对齐、数字字面保真、越级措辞、**结论强度不得高于最弱结果锁（A14）**、`=== omit` 取舍纪律（A15）、**四桶 Q&A 覆盖与跳页核验（A16）**及 OOXML/PDF 渲染几何检查（A12–A13）。

## 快速验证
```bash
python3 -B scripts/deck_engine.py --help
python3 -B -m unittest discover -s tests -v
python3 -B benchmarks/run_ablation.py
```
