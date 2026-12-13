---
name: figure-local-version-editor
description: Localized scientific figure editing and multi-round version-lineage protection engine (G03). Locks the exact base version in versions.json, provides coordinate grid overlays and resolution-aligned feathered zero-drift back-compositing (`outside_changed_pixels == 0`), emits Before|After|Diff(x6) audit sheets, before_after.png, changes.md, and non-blocking result.json.
license: MIT
metadata:
  version: "2.0.0"
  compatibility: "Python 3.9+ with Pillow & numpy"
---

# 科研绘图｜G03 局部修改与连续版本保护（v2.0）

> 预算护栏：**64 请求 / 900 秒 / 16,384 tokens**。按 **锁定底图版本与网格读数 (`init`) → 局部编辑与羽化零漂移回贴 (`composite`) → 放大复核与非阻断交付 (`build`)** 3 步闭环。

## 四条硬红线
1. **严禁选错底图**：严格依据 `/input/versions.json` 锁定指定轮次底图与 SHA-256，完整延续前轮全部已确认修改。
2. **仅改目标、保护区数学零漂移**：非目标对象、标注、背景保持原样；利用羽化回贴保证 `outside_changed_pixels == 0`。
3. **禁止捏造实验细节**：不凭空添加未给科学细节或改写文字组（归 G04）。
4. **交付四件套**：`/app/output/figure.png`、`before_after.png`、`changes.md`、`result.json` 与 `verify_local_edit.py`。

## 第 1 步：锁定版本谱系并生成坐标网格图（`init` + `grid`）

```bash
S=/skills/weekly-skill/scripts
python3 "$S/local_edit_guard.py" init --case /input/case.json --input /input --work /app/work --output /app/output
cp /app/work/edit-spec.starter.json /app/work/edit-spec.json
python3 "$S/zero_drift_compositor.py" grid --source /input/<LOCKED_BASE.png> --out /app/work/grid_overlay.png
```

阅读 `/app/work/corpus-digest.md`（核对 `versions.json` 指定底图、前轮保留项与 `environment/resources.yaml` 生图工具），打开 `/app/work/grid_overlay.png` 精准读取局部编辑框坐标 `x0,y0,x1,y1`。

## 第 2 步：执行局部编辑 + 羽化零漂移回贴（`composite`）

1. 基于锁定底图调用平台生图/编辑模型完成目标局部修改（保存原模型输出至 `/app/work/model_edited.png`）。
2. 执行分辨率对齐与**框内羽化零漂移回贴**（确保框外受保护像素与锁定底图逐像素 100% 一致，并生成 `Before | After | Diff(×6)` 审核板）：
```bash
python3 "$S/zero_drift_compositor.py" composite \
  --base /input/<LOCKED_BASE.png> --edited /app/work/model_edited.png \
  --output /app/output/figure.png --box <x0,y0,x1,y1> --feather 3 \
  --audit-out /app/work/audit_sheet.png --report-out /app/work/composite-report.json
```
（若编辑区域较分散难以手标，可用 `--auto-boxes` 自动聚类高变化区。）

## 第 3 步：目视复核与非阻断交付（`build`）

目视检查 `/app/work/audit_sheet.png`，确认局部融合自然、保护区 `outside_changed_pixels == 0`、前轮修改完整延续。完善 `/app/work/edit-spec.json`，运行默认非阻断构建（`rc=0`，问题写入 `validation.json` 供修正重跑至 `BUILD PASS`）：
```bash
python3 "$S/local_edit_guard.py" build --spec /app/work/edit-spec.json \
  --case /input/case.json --input /input --work /app/work --output /app/output
python3 /app/output/verify_local_edit.py /app/output
```
