# 复核指南

按[样例命令](examples/minimal-demo/README.md)构建三页合成稿。在输出目录先打开 `final.pptx`，再查看 `slide-diff-report.md`。

第 1 页回收率从 91.2% 改为 93.6%，新图片在原框内等比居中。第 2 页表格和原生图表同步更新为 85%，打开图表的数据工作簿可见 B 行的值为 85。第 3 页沿用源稿。

1. 用 PowerPoint 或 LibreOffice 选择表格单元格、图表系列和文本，确认能继续编辑。
2. 对照工作目录的 `before_after_diff.png` 与 `deck_contact_sheet.png` 查看字重、换行、表头和图片比例。
3. 打开 `slide-diff-ledger.json` 核对对象改动的前后值与原稿保留项，再读 `page-audit.json` 的 `template_parts_changed`。
4. 在样例输出目录运行 `python3 -B verify_pptx_deck.py . ../input`，核验交付文件和原始材料摘要。

## 边界复核

用同值的 B 和 AB 两组分别定位。将引用移到另一个物理行应触发证据错误。混合修订时核对备份、图片、表格单元格、图表缓存及内嵌工作簿。
