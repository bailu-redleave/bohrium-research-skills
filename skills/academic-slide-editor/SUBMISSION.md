# 学术 PPT 生成与编辑（v2.1）

## 好任务
学术汇报定稿前常需按审稿或导师工单对已有 PPTX 进行局部改字、改数据图、补充页或依据给定模板新建幻灯片，同时严格保证未点名页面的版式、母版、图表与备注零破坏，并杜绝局部改数时截断数字/单位或图表与内嵌工作簿脱节。

## 好作品
采用 `init → build + verify` 两命令闭环（入口 [SKILL.md](SKILL.md)，详尽规则见 [references/domain-rules.md](references/domain-rules.md)）：
1. **对象级盘点与工单置顶（`init`）**：无截断置顶展示 `slide-workorder.json`/`material.json` 并自动预填模式、听众、时长与页数，逐页列出源稿全部 `shape_id`、占位符、图表系列/图例、表格维数及图片裁剪提示，默认输出 `presentation.pptx` 并自动对齐 `output_contract`。
2. **精准局部编辑、原生表格与 `fixfit` 防溢出（`build`）**：`edit_existing` 模式支持 Run 级保样式文本 `patches`（拦截数字/词截断）、原生图表与内嵌工作簿同步更新、新增/修订页直接插入原生 `chart`/`table`/`image_rel`/`pdf_crop`、未改页 XML/图表/图片 SHA-256 防护与 `slide-diff-ledger.json`；`from_template` 模式支持引导词加粗、页底非遮挡来源脚注、2 轮真 PDF `fixfit` 溢出修复、结构化讲稿与整册总览审核板 `/app/work/deck_contact_sheet.png`。
3. **全套可复核交付**：输出可编辑 `.pptx`、真 PDF、`claim-source-map.json`、`page-audit.json`、`delivery-hashes.json`、`result.json` 与 `verify_pptx_deck.py`。

## 好效果
离线合成夹具通过全部 20 项单元测试与 8/8 项对抗消融探针（0 失败、0 跳过），验证了局部 Run 改字、图表同步、未改页零变更、数字/单位截断拦截、结构化图表引用不误杀、原生可编辑表格、引导词加粗、来源脚注、工单预填与 `fixfit` 缩字保护。PDF 预览需容器安装 LibreOffice，缺失时如实记录。
