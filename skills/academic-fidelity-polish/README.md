# Academic Fidelity Polish (`academic-fidelity-polish`)

> Challenge: 写作02｜学术语言润色 (`product-arena-02-7051d92d`) | Version: `2.0.0` | License: MIT | Runtime: Python 3.9+ stdlib only (zero network, zero external dependencies)

## What Problem This Skill Solves

General LLM polishing frequently fails researchers in four concrete ways:
1. **Silent semantic & epistemic drift** — upgrading `suggest`/`初步表明` to `demonstrate`/`证明`, dropping `may`/conditions, turning `associated with` into `caused`, or flipping `≤ 8 ms` to `> 8 ms`.
2. **Whole-manuscript inconsistency** — drifting hyphenation (`machine-learning` vs `machine learning`), UK/US spelling mix, inconsistent `Fig.`/`Figure`, and undefined or late-defined abbreviations across chapters.
3. **Chinglish / register mismatch** — either leaving stiff literal translations unaddressed, or rewriting entire paragraphs so aggressively that reviewers cannot tell what changed or verify provenance.
4. **High manual rework & provenance bugs** — copying every sentence verbatim into a diff log introduces typos, dropped lines, and wasted turns on long manuscripts.

**`academic-fidelity-polish` v2.0** solves all four with a **4-stage deterministic + dual-channel pipeline**:

```
Source (.md / .txt / .tex / .docx / multi-chapter)
  │
  ▼ Stage 1: scripts/prepare_manuscript.py
    • Lossless exact-span segmentation → units.jsonl (guaranteed byte-exact round-trip)
    • Per-unit Fact & 4-Tier Epistemic Ledger
    • Pre-Edit Diagnostic Radar → diagnostics.json (cross-chapter drift, abbreviation lifecycle,
      UK/US mix, hype/colloquial/Chinglish flags, grammar traps, source placeholders & dangling refs)
  │
  ▼ Stage 2: Dual-Channel Minimum Edit + scripts/apply_edits.py
    • Channel A (4-pass minimum edit) + Channel B (adversarial semantic readback / back-translation)
    • Agent writes compact edits-patch.jsonl (only edited or uncertainty-annotated units)
    • Deterministic merge → 100%-coverage change-log.jsonl + lossless polished.<ext>
  │
  ▼ Stage 3: scripts/fidelity_audit.py
    • Hard checks: numbers & sig-figs, compound units (mg/kg, kJ·mol⁻¹), numerical bounds & endpoints,
      indexed sci-tokens (CO2, PM2.5, IL-6), smart math (currency-safe), code/URL/DOI/Bohr blocks,
      ordered citations (numeric/LaTeX/Bohr/Author-Year), canonical cross-refs, termbase & bilingual
      alignment, English & Chinese-English abbreviation first-use, and Harness output_contract
    • Epistemic checks: per-unit 4-tier epistemic ladder, negation, causality, direction & scope
    • Deterministic Markdown diff renderer → change-report.md
  │
  ▼ Stage 4: scripts/eval_metrics.py (Optional Researcher & QA Toolkit)
    • Computes all 7 blind-review metrics & A/B deltas from real scorecards
    • Runs 12 offline synthetic adversarial verification probes (--verify-traps)
```

## Directory Layout

| Path | Role |
| --- | --- |
| `SKILL.md` | Agent operating playbook (trigger gate, priority rules, 4-step workflow, exception routing) |
| `scripts/text_extract.py` | Strict UTF-8 / mojibake inspection + pure-stdlib `.docx` / `.tex` / `.md` / multi-file extraction |
| `scripts/invariants_core.py` | Shared fact, epistemic-tier, consistency, and diagnostic engine |
| `scripts/prepare_manuscript.py` | Stage 1 lossless segmenter, fact ledger, and pre-edit diagnostic radar |
| `scripts/apply_edits.py` | Stage 2 compact patch merger (supports split, contiguous `merge_with`, protected-block guard) |
| `scripts/fidelity_audit.py` | Stage 3 fidelity/termbase/style/contract auditor + `--assemble` + `--render-report` |
| `scripts/eval_metrics.py` | Reusable scorecard calculator & 12-trap offline synthetic capability verifier |
| `assets/style-profiles.json` | 8 reusable genre style profiles (`journal_en/zh`, `abstract_en`, `grant_zh/en`, `rebuttal`, `thesis_zh/en`) |
| `assets/termbase-template.json` | Bilingual + monolingual termbase schema template |
| `assets/termbase-example-biomed.json` | Synthetic interdisciplinary termbase example |
| `assets/scorecard-template.json` | Reusable blank blind-evaluation scorecard |
| `references/editing-rules.md` | Practitioner editing rules, 4-tier epistemic ladder, 5-genre register matrix, Chinglish guide |
| `references/contracts.md` | Exact schemas for `units.jsonl`, `edits-patch.jsonl`, `change-log.jsonl`, termbases, and Harness `result.json` |
| `references/edge-cases.md` | Playbook for ultra-long drafts, encoding errors, CJK/EN/JA mixed text, termbase conflicts, source gaps |
| `references/style-profile.md` | Cross-chapter manuscript style record template |
| `references/self-evaluation.md` | Controlled A/B benchmark protocol & capability boundary matrix |
| `examples/` | Clearly labeled **synthetic** end-to-end examples (EN abstract, ZH-EN grant, adversarial edge cases) |
| `tests/` | Offline unittest regression suite (zero network, zero bytecode) |

## Installation & Quick Verification

Copy the entire `academic-fidelity-polish/` directory into your Agent's skill discovery path (e.g., `/skills/weekly-skill` in Bohrium). No `pip install` or API keys required.

Run the complete offline test suite and synthetic trap verification from the skill root:

```bash
python3 -B -m unittest discover -s tests -v
python3 -B scripts/eval_metrics.py --verify-traps
```

## Honest Scope & Boundaries

Deterministic scripts eliminate silent numerical, compound-unit, inequality, citation, cross-reference, formula, terminology, and lexical-epistemic drifts, and cut Agent token/copy-paste overhead via compact patching. They **do not** prove full scientific validity or resolve subtle discourse/pronoun semantics on their own—every edit still undergoes Channel-B semantic readback, and unresolved source gaps or domain ambiguities are surfaced explicitly as `material_missing` or `needs_human_review`.
