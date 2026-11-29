# 阅读01｜文献文档解析

本目录是可复用科研 PDF 解析 Skill，入口为 SKILL.md。Skill 名称为 literature-document-parser；平台把 Skill 装入 weekly-skill 目录时，目录名与名称可以不同。

运行：python scripts/parse_pdf.py --input <actual.pdf> --output <fresh-empty-directory> --ocr auto
维护：python tests/test_parser.py

运行需 Python 3.10+，并提供 PyMuPDF 或 Poppler pdftotext。可选 pdfplumber/Tesseract 能力依实际环境检查。scripts 不联网安装工具。

产物包含 document.json、document.md、sections.json、tables.json、tables.md、formulas.json、figures.json、qc_report.json、manifest.json。页码是 PDF 物理页序；几何推断和结构候选仍需按 SKILL.md 视觉核实。

示例和测试全部为合成材料，不包含正式案例答案。比赛背景、提交交接与实际验证记录位于提交 ZIP 外的同题文件夹。
