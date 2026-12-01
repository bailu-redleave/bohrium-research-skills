# 交付前任务质量门（Task Quality Gates）

在最终定稿和更新 `result.json` 之前，逐项对照以下 6 条质量门检查实际输出文件（不只是内存草稿）：

1. **挂得对（论断级定位）：**
   - 检查 `audit_final.json` 中的 `placement_warnings`：确认所有段末堆引已合理拆至对应分句，所有他人方法/量化数据/对比归因句均已核查是否缺引，未将外部引用错挂在作者自有实验结果上。
2. **编得顺（编号与交叉引用联动）：**
   - `audit_final.json` 零 `error`：无悬空引文、无重复参考编号、无未解释的未引条目；顺序编码制从 1 连续且与正文（含表格、图表注、脚注、附录）首次出现顺序完全一致；著者—出版年制已处理同年同作者 `a/b` 消歧并按字母序排列。
   - 对支持自动重编号的成品再运行一次 `renumber` 至临时路径确认幂等（映射 1→1, 2→2... 且文件一致），不覆盖正式交付。
3. **收得净（去重可解释、无误并）：**
   - 检查 `dedup_report.json`：已核实重复项（含双语重复与预印本—正式版）均已合并并保留全部原标识（正式 DOI、预印本 DOI、arXiv ID、译名）；未误合并同名/同姓作者的不同作品；所有冲突与待人工确认项均进入 `uncertainties`。
4. **对得上（作品身份与原文支持）：**
   - 检查 `audit_final.json` 的 `evidence_coverage`：`missing_count == 0`、`invalid_count == 0`（零 `source_id` 张冠李戴、零同行重复漏映射、零 `metadata_only`/`not_checked` 冒充 `supported`）。
   - 抽查所有新增、移动或改换来源的引文，确认 `source_locator`（页码/章节/行号/URL）可打开且真实支撑论断的数值、条件与方向。
5. **格式与可编辑性：**
   - 主稿件与参考文献表均保持可编辑格式且符合目标规范（GB/T 7714—2015 / APA 7 / IEEE / BibTeX / RIS 等），无编造的卷期页或 DOI；缺失字段已明列在 `uncertainties`。
   - 若任务要求 DOCX/PPTX/PDF 预览，保留原样式并检验实际渲染结果；渲染器不可用时诚实标注 `preview_unavailable`。
6. **契约与状态诚实性：**
   - 运行 `contract-check --harness-contract` 确认 `status == "passed"`（若返回 `manual_review_required`，逐字段人工核对并在报告中记录）；`case_id` 类型与值完全一致；声明的所有交付路径均在 `output_root` 内且非空；`status`（`complete`/`partial`/`failed`）如实反映材料完整性与核验边界。
