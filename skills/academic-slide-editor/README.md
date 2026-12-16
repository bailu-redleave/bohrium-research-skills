# 学术演示稿修订 · v3.3.2

研究者在组会前收到一轮更正，需要同步修订正文、配图、表格和原生图表。修改后的演示稿要能继续编辑，其他页和讲稿保持原样。

把修订意见落到页码和对象编号。跨格式改字、表格单元格更新和图表数据替换均在原对象上完成。保存后再次打开文件，核对未改页、其余对象和图表工作簿。修订记录列出每处前后值，前后对照图供讲者目检。

- [比赛环境操作](SKILL.md)
- [本地构造样例并生成演示文稿](examples/minimal-demo/README.md)
- [完整规格示例](assets/deck-spec-template.json)
- [字段和复查步骤](references/domain-rules.md)
- [核对结果](REVIEWER_GUIDE.md)

使用 Python 3.9+、python-pptx、Pillow。完整视觉检查使用 LibreOffice、PyMuPDF 及与材料相匹配的字体。PDF 转图也支持 pdftoppm。

## 本版复核重点

CSV 依据同时核对唯一键、目标字段和实际引用行，重名或同值异组不能替代。检查 `slide-diff-ledger.json` 中各项 `reopened_match` 及图表的 `workbook_verified`。
