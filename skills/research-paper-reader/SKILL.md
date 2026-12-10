---
name: research-paper-reader
description: Structured scientific paper reader and evidence-linked comprehension engine supporting JSON/MD/TXT/CSV/TSV/DOCX/XML/HTML/TeX and native PDF inputs. Automates full-section numbered-paragraph extraction, structured multi-section reading (methods, experimental conditions, results, figures/tables, limitations, and conclusions), exact paragraph_id and 5-level verbatim quote grounding, reported-vs-inferred claim stratification, literal numeric fidelity checks, and honest missing-information reporting with standalone verify_qa.py.
---

# Research Paper Reader (`v1.0.0`)

Read and synthesize scientific papers across full sections, tables, and figure captions into structured, evidence-linked answers — separating verbatim `reported` measurements from `inferred` syntheses, preserving exact numbers/units/conditions, anchoring every claim to real `paragraph_id` + verbatim quotes, and honestly flagging unreported details without fabricating facts.

## Fast 2-Step Workflow

### Step 1: Extract Full Numbered Paragraphs & Build Reading Digest (`init`)

```bash
python3 /skills/weekly-skill/scripts/qa_engine.py init \
  --case /input/case.json \
  --input /input \
  --work /app/work \
  --output /app/output
```

Read `/app/work/corpus-digest.md` (34 KB) and `/app/work/question-brief.md` (and `/app/work/full-paper-paragraphs.md` if the paper exceeds 34 KB). Inspect `case_id`, `paper_id`, `material_version`, all sections (Abstract, Methods, Results, Discussion, Tables, Figure Captions, References), and `/input/case.json` `output_contract`.

### Step 2: Populate Structured Reading Spec & Build Verified Bundle (`build`)

Update `/app/work/qa-spec.starter.json` -> `/app/work/qa-spec.json`:
- **`answers[]`**: Cover 100pct of target questions / reading sub-tasks with canonical `status` (`answered` / `partial` / `insufficient_evidence` / `input_error`), explicit `conditions[]`, and `unanswered_parts[]` whenever anything is not reported in the paper.
- **`claims[]`**: Classify every claim honestly as `reported` (explicitly stated or measured in source) vs `inferred` (cross-paragraph synthesis), and bind every claim to `evidence[]` (`paragraph_id` + verbatim `quote` verified via `snap_quote_5level`).
- **Numeric & Condition Fidelity**: Preserve exact numbers, units, error bars, sample sizes, baselines, and experimental conditions verbatim in `reported` claims.
- **`coverage`**: Record `read_sections[]`, `unread_sections[]`, and `reasons[]` honestly (plus `exceptions[]` for any unreadable companion file and `contract_fields` for extra `/input/case.json` keys).

Write `/app/work/answer.md`, then run:

```bash
python3 /skills/weekly-skill/scripts/qa_engine.py build \
  --spec /app/work/qa-spec.json \
  --answer-file /app/work/answer.md \
  --case /input/case.json \
  --input /input \
  --index /app/work/material-index.json \
  --work /app/work \
  --output /app/output \
  --legacy-answers-out /app/answers.json
```

Inspect `/app/output/validation.json`; resolve any quote, coverage, or numeric warning before finalizing.

## Non-Negotiable Paper-Reading Discipline

1. **Full-Paper Cross-Section Coverage**: Integrate Methods, Results, Tables, Figure Captions, Discussion, and Limitations — never rely on Abstract alone.
2. **Exact Verbatim Quote Grounding**: Anchor every substantive claim to a real `paragraph_id` and continuous verbatim excerpt (`snap_quote_5level`).
3. **Reported vs Inferred Stratification**: Keep measured paper facts (`reported`) cleanly distinct from analytical synthesis (`inferred`), and preserve numbers/units/conditions verbatim.
4. **Honest Refusal on Missing Details**: State explicitly when a parameter, ablation, or scope condition is not reported in the source rather than extrapolating.

## Deliverables Under `/app/output/`

- `result.json` (plus optional `/app/answers.json` mirror), `qa-report.md`, `evidence-links.csv`, `validation.json`
- Standalone `verify_qa.py` (verifies question coverage, paragraph anchors, verbatim quotes, and input immutability)

In your final reply, concisely present structured paper findings per question with experimental conditions, `[paragraph_id]` verbatim quotes, `reported`/`inferred` distinction, unreported gaps, and `/app/output/` deliverables.
