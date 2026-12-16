# 复核指南

按[样例命令](examples/minimal-demo/README.md)构建三页合成稿。在输出目录先打开 `final.pptx`，再查看 `template-adaptation-audit.json`。

模板中的样张由三页源稿替换。目标页面比例为 4:3，首图与正文分列，第二页表格与图表均可编辑。三页共 9 个对象，讲稿随原页迁移。

1. 用 PowerPoint 或 LibreOffice 选择表格单元格、图表系列和文本，确认能继续编辑。
2. 对照工作目录的 `before_after_diff.png` 与 `deck_contact_sheet.png` 查看字重、换行、表头和图片比例。
3. 打开 `slide-diff-ledger.json` 核对源页、目标版式、对象数与边界，再读 `page-audit.json` 的 `template_parts_changed`。
4. 在样例输出目录运行 `python3 -B verify_pptx_deck.py . ../input`，核验交付文件和原始材料摘要。

## 边界复核

检查横竖版互转后的标题、图组、裁剪参数和两份嵌入工作簿。双栏重排时把两个对象映射到同一个槽位，应留下冲突记录。
