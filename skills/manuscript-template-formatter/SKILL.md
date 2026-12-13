---
name: manuscript-template-formatter
description: Academic manuscript template formatting and lossless fidelity engine supporting Markdown/TXT/LaTeX/DOCX inputs and emitting openable editable `.docx` (configured with supplied `Liberation Serif` per template font revision 3), `.md`, optional rendered PDF/PNG previews via headless LibreOffice, verbatim numeric preservation (`check_literal_numbers_preserved`), figure/table caption and cross-reference auditing, and standalone `verify_formatting.py`. Use when formatting academic manuscripts to match journal or thesis templates without losing text, numbers, equations, tables, or references.
---

# Academic Manuscript Template Formatter (`v2.0.0`)

Format academic manuscripts to match target journal or thesis templates — extracting explicit layout rules, generating openable editable `.docx` (using supplied **`Liberation Serif`**) and `.md` outputs plus optional rendered PDF/PNG previews, while enforcing 100% lossless numeric, structural, caption, and cross-reference preservation.

## Fast 2-Step Workflow

### Step 1: Inventory Manuscript, Template Rules, Structure & Fonts (`init`)

```bash
python3 /skills/weekly-skill/scripts/format_engine.py init \
  --case /input/case.json \
  --input /input \
  --work /app/work \
  --output /app/output
```

Read `/app/work/corpus-digest.md` (32 KB) and `/app/work/inputs-inventory.csv`. Inspect source manuscript headings, figure/table captions and body cross-references, equations, footnotes, reference entries, target template rules, supplied `Liberation Serif` availability, and `/input/case.json` `output_contract`.

### Step 2: Populate Format Spec & Build Openable Liberation Serif Bundle (`build`)

Update `/app/work/format-spec.starter.json` -> `/app/work/format-spec.json`:
- **`source_manuscript_rel`**: Point to the primary `/input/` manuscript file (`.md`, `.txt`, `.tex`, or `.docx`) for deterministic numeric and content-retention verification.
- **`template_spec`**: Specify `template_name`, `columns` (`1` or `2`), **`font_family: "Liberation Serif"`** (supplied font per organizer revision 3; never specify unavailable proprietary fonts like Times New Roman), `font_size_pt`, `line_spacing`, `margins_mm`, `heading_numbering`, `caption_style`, `reference_style`, and `font_substitution_note`.
- **`formatted_sections[]`**: Provide complete, lossless formatted manuscript sections (`level` 1–3, `heading`, `content`) preserving 100pct of source text, numbers, units, captions, equations, footnotes, and reference entries verbatim.
- **`compliance_checklist[]`** & **`change_log[]`**: Record item-by-item template verification and exact formatting edits.
- **`contract_fields`**: Populate any extra keys required by `/input/case.json`.

Optionally write `/app/work/answer.md`, then run:

```bash
python3 /skills/weekly-skill/scripts/format_engine.py build \
  --spec /app/work/format-spec.json \
  --answer-file /app/work/answer.md \
  --case /input/case.json \
  --input /input \
  --index /app/work/material-index.json \
  --work /app/work \
  --output /app/output \
```

If headless LibreOffice renders `/app/output/formatted-manuscript-page*.png`, inspect the rendered preview visually; fix any `--strict` error until `validation.json` reports `PASS`.

## Non-Negotiable Template Formatting Rules

1. **Use Supplied `Liberation Serif` Font**: Apply `Liberation Serif` across `word/styles.xml` and `word/document.xml`; never falsely claim unavailable proprietary fonts were embedded.
2. **100% Lossless Content & Numeric Fidelity**: Never silently delete paragraphs, alter numbers/units, rasterize equations/tables, or truncate references (`check_literal_numbers_preserved` + char-retention guard).
3. **Verifiable Openable Deliverables**: Emit valid, self-verified OpenXML `formatted-manuscript.docx`, `formatted-manuscript.md`, `template-spec.json`, `formatting-checklist.csv`, `change-log.json`, and optional rendered PDF/PNG previews.
4. **Cross-Reference & Caption Integrity**: Verify every `Figure N`/`Table N` reference matches its numbered caption and record honest warnings for any unresolved gaps.

## Deliverables Under `/app/output/`

- `formatted-manuscript.docx` (real openable OpenXML using `Liberation Serif`), `formatted-manuscript.md`, plus optional `formatted-manuscript.pdf` & `formatted-manuscript-page*.png`
- `result.json`, `template-spec.json`, `formatting-checklist.csv`, `change-log.json`, `input-provenance-audit.json`, `operations-log.json`, `validation.json`
- Standalone `verify_formatting.py` (verifies openable DOCX XML, `Liberation Serif` font declaration, and input SHA-256 immutability)

In your final reply, concisely summarize extracted template parameters, `Liberation Serif` compliance, lossless content/numeric/cross-reference audit results, preview rendering status, and `/app/output/` deliverables.

> **Non-blocking convergence (`v2.0.0`)**: `build` writes full deliverables and logs any diagnostic issues into `/app/output/validation.json` without blocking exit (`rc=0`); inspect and re-run once if warnings appear.
