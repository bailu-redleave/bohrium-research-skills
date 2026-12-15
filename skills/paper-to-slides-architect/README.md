# 论文转学术 PPT · v3.1.0

每个主张连到实际引文及所在行。用 CSV / TSV 生成内嵌数据的原生图表，或在论文明示的 PDF 页上按点坐标截取图像。对照讲稿、页数和渲染文字。

需 Python 3.9+、python-pptx、Pillow、PyMuPDF 和命令行可用的 LibreOffice。详见 SKILL.md。assets/deck-spec-template.json 是合成接口示例，不能直接套入真实案例。tests/test_workflow.py 在临时目录创建本地材料并验证基本构建；其快速单测省略渲染，正式运行必须导出 PDF。

~~~bash
python3 -B -m unittest discover -s tests -v
python3 -B benchmarks/run_ablation.py
~~~

三页合成研究简报配套原生柱图，回读工作簿与 PDF。另测页号错误、单位替换、跨段数字、空白截图和重复分类。 数字核对只覆盖可解析的数值与常用单位。OCR、复杂公式、图内文字和因果强度仍须人工核对。


对一篇 8 页公开气象论文按页核对，基于文中两个时间窗口建立可编辑图表，并保留图号、说明及逐页证据。 测试来源为 Ben-Bouallègue 等的 [SEEPS4ALL 论文](https://doi.org/10.5194/essd-18-713-2026)，配套自制教学模板。论文和成稿均不随 Skill 分发。测试中逐项核对分母、页码、串组和图表数据。官方评测尚未进行。
