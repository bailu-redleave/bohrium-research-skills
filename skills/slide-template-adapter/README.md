# 学术演示稿模板适配 · v3.3.3

研究者需要把已有组会稿迁入会议模板。页面比例和栏宽发生变化，听众仍要看清每页结论、图表与注释，主讲人需要原有讲稿。

先读取目标模板的母版、版式和占位符，再将源页对象逐个映射到目标位置。保留图表和内嵌工作簿、表格合并关系、图片裁切、组合图形和备注。保存后按源对象和目标槽位回读，生成模板核对表及前后对照图。

- [比赛环境操作](SKILL.md)
- [本地构造样例并生成演示文稿](examples/minimal-demo/README.md)
- [完整规格示例](assets/deck-spec-template.json)
- [字段和复查步骤](references/domain-rules.md)
- [核对结果](REVIEWER_GUIDE.md)

使用 Python 3.9+、python-pptx、Pillow。完整视觉检查使用 LibreOffice、PyMuPDF 及与材料相匹配的字体。PDF 转图也支持 pdftoppm。

## 本版复核重点

`from_template` 对应版式槽位，`adapt_existing` 对应整页等比迁移。核对保存后的对象、备注和模板部件。只有实际 PDF 回读显示缺字且局部处理后改善，才保留相应字号调整。

## 模板页幅变更

模板改过页幅时，先在清单中检查标题、正文和左右栏的边界。若继承的占位符超出画布，`from_template` 只在新建页面上按越界方向成组收进画布。原母版、版式文件和显式指定的比例框保持不变。对照 `slide-diff-ledger.json` 中的 `inherited_slot_emu`、`slot_emu` 和 `actual_emu` 查看原框、修正框和成品位置。文字过长时仍须逐页检查换行与遮挡。
