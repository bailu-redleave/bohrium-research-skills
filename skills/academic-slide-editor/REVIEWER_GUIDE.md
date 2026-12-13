# 核验步骤

~~~bash
python3 -B -m unittest discover -s tests -v
python3 -B benchmarks/run_ablation.py
~~~

读取案例约定和原文，先对照 claim-source-map.json 的原文位置，再核对页级表、讲稿和图表内嵌工作簿。对每页检查编辑对象、母版与版式，最后以 PDF 实际渲染为准。隔离复制输出目录并改动其中的 PDF，再运行 verify_pptx_deck.py，预期提示文件已改变。

只支持顶层文本框中的唯一短语及常规分类图。组合对象、域、复杂动画、跨段拆分与图表组合须另行处理。
