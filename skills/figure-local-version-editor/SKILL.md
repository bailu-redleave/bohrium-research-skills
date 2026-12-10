---
name: figure-local-version-editor
description: "Localized scientific figure editing and multi-round version-lineage protection engine (G03, challenge-0000dcf9). Locks the exact specified base version from versions.json (preventing regression of prior confirmed edits), guides localized image-model editing with strict protected-region masks, supports optional pixel-exact background compositing outside the edit bbox, auto-generates side-by-side before_after.png and pixel-diff metrics, and emits changes.md + contract-adapted result.json."
---

# 科研绘图｜G03 局部修改与连续版本保护 (`figure-local-version-editor` v1.0.0)

在单轮及连续多轮科研插图局部修改中，严格锁定 `versions.json` 指定的底图版本与历史已确认改动，只修改指定目标对象的颜色/材质/形状/替换素材，保护全部非目标对象与背景原样不变，并自动产出 `figure.png`、`before_after.png`、`changes.md` 与合规 `result.json`。

## 快速两步工作流

### 第一步：锁定指定底图版本、修改对象与保护范围 (`init`)

```bash
python3 /skills/weekly-skill/scripts/local_edit_guard.py init   --case /input/case.json   --input /input   --work /app/work   --output /app/output
```

阅读 `/app/work/corpus-digest.md`。核对 `versions.json` 指定的底图文件名与 SHA-256、前几轮已确认且必须延续的修改、本次唯一目标对象/替换素材（如 `reference.png`）、受保护的非目标区域以及 `/input/case.json` 的 `output_contract`。

### 第二步：执行局部编辑并生成对照图、像素差异与版本日志 (`build`)

1. 基于锁定的底图（严禁选错历史底图！），按案例要求调用沙箱生图/编辑模型或精准局部合成，将修改后的真实图稿保存至 `/app/output/figure.png`。
2. 如只需改动明确矩形区域且需绝对零像素漂移保护其余区域，可在 `/app/work/edit-spec.json` 中提供 `composite_edit_bbox: [x0, y0, x1, y1]`，引擎会自动将框外受保护像素与锁定底图精确回贴融合。
3. 完善 `/app/work/edit-spec.json`（填写 `locked_base_image`、`base_version_label`、`prior_confirmed_edits_preserved[]`、`target_edit_summary`、`protected_regions[]`），运行校验与打包：

```bash
python3 /skills/weekly-skill/scripts/local_edit_guard.py build   --spec /app/work/edit-spec.json   --case /input/case.json   --input /input   --work /app/work   --output /app/output   --strict
```

目视检查生成的 `/app/output/before_after.png`，确认局部修改自然融合、保护区零漂移、历史修改完整保留。

## 四条不可违背的 G03 红线

1. **严禁选错底图**：必须以 `versions.json` 指定底图为起点并记录 SHA-256，完整延续前轮已确认改动。
2. **仅改目标、锁定保护区**：非目标对象、标注、背景保持原样，不顺手重绘整图。
3. **禁止捏造实验细节**：不凭空添加原图不存在的科学细节或成组文字改写（归 G04）。
4. **完整交付四件套**：`/app/output/figure.png`、`before_after.png`、`changes.md`、`result.json` 及 `verify_local_edit.py`。
