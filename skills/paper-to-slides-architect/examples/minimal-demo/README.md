# 从研究论文制作学术演示稿合成示例

合成论文示例用三页说明研究设计、两种方法的回收率和放大试验的限制。两项回收率 91.4% 和 72.0% 放入可编辑表格，讲稿共安排 120 秒。

从技能根目录运行 `python3 -B examples/run_demo.py ../demo-08`。示例使用[这份规格](../../assets/deck-spec-template.json)。

查看 `output/recovery.pptx` 第 2 页的原生表格，并在 `output/evidence-map.csv` 中定位摘要原句。`output/talk-timing.csv` 给出每页时段。若有渲染器，再与 `output/recovery.pdf` 逐页比对。

换用实际数据时，根据工单重新核对字段、数值和交付文件。详见[使用说明](../../SKILL.md)。
