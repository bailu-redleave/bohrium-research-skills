# 学术 PPT 模板与格式适配 · 1.2

读取所有母版、版式及占位符，按索引生成新页，使用目标槽位放置内容。支持常规原生分类图、无合并单元格的表和普通矩形图片（可显式保留裁切），逐页对照主题、图表数据及 PDF。

需 Python 3.9+、python-pptx、Pillow、PyMuPDF 和命令行可用的 LibreOffice。详见 SKILL.md。assets/deck-spec-template.json 是合成接口示例，不能直接套入真实案例。tests/test_workflow.py 在临时目录创建本地材料并验证基本构建；其快速单测省略渲染，正式运行必须导出 PDF。

~~~bash
python3 -B -m unittest discover -s tests -v
python3 -B benchmarks/run_ablation.py
~~~

将三页合成报告从 16∶9 转为 4∶3，检查 13 个模板组件，未发现差异。图表随目标主题变色，三项数据不变。另测原生表格及无效占位符。 不自动复刻任意源稿。复杂组合图、蒙版图、合并表格、动画和特殊字体须单独核对。


将 6 页报告从宽屏转换为 4∶3，检查原生图表、原图裁片、模板组件及 PDF 字形。 测试来源为 Ben-Bouallègue 等的 [SEEPS4ALL 论文](https://doi.org/10.5194/essd-18-713-2026)，配套自制教学模板。论文和成稿均不随 Skill 分发。测试中逐项核对分母、页码、串组和图表数据。官方评测尚未进行。
