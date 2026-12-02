# 5-Minute Offline Reviewer Guide — `academic-fidelity-polish` v2.0.0

This guide lets any reviewer or maintainer verify package integrity, deterministic fidelity checks, end-to-end pipeline execution, and Harbor contract readiness completely offline in under 5 minutes.

## 1. Package Hygiene Check

Verify the skill root contains `SKILL.md` (with valid YAML frontmatter), `README.md`, `REVIEWER_GUIDE.md`, `LICENSE.txt`, `scripts/`, `assets/`, `references/`, `examples/`, and `tests/`, with **zero** `__pycache__`, `.pyc` bytecode, symlinks, external dependencies, or pre-baked official case answers.

## 2. Run the Full Offline Regression Suite

From the `academic-fidelity-polish/` root directory:

```bash
python3 -B -m unittest discover -s tests -v
```

Expected: all offline tests pass (`OK`) with zero network access and zero `.pyc` files written (`sys.dont_write_bytecode = True`).

## 3. Run the 12-Trap Adversarial Capability Verifier

```bash
python3 -B scripts/eval_metrics.py --verify-traps
```

Confirms live in <1 second that `fidelity_audit.py` catches:
- parenthesized inequality direction flip (`(latency ≤ 8 ms)` → `(latency > 8 ms)`) and deleted inequality operator (`p < 0.05` → `p = 0.05`);
- compound unit swap (`10 mg/kg` → `10 mg/L`) and chemical/bio subscript corruption (`PM2.5` → `PM10`);
- author-year citation corruption (`(Smith et al., 2020)` → `(Smyth et al., 2020)`) and supplementary figure panel swap (`Supplementary Fig. S2a` → `S2b`);
- cross-sentence hedge swap, correlation-to-causation upgrade, and cross-sentence negation shift;
- while **never** false-failing on currency (`$50 ... $80`), hyphen-to-en-dash ranges (`10-20 min` → `10–20 min`), or bilingual `图 2a` / `2 小时` ↔ `Fig. 2a` / `2 h` alignment.

## 4. Walk Through a Full End-to-End Synthetic Demo

```bash
python3 -B scripts/prepare_manuscript.py \
  --input examples/demo_en_abstract_source.md \
  --termbase examples/demo_en_abstract_termbase.json \
  --style abstract_en \
  --out-dir /tmp/afp_demo_work

python3 -B scripts/apply_edits.py \
  --source /tmp/afp_demo_work/source.txt \
  --units /tmp/afp_demo_work/units.jsonl \
  --patches examples/demo_en_abstract_patch.json \
  --edits-out /tmp/afp_demo_work/change-log.jsonl \
  --target-out /tmp/afp_demo_work/polished.md \
  --overwrite

python3 -B scripts/fidelity_audit.py \
  --source /tmp/afp_demo_work/source.txt \
  --target /tmp/afp_demo_work/polished.md \
  --edits /tmp/afp_demo_work/change-log.jsonl \
  --termbase examples/demo_en_abstract_termbase.json \
  --style abstract_en \
  --report /tmp/afp_demo_work/fidelity-audit.json \
  --render-report /tmp/afp_demo_work/change-report.md \
  --require-full-coverage \
  --strict-warnings
```

Inspect `/tmp/afp_demo_work/diagnostics.json`, `/tmp/afp_demo_work/change-report.md`, and `/tmp/afp_demo_work/fidelity-audit.json`.

## 5. Harbor & Evaluation Readiness Checklist

- Uses `python3` across all commands; Python 3.9+ stdlib only; resolves bundled `assets/` relative to `SKILL_ROOT`, never CWD.
- Preserves exact `case_id` type/value, declared top-level fields, schema types/enums/nested required keys, and verifies referenced artifact paths via `--case` + `--result`.
- Explicitly separates `material_missing`, `needs_human_review`, and `execution_error`.
- Contains zero fabricated benchmark results and clearly labels `examples/` as synthetic fixtures.
