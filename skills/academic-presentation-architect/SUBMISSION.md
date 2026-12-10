# SUBMISSION — 循证学术汇报内容组织引擎（`academic-presentation-architect` v4.0.0）

## 1. 好任务

学术汇报的核心难题不是“生成几页 PPT”，而是“针对指定听众、时长（含 Q&A 缓冲）、页数与真实母版模板，完成有明确取舍的叙事组织，让每一页的结论强度、数字与图表严格回到源论文证据，并确保实际渲染出的版面无文字溢出或裁切”。基础 Agent 常犯六类错误：巨型 JSON 编写耗尽 token 或转义报错、逐段搬运论文摘要/Results、结论强度越过弱结果证据、讲稿备注复读要点或超语速、Q&A 缺对照/混杂追问且跳页悬空、以及未做真实 PDF 渲染溢出回检。

## 2. 好作品

- **零转义多文件 `===` 块协议 + 幂等覆盖 + `--answers`**：[scripts/deck_engine.py](scripts/deck_engine.py) 保留 `--spec` 兼容的同时新增零转义 `--blocks talk_01.txt talk_02.txt`（按字段白名单解析，正文含 `DOI:`/`Fig. 1:` 绝不误拆；同名 `=== slide`/`=== qa` 自动幂等替换），并支持 `--answers` 自动回填额外契约字段。
- **真实 PDF 渲染回检与溢出自动修复（fixfit）**：经 LibreOffice 渲染 PDF 后，用 PyMuPDF 实测每个文本框渲染坐标是否 `OVERFLOW`/`OFF_PAGE`，对确认溢出的文本框执行至多 2 轮等比缩字号（正文 `>=10.5pt`、标题 `>=16pt`）与行距收紧并重渲，全部记录写入 `change_log` 与 `validation.json`（无依赖环境自动优雅降级）。
- **16 项确定性审计（A1–A16）**：涵盖页数与 Q&A 缓冲分秒配速（输出 `time-plan.md` + `>195 wpm` 讲稿超速预警）、唯一行动标题、听众字数密度、三段式讲稿（`emphasis`/`backup_note`/`transition`）防复读、5 级原文短引对齐、数字字面保真、**结论强度不得高于最弱结果页锁（A14）**、强制 `=== omit` 取舍记录（A15）、**四桶 Q&A（mechanism/data/control/limitation）与有效跳页核验（A16）**及 OOXML/PDF 几何检查（A12–A13）。

## 3. 好效果

离线同输入消融基准 [benchmarks/run_ablation.py](benchmarks/run_ablation.py)（合成样本，非正式评测案例）量化验证 11 项核心能力：
- **A1–A7 基线能力**：页数/时长拦截、双语 Bigram-Jaccard 防复读、泛化标题/越级措辞、数字字面漂移与跨段锚定、纯标准库 OOXML 越界/重叠检测、取舍矩阵与严格契约；
- **A8 零转义多文件 `===` 块与幂等覆盖**：验证多文件合流、冒号正文不误拆、同 ID 覆盖与 `--answers` 额外字段合流；
- **A9 结论强度锁与 Q&A 缓冲/超语速**：验证 `A14 CONCLUSION_ABOVE_EVIDENCE`、`qa_buffer_sec` 扣减、`time-plan.md` 与 `notes_longer_than_time`；
- **A10 四桶 Q&A 与断链跳页检测**：验证缺失防御桶提示、断链 `ref_slide_no`/`backup_slide_no` 拦截与 `=== omit` 矩阵导出；
- **A11 真实渲染回检 `fixfit` 自动缩字号修复**：用真实 `python-pptx` 文本框与 PyMuPDF 实测溢出 PDF 验证自动检测 `OVERFLOW` 并等比缩减字号、写入 `change_log`。
