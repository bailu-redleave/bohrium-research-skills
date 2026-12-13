---
name: research-paper-reader
description: Scientific Reading Client MVP combining full-paper PDF/DOCX/HTML/TeX/JSON extraction, physical-vs-printed page mapping & scanned-PDF detection, selection-anchored Q&A with 5-level verbatim quote grounding, persistent annotations vault (JSON/CSV), interactive jump-to-anchor `reader-client.html`, and non-blocking convergence.
license: MIT
metadata:
  version: "2.0.0"
  compatibility: "Python 3.9+ stdlib (+ optional silent PyMuPDF/fitz)"
---

# Scientific Reading Client MVP (`v2.0.0`)

> Budget guard: **64 requests / 900 s / 16,384 tokens**. Execute an end-to-end **Open -> Locate (Physical/Printed Page + Paragraph) -> Selection Q&A -> Persist Annotations -> Export Interactive Reader Client** loop in 3 clean commands.

## Four Hard Reading-Client Red Lines
1. **Exact Source Anchoring (`paragraph_id` + Page + Verbatim Quote)**: Every answer and annotation binds directly to a verified `paragraph_id`, physical/printed page, and 5-level snapped verbatim excerpt.
2. **Physical vs Printed Page & Scanned-Layer Honesty**: Record physical vs printed page offsets and explicitly flag scanned PDFs lacking a text layer instead of guessing.
3. **Reported vs Inferred Stratification**: Keep verbatim paper measurements (`reported`, exact numbers/units/conditions) strictly separate from analytical synthesis (`inferred`), and declare unreported gaps honestly.
4. **Persistent & Re-openable Export**: Emit `result.json`, `annotations-vault.json`, `annotations.csv`, `page-map.json`, `reader-client.html` (click any note to jump & highlight the exact paragraph), and `verify_qa.py`.

## Step 1: Index Paper Sections & Numbered Paragraphs (`init`)

```bash
S=/skills/weekly-skill/scripts
python3 "$S/qa_engine.py" init --case /input/case.json --input /input --work /app/work --output /app/output
cp /app/work/qa-spec.starter.json /app/work/qa-spec.json
```

Read `/app/work/corpus-digest.md` and `/app/work/question-brief.md` (and `/app/work/full-paper-paragraphs.md` if >34 KB).

## Step 2: Populate Selection-Anchored Reading Spec, Build Non-Blocking & Export Reader Client MVP

Edit `/app/work/qa-spec.json` (`answers[]`, `claims[]` with `reported`/`inferred`, verbatim `evidence[]`, `conditions[]`, `unanswered_parts[]`, `coverage`, `contract_fields`), write `/app/work/answer.md`, and run (default non-blocking `rc=0`):

```bash
python3 "$S/qa_engine.py" build --spec /app/work/qa-spec.json --answer-file /app/work/answer.md \
  --case /input/case.json --input /input --index /app/work/material-index.json \
  --work /app/work --output /app/output --legacy-answers-out /app/answers.json
python3 "$S/reader_client_mvp.py" --spec /app/work/qa-spec.json --index /app/work/material-index.json \
  --input /input --output /app/output
python3 /app/output/verify_qa.py /app/output
```
