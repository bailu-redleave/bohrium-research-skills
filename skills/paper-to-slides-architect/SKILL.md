---
name: paper-to-slides-architect
description: >-
  把论文、图表与补充材料组织成可编辑 PPTX。为每页主张定位原文，核对组别、数值和单位，生成原生图表、讲者备注、时间安排和渲染预览。
license: MIT
metadata:
  version: "3.4.2"
  compatibility: "Python 3.9+ with python-pptx and Pillow. PyMuPDF for PDF sources. LibreOffice for slide previews"
---

# 从研究论文制作学术演示稿

先确认听众、时长、页数、语言和模板要求。围绕一个研究问题安排叙事，依次交代方法、关键发现、适用范围与下一步。每页只承担一个主要任务。

## 一、核对工单与材料

在同一个终端会话执行下列命令。若任务文件、输入或技能目录另有指定，请先调整变量。输入和程序目录保持只读，每项任务使用独立的工作目录和输出目录。

```bash
SKILL_DIR="${SKILL_DIR:-/skills/weekly-skill}"
INPUT="${INPUT:-/input}"
CASE="${CASE:-$INPUT/case.json}"
WORK="${WORK:-/app/work}"
OUT="${OUT:-/app/output}"
ENGINE="$SKILL_DIR/scripts/ppt_engine.py"
SPEC="$WORK/deck-spec.starter.json"
python3 -B "$ENGINE" init --case "$CASE" --input "$INPUT" --work "$WORK" --output "$OUT"
```

先读任务文件，列出 `case_id`、交付文件、必填字段与允许的状态。再读 `corpus-digest.md`、`pptx-inventory.json` 和 `inputs-inventory.csv`。定位论文页码、原始表、可用图、模板母版及占位符，回看原文确认单位与脚注。
检查点保存当前进度。打开 `$SPEC`，把自动建议改成与工单和原文一致的方案。

## 二、填写本次规格

1. 填 `deck_title`、`audience`、`slide_count_target`、`time_budget_minutes` 和 `output_pptx_name`。从材料新建用 `mode` 的 `from_template`，有指定模板时填 `template_rel` 并查阅实际版式。
2. 为 `slides` 的每一页写 `slide_number`、`narrative_role`、`title`、`bullets` 和 `speaker_notes`。标题点出发现或问题。讲稿解释如何读图、结果为何重要及其局限，最后一句引出下一页。
3. 在 `source_anchors` 中按 `source_rel`、`locator`、`quote` 记录证据。定量结论逐项检查组名、方向、均值和误差。对于 95% CI [1.5, 2.7] 这类明确区间，核对同一条证据中的水平和两端。区间写法不同或跨表时回看原文。多来源时用 `claim_links` 绑定对应引文。图号、页码与实验读数分开核对。
4. 直接看精确值时用原生 `table`，比较趋势或组别时用 `chart`。从论文裁图用 `pdf_crop` 和同页引文。图注说明单位和比较范围。表格太长时分页并重复列名。
5. 按讲述重点分配 `seconds`。三分钟及以上默认预留一分钟，可用 `reserve_seconds` 修改。核对正文与问答时长，把省略材料和备用回答放入 `omitted_items` 与 `backup_qa`。

可参照[可执行示例](assets/deck-spec-template.json)的字段组合。[参数和判读规则](references/domain-rules.md)说明如何处理特殊输入。
示例中的文件名、读数和结论只对应随包合成材料。

## 三、生成并复核

```bash
python3 -B "$ENGINE" build --case "$CASE" --input "$INPUT" --work "$WORK" --output "$OUT" \
  --spec "$SPEC" --index "$WORK/material-index.json"
```

正式交付时尽量渲染预览。`--no-preview` 适合快速检查草稿，无法验证字体替换、裁切或实际行距。如果工单要求 PDF，应在能渲染的环境完成。

- 在 `deck_contact_sheet.png` 检查整套节奏，再放大 PDF 或逐页 PNG 看标题、图表标签、脚注与裁切。打开 PPTX 确认表格、图表与讲稿可以继续编辑。
- 对照 `evidence-map.csv`、`claim-source-map.json` 与 `chart-data-audit.csv` 检查页码、关键数值、图表缓存和内嵌工作簿。用 `page-audit.json` 复核表格与版式。
- 对照 `talk-timing.csv` 和 `speaker-notes.md` 排练。`review_required` 为真时，按提示修正证据、内容或布局。只做结构校验的草稿应注明预览缺口。

先看 `validation.json` 和 `run-manifest.json`。核对实际文件、当前输入和本次构建记录。

```bash
python3 -B "$OUT/verify_delivery.py" --input-dir "$INPUT" --with-domain --allow-review --report "$WORK/delivery-review.json"
```

## 四、交付与修正

- 对照 `result.json` 和 `delivery-review.json`。只有必交件齐全且 `complete` 为真时才报告完成。
- `REVIEW` 仅表示待核稿可打开。明确列出页码、引文疑点与预览缺口，未核实的结论不得当成定论。
- 只对能定位的问题修正一轮，输入改变后重新 `init`。仍有缺口时交付已核实部分，列明限制和文件位置。
