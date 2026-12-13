# 论文转学术 PPT（v2.1）

## 好任务
将长篇学术论文（PDF/MD/DOCX 与数据表）转化为面向指定听众和时长的精炼汇报幻灯片，既要形成清晰的一页一结论叙事逻辑、严格控时与非复读讲稿，又必须守住每项数字、单位、不等号、图表来源与局限边界的零幻觉底线。

## 好作品
采用 `init → build + verify` 两命令闭环（入口 [SKILL.md](SKILL.md)，详尽规则见 [references/domain-rules.md](references/domain-rules.md)）：
1. **全量盘点与工单置顶（`init`）**：解析论文、CSV/TSV、原图与模板母版/版式，无截断置顶展示 `slide-workorder.json`/`material.json` 并自动预填听众、时长、页数与模式，生成 `corpus-digest.md`、`pptx-inventory.json` 与早期 `partial` 检查点。
2. **循证构建、原生表格与 `fixfit` 自动防溢出（`build`）**：支持原生可编辑 CSV 图表（带内嵌工作簿与单元格级 `chart.evidence` 溯源）、原生可编辑学术对比表格（`table`，支持 CSV 或行内数据+深蓝表头斑马纹）、PDF 精确裁图、引导词自动加粗排版、页底非遮挡来源脚注、结构化讲稿（`transition`/`emphasis`/`backup`）+ 去复读 Jaccard 预警、`usable_seconds` 控时、`omitted_items` 与 `backup_qa`；导出真 PDF 后用 PyMuPDF 核查越界并自动执行最多 2 轮 `fixfit` 修复与重渲，同时拼接整套页面总览图 `/app/work/deck_contact_sheet.png` 便于一图全检。
3. **独立验真**：输出 `.pptx`、`.pdf`、`claim-source-map.json`、`page-audit.json`、`slide-plan-table.csv`、`speaker-notes.md`、`delivery-hashes.json`、`result.json` 与 `verify_pptx_deck.py`。

## 好效果
全部测试均在离线合成论文、CSV 与模板上执行（未接触平台隐藏案例）：通过全部 21 项单元测试（含原有 17 项、`v2.0` 3 项及 `v2.1` 新增的结构化图表引用不误杀/捏造数值强拦截、原生可编辑表格、引导词加粗、页底来源脚注及工单自动预填测试）与 8/8 项对抗消融探针（0 失败、0 跳过）。真 PDF 渲染依赖容器安装 LibreOffice，缺失时如实报告限制。

## v3.0.0 增量升级说明

- v3.0.0 迭代：扩展学术结构编号与引用标注防误杀范围、内容比例自适应原生表格列宽与大表自动缩字，并输出逐页可复核证据溯源表 `evidence-map.md` 与 `evidence-map.csv`（22/22 单元测试通过）。
