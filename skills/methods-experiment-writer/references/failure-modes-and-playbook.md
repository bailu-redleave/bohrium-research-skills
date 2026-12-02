# Failure Modes, Innovation Boundaries & Reusable Playbook

This reference documents common failure modes in Methods/Experiments writing, clarifies where this Skill adds measurable value over a bare baseline LLM Agent, and provides three synthetic practice mini-cases.

## 1. Ten High-Frequency Failure Modes & Mitigations

| # | Failure Mode | Typical Baseline Agent Mistake | Skill Mechanism & Mitigation |
|---|---|---|---|
| 1 | **Static config vs CLI override confusion** | Copies `lr=0.001` from `config.yaml`, ignoring `--lr 3e-4` in `run.sh` or `run.log`. | `build_source_digest` ranks `code_default < static_config < cli_override < runtime_log` and flags `override_chain` in `extraction_brief.md`. |
| 2 | **Fabricated smoothness** | Invents plausible defaults (`seed=42`, `PyTorch 2.0`, `80/10/10 split`) to make prose flow. | Zero-fabrication rule + `gap_candidates` + mandatory `author_queries.md` and `[作者确认：…]` markers. |
| 3 | **Unit / scale / bound drift** | Writes `16 h` instead of `16 ms`, `5 mg/mL` instead of `5 μg/mL`, or flips `≤ 8` to `> 8`. | `check_chapter` checks simple, compact (`8ms`), and compound (`mg/mL`) units (`quantity_unit_mismatch`) and comparator bounds (`quantity_bound_mismatch`). |
| 4 | **Scope & stage conflation** | Mixes validation loss with test evaluation, or attributes baseline parameters to the proposed method. | Ledger requires `scope.{object,stage,context}`; `number_scope_mismatch` flags values appearing on lines linked to different entries. |
| 5 | **Broken split arithmetic** | Repeats inconsistent subset counts (`train 800 + val 150 + test 150 = 1000` when total is `1050`). | `dataset_checks` automatically counts CSV/TSV/JSONL rows and flags `split_sum != declared_total`. |
| 6 | **Silent conflict resolution** | Picks one value between two conflicting sources without mentioning the disagreement. | Ledger enforces `>= 2` sources + `author_query` for `conflict`; `conflict_undisclosed_in_prose` warns if prose omits disclosure. |
| 7 | **Truncated large log blind spot** | Reads only the top of a 10 MB log and misses final-epoch metrics at the tail. | `read_text_smart` scans head + tail 256 KiB windows on oversized logs with exact line counting. |
| 8 | **Table-prose divergence** | Updates a parameter in prose (`0.0003`) while `parameter_table.csv` still says `0.001`. | `sync` / `audit --sync` deterministically regenerates `parameter_table.csv`, `evidence_map.md`, and `author_queries.md` from `evidence_ledger.json`. |
| 9 | **Domain mismatch boilerplate** | Forces ML Train/Val/Test headings onto a wet-lab synthesis or observational cohort study. | `task-quality-gates.md` enforces domain triage (Computational vs Wet-Lab vs Clinical) and concrete failure-regime limitations. |
| 10 | **Closed-contract failure** | Adds provenance fields (`sources`, `uncertainty`) into a schema with `additionalProperties: false`. | Automatically routes extra provenance into `run_metadata.json` while keeping `result.json` strictly schema-compliant. |

## 2. Baseline Agent vs Skill Agent Comparison Matrix

| Dimension | Bare Baseline Agent | `methods-experiment-writer` v2.0 | Verifiable Evidence |
|---|---|---|---|
| **Pre-scan & override discovery** | Ad-hoc file reading; frequently stops at first config file. | Multi-format AST/YAML/JSON/CLI/log pre-scan with override-chain & split-sum detection. | `/app/work/source_digest.json` & `extraction_brief.md` |
| **Quantitative fidelity** | No post-draft check on units, bounds, scientific notation, or line-level scope. | Post-draft `Decimal` audit across `3 × 10^-4`, `1,200.75`, compound units, bounds, and `.docx` runs. | `/app/output/audit_report.json` |
| **Sidecar consistency** | Manual CSV/map/query writing often drifts from prose and ledger. | Single-source-of-truth `sync` guarantees zero ledger-to-sidecar drift. | `parameter_table.csv`, `evidence_map.md`, `author_queries.md` |
| **Contract & exception safety** | Frequently drops `output_contract` fields or fails silently on UTF-16/GBK/empty files. | Preserves exact `case_id` & closed/open contracts; flags empty/unreadable/truncated inputs explicitly. | `result.json`, `run_metadata.json`, `file_exceptions` |

## 3. Three Synthetic Practice Mini-Cases

1. **Mini-Case A (ML Config + CLI Override + Missing Seed):**
   Given `config.yaml` (`lr: 0.001`), `train.py` (`default=1e-4`), `run.sh` (`--lr 3e-4`), and `run.log` (`epochs_completed=30`), reconstruct an *Experimental Settings* subsection, table, and reproducibility checklist distinguishing effective `3e-4` from static defaults and flagging absent seed/hardware.
2. **Mini-Case B (Wet-Lab Protocol Reconstruction from Bench Notes):**
   Given unstructured bench notes (`5 mg/mL` reagent stock diluted to `50 μg/mL`, `37 °C` for `45 min`, `n = 3` technical wells in 1 biological batch), draft an executable *Materials & Procedure* section without ML headings and flag `n = 1` biological replicate validity limit.
3. **Mini-Case C (Manuscript Parameter & Unit Revision):**
   Given an existing `.docx` or `.md` Methods draft where `16 ms` became `16 h` and `≤ 8 ms` became `> 8 ms` relative to `bench_config.json`, run `audit` to catch `quantity_unit_mismatch` and `quantity_bound_mismatch`, repair the draft, and emit `change_records.json`.
