# 核验步骤

~~~bash
python3 -B -m unittest discover -s tests -v
python3 -B benchmarks/run_ablation.py
~~~

读取案例约定和原文，先对照 claim-source-map.json 的原文位置，再核对页级表、讲稿和图表内嵌工作簿。对每页检查编辑对象、母版与版式，最后以 PDF 实际渲染为准。隔离复制输出目录并改动其中的 PDF，再运行 verify_pptx_deck.py，预期提示文件已改变。

数字核对只覆盖可解析的数值与常用单位。OCR、复杂公式、图内文字和因果强度仍须人工核对。
