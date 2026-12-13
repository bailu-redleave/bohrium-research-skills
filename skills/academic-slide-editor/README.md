# 学术 PPT 生成与编辑 · 1.2

按页码、形状 ID 和唯一旧词定位，保留未修改的格式段。按原分类检查图表再更换数据，输出逐对象记录，并检查未修改页的 XML、备注、图片和常规图表内容。

需 Python 3.9+、python-pptx、Pillow、PyMuPDF 和命令行可用的 LibreOffice。详见 SKILL.md。assets/deck-spec-template.json 是合成接口示例，不能直接套入真实案例。tests/test_workflow.py 在临时目录创建本地材料并验证基本构建；其快速单测省略渲染，正式运行必须导出 PDF。

~~~bash
python3 -B -m unittest discover -s tests -v
python3 -B benchmarks/run_ablation.py
~~~

在三页合成报告第 2 页同时将正文和图表的 19 mm 修订为 21 mm。其余两页结构核对通过，渲染图与修订前逐像素一致。 只支持顶层文本框中的唯一短语及常规分类图。组合对象、域、复杂动画、跨段拆分与图表组合须另行处理。


仅改两处标题以限定研究时间及指标。复读另外四页原稿 XML 和同环境导出图，逐页核对未改动。 测试来源为 Ben-Bouallègue 等的 [SEEPS4ALL 论文](https://doi.org/10.5194/essd-18-713-2026)，配套自制教学模板。论文和成稿均不随 Skill 分发。测试中逐项核对分母、页码、串组和图表数据。官方评测尚未进行。
