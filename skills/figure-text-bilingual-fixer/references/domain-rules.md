# G04 科研图文字修正与中英双语排版 — 领域规则、字段字典与提示词模板

## 1. 核验与排版核心规则
1. **词表方向与覆盖**：
   - `terms.json` 含显式 `source/target`（或 `original/replacement`、`before/after`）时严格按给定方向；
   - 仅含 `en/zh` 双列时，目标语言为 `en` 按 `zh → en` 核验，为 `zh` 按 `en → zh` 核验；
   - 若参考词表包含原图中确实不存在的条目，须在 `labels-spec.json` 的 `not_in_figure_terms` 中逐项登记并说明原因，不得静默忽略或虚构修改。
2. **双语与删除特例**：
   - `requested_language_mode == "bilingual"` 时，每条普通译文必须设置两行 `display_text`（例如 `"特征提取\nFeature Extraction"`）；
   - 双语同时纠错（如原文 `Guage` 改为中文 `雨量计` 且英文修正为 `Gauge`）时，保持 `original_text: "Guage"`，设 `approved_secondary: "Gauge"` 与 `display_text: "雨量计\nGauge"`；
   - 中英共用科学符号/缩写（如 `MMPs`、`pH`、`DNA`）无需强行双行，写明 `shared_label_reason` 即可；
   - 删除标签或多余阈值设 `action: "delete"`、`expected_text: ""`、`display_text: ""`。
3. **字体与尺寸约束**：
   - `init` 自动扫描容器已安装 CJK/Latin 字体并填入 `labels-spec.starter.json` 的 `font_file`（也支持填 `"AUTO"` / `"AUTO_CJK"` / `"AUTO_LATIN"` 自动解析）；
   - 轨道 B 自动求 `font_rules.json` 中 `min_px/max_px` 与 `min_pt/max_pt`（按真实 DPI 换算）的交集；DPI 冲突时必须回到原始规格核对；
   - 不得缩小至 `min_px`/`min_pt` 下限以下硬塞文字，应优先扩展留白框、合理换行或使用轨道 A 重排。
4. **对比度与笔画擦除**：
   - `typeset.py` 逐行在笔画核心像素上计算 WCAG 亮度对比度第 10 百分位（`contrast_p10_by_line`，默认门槛 `3.0`）；
   - 浅色纹理底图去深色旧字时，在 `box` 内指定紧贴旧字的 `erase_box` 与 `dark_ink_threshold`（如 `150`），脚本仅替换旧字笔画区并自动对齐周边纸面色温，严禁把邻近细线或箭头框入 `erase_box`。

## 2. 生图/编辑模型精确提示词模板（轨道 A）
调用 `environment/resources.yaml` 提供的平台生图/编辑模型时，按以下结构编写提示词：

```text
Edit ONLY the specified text labels in this scientific figure. Keep ALL non-target graphics,
curves, data points, icons, arrows, borders, layout, aspect ratio, colors, and unlisted text
100% identical to the original image.

Target language mode: <zh | en | bilingual>
Typography constraints: <font_family / size / clean anti-aliased rendering / no overlap>

Exact label changes (follow spelling, case, units, subscripts/superscripts verbatim):
1. [Region / Position]: "<original_text>" -> "<exact target text or 2-line bilingual text>"
2. [Region / Position]: "<original_text>" -> REMOVE cleanly and restore local background

Hard rules:
- Do NOT abbreviate, paraphrase, or drop qualifiers/units (e.g., preserve mW vs MW, minus sign, Greek letters).
- Do NOT translate terms not listed above or alter arrows/legends/axis ticks.
- Output at the exact same aspect ratio and crisp high resolution as the input.
```

生图返回后，**务必先用 `label_fix_guard.py composite` 执行自动尺寸对齐与框内羽化零漂移回贴**，再打开 `/app/work/audit_sheet.png` 逐个放大核查每条文字与差值图。

## 3. `labels-spec.json` 核心字段速查
| 字段 | 适用模式 | 说明 |
|---|---|---|
| `edit_mode` | 通用 | `model_composite`（轨道 A 零漂移回贴）/ `model_full_canvas`（整图模型重排）/ `typeset`（轨道 B 精排）/ `external` |
| `requested_language_mode` | 通用 | `zh` / `en` / `bilingual` |
| `composite_report` | `model_composite` | `/app/work` 下的回贴报告文件名（默认 `composite-report.json`） |
| `typeset_report` | `typeset` | `/app/work` 下的排版报告文件名（默认 `layout.json`） |
| `protected_boxes` | 通用 | 禁止改动的邻近图形像素框列表 `[[x1,y1,x2,y2], ...]` |
| `not_in_figure_terms` | 通用 | `terms.json` 中确认未出现在原图的词条排除清单 |
| `labels[].box` | 局部改图 | 目标修改像素框 `[左, 上, 右, 下]`（右下不含） |
| `labels[].verified_in_figure` | 通用 | 必须在实际目视查看终图并核对逐字无误后才可设为 `true` |
| `contract_fields` | 通用 | 案例 `output_contract` 要求的附加顶层字段（不覆盖系统校验状态） |

