---
name: figure-text-bilingual-fixer
description: Correct scientific labels, symbols, formulas and Chinese/English/bilingual text on raster figures (G04). Uses a vision-first AI image-editing workflow with zero-truncation glossary prompt packing, Before/After/Diff and native-resolution 2x2 visual tile auditing, direct high-fidelity delivery (plus optional zero-drift feathered composite and Pillow typesetting fallbacks), and zero-false-positive Harbor contract verification.
license: MIT
metadata:
  version: "2.4.1"
  compatibility: "Python 3.9+ with Pillow (optional fontTools / tesseract)"
---

# 科研绘图｜G04 文字修正与中英双语排版（v2.4.1）

> 预算护栏：**64 请求 / 900 秒 / 16,384 tokens**。按 **盘点词表 (`init`) → 视觉优先 AI 精修与原分辨率核查 (`audit`) → 契约零误报交付 (`build`)** 3 步闭环，详尽提示词模板与字段见 [references/domain-rules.md](./references/domain-rules.md)。

## 硬红线（紧扣 4 大评分维度）
1. **文字、数字与符号 100% 精准**：严格按 `/input/task.md`、`terms.json` 与 `font_rules.json` 执行；逐字符保留大小写（`MAPs→MMPs`、`mW≠MW`）、正负号、上下标（`°C`/`±`/`≤`/`≥`/`μ`/`cm⁻²`/`CO₂`）、希腊字母、数学公式与全部科学限定语，绝不为缩短文字而删减限定词或擅自意译未授权术语。
2. **语言版本绝对纯净**：严格按 `capability_scope.json` + `/input/task.md` 锁定 `en` / `zh` / `bilingual`；**绝不因任务说明用中文书写就把要求英文的图改译成中文**；仅在 `/app/output/` 输出目标语言唯一成品图（中间候选图一律留在 `/app/work/`，禁止在 `/app/output/` 遗留多余语言变体图）。
3. **排版清晰 + 非目标图形原样保真**：长标题与双语标签平衡折行（不压框、不遮挡、不裁边、不缩小至难以阅读）；要求删除的标签/阈值彻底擦净无残影；除目标文字外，原有曲线、图标、生物/算法结构、箭头、配色与逻辑关系完整保留。

## 第 1 步：盘点输入与全量词表打包（`init`）

```bash
S=/skills/weekly-skill/scripts
python3 "$S/label_fix_guard.py" init --case /input/case.json --input /input --work /app/work --output /app/output
cp /app/work/labels-spec.starter.json /app/work/labels-spec.json
```

只首次复制 `starter.json`。阅读 `/app/work/corpus-digest.md`（汇集 `environment/resources.yaml` 可用生图/编辑模型、`capability_scope.json`、`font_rules.json` 与完整无截断 `terms.json` / `keep_terms`）及 `/app/work/edit-prompt-pack.md`，并直接查看 `/input/original.png` 核对每处目标文字位置与上下文。

## 第 2 步：视觉优先 AI 精修与原分辨率核查（主轨道）

1. **高精度单次提示词修图**：调用 `environment/resources.yaml` 提供的平台生图/编辑模型，传入 `/input/original.png` 与精确修改清单（逐条写出 `原文字 → 精确目标文字` / `彻底删除并自然补全局部底色`、完整 `terms.json` 映射、`keep_terms` 冻结清单、长标题 2 行平衡折行要求，以及“除目标文字外全图图形/曲线/箭头/配色/未列出文字 100% 不动”），保存候选图至 `/app/work/candidate_1.png`（绝不虚报未发生的模型调用）。
2. **只读视觉差值与原分辨率 2×2 分块审计**：
   ```bash
   python3 "$S/label_fix_guard.py" audit --source /input/original.png --final /app/work/candidate_1.png --work /app/work
   ```
   打开 `/app/work/audit_sheet.png`（`Before | After | Diff(×5)`）以及密集流程图/小公式场景下的 `/app/work/audit_tiles/tile_01.png`…（100% 原分辨率左右对照），逐一核查 4 项：
   - **文字与符号**：拼写、中文笔画、大小写、公式上下标、正负号、单位与词表映射是否零差错；
   - **语言与删除**：单语纯净度是否达标（无未授权残余源语），删除项/多余阈值是否彻底擦净零残影；
   - **排版与间距**：长标题/双语折行是否平衡美观、无重叠拥挤裁边；
   - **非目标图形**：`Diff` 中曲线、箭头、图标、框线、配色是否保持完整忠实。
3. **择优交付与定点返修（最多 2–3 轮）**：
   - 若发现 1–2 处错字、笔画模糊、漏译、折行拥挤或删字残影：直接把当前较优候选图（或原图）回传生图模型做**针对性第 2 轮精修**（保存 `/app/work/candidate_2.png` 并重跑 `audit` 复查）。
   - **默认直出交付（零裁边/零接缝风险）**：一旦目视确认全部文字、排版及非目标图形干净准确，直接复制最佳候选图至 `/app/output/figure.png`（`labels-spec.json` 保持 `"edit_mode": "model_direct"`，无需强行手估像素框回贴！）。
   - **按需兜底工具（仅在确实需要时使用）**：
     - 仅当 `Diff` 显示生图模型明显破坏/畸变了框外非目标曲线或图标时，可用 `/app/work/grid_overlay.png` 读框并执行零漂移羽化回贴：`label_fix_guard.py composite --source /input/original.png --edited /app/work/candidate_1.png --spec /app/work/labels-spec.json --output /app/work/composited.png --work /app/work --feather 3 --tone-match`，对比 `composited.png` 与原候选图，**谁视觉更干净就用谁**作为 `/app/output/figure.png`！
     - 仅当无可用生图模型或需纯单色底简单文字兜底时，使用 `typeset.py`。

## 第 3 步：诚实登记核验台账并契约交付（`build`）

在 `/app/work/labels-spec.json` 中如实填好 `requested_language_mode`、`edit_mode`（默认 `"model_direct"`）、每条已目视确认的 `labels[]`（含 `original_text`、`expected_text`、删除项设 `action: "delete"` 与 `expected_text: ""`、`verified_in_figure: true`），并将 `font_rules_followed`、`non_target_graphics_preserved` 置为 `true`（词表中未出现在原图的条目列入 `not_in_figure_terms`）：

```bash
python3 "$S/label_fix_guard.py" build --spec /app/work/labels-spec.json --case /input/case.json --input /input --work /app/work --output /app/output
python3 /app/output/verify_labels_fix.py /app/output
```

确认输出 `BUILD PASS`、`VERIFY PASS` 且 `/app/output/result.json` 中 `"status": "completed"` 后，简明汇报修改清单、语言版本核验与非目标图形保真结果。
