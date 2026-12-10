---
name: figure-text-bilingual-fixer
description: "Scientific figure text correction, formula/unit fixing, and Chinese/English bilingual label typesetting guard (G04, challenge-f2630d48). Parses /input/font_rules.json and optional /input/terms.json glossary, enforces 100pct exact spelling/symbol/glossary compliance and requested-language-only output without altering non-target graphics or arrows, and delivers figure.png, labels_check.json, and contract-adapted result.json."
---

# 科研绘图｜G04 文字修正与中英双语排版 (`figure-text-bilingual-fixer` v1.0.0)

对科研图稿执行定点文字/缩写/公式修正（如 `MAPs -> MMPs`、阈值删除）及按确认词表（`terms.json`）的中文/英文/双语排版切换——确保所有科学符号、数字与术语逐字准确、排版清晰无重叠、非目标图形与指示关系零改动，并严格交付 `figure.png`、`labels_check.json` 与合规 `result.json`。

## 快速两步工作流

### 第一步：读取字体规范、权威词表与目标修正点 (`init`)

```bash
python3 /skills/weekly-skill/scripts/label_fix_guard.py init   --case /input/case.json   --input /input   --work /app/work   --output /app/output
```

阅读 `/app/work/corpus-digest.md`。核对 `font_rules.json`、全部 `terms.json` 权威词表映射、目标语言版本（仅输出案例要求的中文/英文/双语版本，不额外多出未要求的语言版！）以及 `/input/case.json` 的 `output_contract`。

### 第二步：执行定点文字更新并完成逐条标签核对 (`build`)

1. 保持原有图形结构、配色与箭头指示关系完全不变，仅更新目标文字标签/公式/语言版本，将更新后的真实图稿保存至 `/app/output/figure.png`。
2. 逐条目视核对 `/app/output/figure.png` 中每一个目标标签（防拼写错字、上下标丢失、文字溢出或遮挡图形），填完 `/app/work/labels-spec.json`。
3. 运行确定性词表与标签完整性校验：

```bash
python3 /skills/weekly-skill/scripts/label_fix_guard.py build   --spec /app/work/labels-spec.json   --case /input/case.json   --input /input   --work /app/work   --output /app/output   --strict
```

## 四条不可违背的 G04 红线

1. **逐字逐符号零差错**：专业缩写（如 `MMPs`）、数学符号、单位、上下标与 `terms.json` 映射 100% 精准。
2. **严格遵守要求语言版本**：按案例要求输出中文、英文或双语，不生成未要求版本。
3. **排版易读且非目标图形零改动**：换行、字号与间距合理，原有图形、颜色与箭头关系原样不变。
4. **交付三件套**：`/app/output/figure.png`、`labels_check.json`、`result.json` 及 `verify_labels_fix.py`。
