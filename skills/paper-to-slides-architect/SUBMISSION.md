# 论文转学术 PPT（v2.0）

## 好任务
将长篇学术论文（PDF/MD/DOCX 与数据表）转化为面向指定听众和时长的精炼汇报幻灯片，既要形成清晰的一页一结论叙事逻辑、严格控时与非复读讲稿，又必须守住每项数字、单位、不等号、图表来源与局限边界的零幻觉底线。

## 好作品
采用 `init → build + verify` 两命令闭环（入口 [SKILL.md](SKILL.md)，详尽规则见 [references/domain-rules.md](references/domain-rules.md)）：
1. **全量盘点（`init`）**：解析论文、CSV/TSV、原图与模板母版/版式，生成 32 KB 语境摘要、`pptx-inventory.json`、预填规格与早期 `partial` 检查点。
2. **循证构建与 `fixfit` 自动防溢出（`build`）**：支持原生可编辑 CSV 图表（带内嵌工作簿与单元格级 `chart.evidence` 溯源）、PDF 精确裁图、结构化讲稿（`transition`/`emphasis`/`backup`）+ 去复读 Jaccard 预警、`usable_seconds` 控时、`omitted_items` 省略账本与 `backup_qa` 敌对问答；导出真 PDF 后用 PyMuPDF 核查越界并自动执行最多 2 轮 `fixfit` 定点缩字/调行距修复与重渲。
3. **独立验真**：输出 `.pptx`、`.pdf`、`claim-source-map.json`、`page-audit.json`、`slide-plan-table.csv`、`speaker-notes.md`、`delivery-hashes.json`、`result.json` 与 `verify_pptx_deck.py`。

## 好效果
全部测试均在离线合成论文、CSV 与模板上执行（未接触平台隐藏案例）：通过全部 20 项单元测试（含原有 17 项与新增结构化讲稿/计时词不误杀、`omitted_items`+`backup_qa`、`output_contract` 文件名对齐及 `fixfit` 缩字测试）与 8/8 项对抗消融探针（0 失败、0 跳过）。真 PDF 渲染依赖容器安装 LibreOffice，缺失时如实报告限制。