## 改图路径与独立复核

### 轨道 A（优先：复杂科研图、纹理背景、上下标公式、整图流程图翻译）
1. 查 `corpus-digest.md` 中的 `environment/resources.yaml` 与可用生图/编辑工具，将 `/input/original.png` 传入平台生图模型，按 `references/domain-rules.md` 模板给出精确修改清单（原词 → 权威目标词、目标语言、禁改区域），保存生图结果至 `/app/work/model_edited.png`（不虚报未发生的模型调用）。
2. 执行自动尺寸对齐 + **框内羽化零漂移回贴**（消除生图模型常见分辨率微变与框外扩散漂移，数学保证 `outside_changed_pixels == 0` 且生成 `Before | After | Diff(×6)` + 2× 局部放大审核板 `/app/work/audit_sheet.png`）：

```bash
python3 -B "$S/label_fix_guard.py" composite \
  --source /input/original.png --edited /app/work/model_edited.png \
  --spec /app/work/labels-spec.json --output /app/output/figure.png \
  --work /app/work --feather 3 --tone-match
```

- 仅当未手填逐项 `box` 时可加 `--auto-boxes` 自动聚类高变化区；在 `labels-spec.json` 写 `"edit_mode": "model_composite"` 与 `"composite_report": "composite-report.json"`。
- 若整图流程图所有节点框整体随译文伸缩导致无法局部回贴，可直存模型终图至 `/app/output/figure.png`，在规格设 `"edit_mode": "model_full_canvas"` 并填写关键 `protected_boxes` 核验漂移。

### 轨道 B（确定性精排：纯色/已去字底图的精准横排、双语两行、阈值删除或无生图模型）
将去字底图存至 `/app/work/clean.png`（纯色底可逐项写 `background` 省去 `--clean`），在 `labels-spec.json` 写 `"edit_mode": "typeset"`、`"typeset_report": "layout.json"` 与每个不重叠 `box`（或 `erase_box` + `dark_ink_threshold`）：

```bash
python3 -B "$S/typeset.py" /input/original.png /app/work/labels-spec.json /app/output/figure.png /app/work/layout.json \
  --rules /input/font_rules.json --clean /app/work/clean.png
```

工具自动按 `font_rules.json` 的 `px`/`pt` 交集取最大字号、保持数字+单位不断行、校验字形 cmap 及每行核心像素亮度比 `contrast_p10 >= 3.0`。

发布复核、变更输出文件或对完整性有疑问时，另行执行下列核验。检查图稿及别名文件摘要、标签逐项确认和构建状态。

```bash
python3 -B /app/output/verify_labels_fix.py /app/output
```

### 原图与术语核对
输入有多张图时按 case.json 的 image 选择原图。若声明的原图不存在，先确认文件，不能用缩略图或参考图替代。
单语纠错时，en、zh 词条中的 wrong_variants 只能精确指向指定语言的唯一规范词。显式 source/target 的方向保持不变。
同一拼写存在多个候选或图内出现多次时逐处核对。保留科学符号、上下标和单位，不能用字符串近似匹配自动改写。

若要求 seam_audit.json，逐框查看内侧两像素环带的原图和成图色差，按白底 sRGB、D65 计算 ΔE76。
环带变化只是复查线索。色差为零也要放大看框内字形和接缝。完成后核对 protected_mae 与 outside_changed_pixels。

直排坐标标题可在对应 labels 项指定 rotate_degrees 为 90 或 -90，正角度为逆时针。给出完整竖向框，避开邻近刻度。
先确认所用字体覆盖上下标和希腊字符。框宽允许时，将 2.4 × 10⁻³ mW 和 p < 0.001 等表达式各放在同一行。窄框需另查换行位置，保留人工指定的分行。仅旋转框内贴片，复核 local_ink_box、最小字号和框外像素。

逐框核对 pixel_check 的 per_box_visible_pixels 和 visible_change_boxes。它们按白底合成后的实际可见变化计算，不能证明文字正确。另查 protected_changed_pixels 和未合成的框外差异。按任务另存的 fixed_figure.png 与接缝报告也需通过最后的文件核对。

## 标签的人工确认

先用待核对的规格运行下方 build 生成核对表。打开 `/app/work/audit_sheet.png` 与 `/app/output/figure.png` 原尺寸复核每一处修改：拼写、正负号、上下标、单位、双语两行（共用缩写填 `shared_label_reason`，纠错双语填 `approved_secondary`）、删除项（`action: "delete"`, `expected_text: ""`）及非目标图形无残影无偏移；若发现错字、截断或漂移，针对性返修（最多 1 轮）。全部目视确认后再将每项 `verified_in_figure`、`font_rules_followed`、`non_target_graphics_preserved` 置为 `true`（词表中确实未出现在原图的条目列入 `not_in_figure_terms`）：
