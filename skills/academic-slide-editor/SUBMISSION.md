# 学术 PPT 生成与编辑（v2.0）

## 好任务
学术汇报定稿前常需按审稿或导师工单对已有 PPTX 进行局部改字、改数据图、补充页或依据给定模板新建幻灯片，同时严格保证未点名页面的版式、母版、图表与备注零破坏，并杜绝局部改数时截断数字/单位或图表与内嵌工作簿脱节。

## 好作品
采用 `init → build + verify` 两命令闭环（入口 [SKILL.md](SKILL.md)，详尽规则见 [references/domain-rules.md](references/domain-rules.md)）：
1. **对象级盘点（`init`）**：提取起始稿每页全部 `shape_id`、占位符与图表系列结构，自动对齐 `output_contract` 要求的 `.pptx` 输出名（默认 `presentation.pptx`）。
2. **精准局部编辑与新建防溢出（`build`）**：`edit_existing` 模式支持 Run 级保样式文本 `patches`（拦截数字/词截断）、原生图表与内嵌工作簿同步更新（默认锁定分类/系列/轴边界）、未改页 XML/图表/图片 SHA-256 防护与 `slide-diff-ledger.json`；`from_template` 模式内置 2 轮真 PDF `fixfit` 溢出自动修复、结构化讲稿、`usable_seconds` 控时与 `backup_qa`。
3. **全套可复核交付**：输出可编辑 `.pptx`、真 PDF、`claim-source-map.json`、`page-audit.json`、`delivery-hashes.json`、`result.json` 与 `verify_pptx_deck.py`。

## 好效果
离线合成夹具通过全部 19 项单元测试与 8/8 项对抗消融探针（0 失败、0 跳过），验证了局部 Run 改字、图表同步、未改页零变更、数字/单位截断拦截、结构化讲稿与 `fixfit` 缩字保护。PDF 预览需容器安装 LibreOffice，缺失时如实记录。
