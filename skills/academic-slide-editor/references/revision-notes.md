# 本地修订说明

## 定点核对

替换原生单元格时给出从零起算的 cell 数组。另用 source 的 source_rel、key、equals 和 field 指明 CSV 唯一记录，并在该页附上同一行的引用。数值引文不得截去负号或指数。按 starting_deck_backup.pptx、slide-diff-ledger.json 和逐页预览复核。失败时只保留问题记录，禁止把原稿当成已修改成稿。

## 3.3.0

CSV 依据同时核对唯一键、目标字段和实际引用行，重名或同值异组不能替代。检查 `slide-diff-ledger.json` 中各项 `reopened_match` 及图表的 `workbook_verified`。

用同值的 B 和 AB 两组分别定位。将引用移到另一个物理行应触发证据错误。混合修订时核对备份、图片、表格单元格、图表缓存及内嵌工作簿。

## 3.3.1

有手动换行或页码域的段落可以在连续普通文字内改字。复核域、相邻格式、原讲稿和未改页面，跨域或跨换行的替换须另行定位。
