# 带原文证据的文献智能问答规范（Domain Rules）

## 1. 四级回答状态与未答缺口约束
- `answered`：全部子问均有原文明确支撑且已核验短引；`unanswered_parts` 为空列表 `[]`。
- `partial`：部分子问有支撑，部分子问原文未报告；`unanswered_parts` 必须逐项说明缺口及原因。
- `insufficient_evidence`：核心问题所需事实在给定段落中未报告或无法判定；`unanswered_parts` 必须说明原因与排查章节。
- `input_error`：输入文件缺失、损坏或格式异常无法读取。

## 2. 论断类型与数值保真
- `reported`：直接引述论文实测结果、表格数值或作者明确表述；论断中出现的全部非年份数值必须与所引段落字面一致。
- `inferred`：基于多段报告事实进行的跨段综合或合理推断；须显式标注 `kind: "inferred"` 并同时绑定全部前提段落。
- 每条主要结论必须保留单位、比较基线、实验条件（写入 `conditions[]`）与精确 `paragraph_id` + 逐字 `quote`。
