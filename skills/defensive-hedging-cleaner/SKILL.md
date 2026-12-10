---
name: defensive-hedging-cleaner
description: "Redundant defensive-hedging cleanup and scientific boundary preservation engine for Chinese/English academic manuscripts (challenge-44dab433, DW02). Separates ungrounded defensive padding (strawman-then-deny generalizations, phantom confounders, repetitive self-undermining caveats) from genuine documented scientific boundaries (non-random design, negative/null results, documented limitations, locked spans); verifies numeric, boundary, and lock preservation; supports keeping accurate drafts unchanged; emits unified DW02 JSON (case_id, result.text, evidence, status, uncertainties)."
---

# 科研写作｜冗余防御性表达清理引擎 (`defensive-hedging-cleaner` v1.0.0)

对照研究记录与编辑要求，精准清理科研成稿中无材料支撑的疑虑、先设立再否认的强主张与反复削弱已有发现的空泛退让——同时 100% 保留真实数据、比较对象、阴性结果、研究记录明确交代的设计边界与授权外锁定文本，输出完整可直接使用的新版正文及可复核改动依据（DW02 统一 JSON 契约）。

## 快速两步工作流

### 第一步：对照研究记录定位候选冗余退让与真实边界 (`init`)

```bash
python3 /skills/weekly-skill/scripts/hedging_audit_engine.py init \
  --case /input/case.json \
  --input /input \
  --work /app/work \
  --output /app/output
```

阅读 `/app/work/corpus-digest.md`。逐项核对研究记录、完整原稿和编辑要求，将稿件中的限定语清晰划分为两类：
- **可清理的冗余防御性表达**：研究记录未报告的臆测混杂因素、先虚设“适用所有情况”再否认的稻草人退让、反复削弱已有发现的空泛免责语（如“结果仅供参考”“尚不足以得出确切结论”）。
- **必须原样保留的真实科学边界**：非随机/横断面/单中心等真实设计边界、阴性或无统计学差异结果、研究明确报告的局限、精确数值/区间/比较对象，以及授权外锁定文本。若原稿本已准确克制，可保持原样（`no_edit_needed: true`）。

### 第二步：最小必要清理与边界保真核验 (`build`)

编辑 `/app/work/hedging-spec.starter.json` -> `/app/work/hedging-spec.json`：
- **`revised_text`**: 完整可直接使用的修订稿正文（若原稿无需修改则填原文并设 `no_edit_needed: true`）。
- **`protected_numbers[]`**: 列出研究记录中的关键数值、区间与样本量，引擎确定性校验零丢失。
- **`protected_boundaries[]`**: 列出必须保留的真实设计边界、阴性结果与局限原句或短语，防止误删。
- **`locked_spans[]`**: 列出授权外不得改动的锁定片段，引擎核验逐字未变。
- **`major_edits[]`**: 逐条记录主要改动（`edit_id`、`hedge_category`、`original_excerpt`、`revised_excerpt`、`material_basis`）。

运行严格核验并生成最终交付物：

```bash
python3 /skills/weekly-skill/scripts/hedging_audit_engine.py build \
  --spec /app/work/hedging-spec.json \
  --case /input/case.json \
  --input /input \
  --index /app/work/material-index.json \
  --work /app/work \
  --output /app/output \
  --strict
```

修复所有 `--strict` 报错直至 `validation.json` 为 `PASS`。

## 五条不可违背的清理红线

1. **绝不误删真实科学边界**：非随机设计、阴性结果、明确报告的局限与忠实翻译不是多余设防，严禁删除。
2. **准确稿可保持原样**：修改字数与删除量不代表质量；对照材料确认原稿合理时直接保留并说明依据。
3. **事实、数值与锁定范围零漂移**：`protected_numbers[]`、`protected_boundaries[]` 与 `locked_spans[]` 全部由脚本确定性校验。
4. **每处主要改动绑定材料依据**：所有删改均在 `major_edits[]` 与 `evidence[]` 中给出原文摘录与材料依据。
5. **DW02 统一 JSON 契约**：交付 `/app/output/result.json`（含 `case_id`、`result.text`、`evidence`、`status`、`uncertainties`）。

## `/app/output/` 交付清单

- `result.json`、`revised-manuscript.md`、`major-edits.csv`、`validation.json`、`verify_hedging_clean.py`
