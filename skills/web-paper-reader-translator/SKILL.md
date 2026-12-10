---
name: web-paper-reader-translator
description: "Browser-grounded scientific webpage paper extraction and paragraph-aligned bilingual translation using Chromium/Playwright and deterministic DOM parsing — stripping nav/ads/related clutter, preserving headings/equations/sub-superscripts/metadata, enforcing unified terminology glossaries, and anchoring every paragraph to exact DOM fingerprints."
---

# Web Scientific Paper Reader & Translator (`v1.0.0`)

Run real, auditable scientific browser and Datasette CUA workflows using preinstalled Chromium 141 / Playwright 1.56.0, MV3 manifest verification, deterministic HTML main-body extraction, and committed-download SHA-256 checkpointing — strictly separating organizer-local HTTP snapshots from live publishers with zero challenge bypass or synthetic comparisons.

## Fast 2-Step (+ Real Browser/Checkpoint) Workflow

### Step 1: Inventory Snapshots, MV3 Manifests, URLs & Runtime (`init`)

```bash
python3 /skills/weekly-skill/scripts/browser_cua_engine.py init \
  --case /input/case.json \
  --input /input \
  --work /app/work \
  --output /app/output
```

Read `/app/work/browser-digest.md` and `/app/work/dom-inventory.json`. Inspect `environment/resources.yaml` for exact Chromium/Playwright/Datasette endpoints.

### Step 1b: Execute Real HTML Extraction / Playwright Chromium / Checkpointed Downloads

- Extract noise-free scientific body blocks (preserving `<sub>`/`<sup>`/equations/headings/DOM fingerprints):
```bash
python3 /skills/weekly-skill/scripts/browser_cua_engine.py extract-html \
  --html /input/<ARTICLE>.html --out /app/work/extracted-dom.json
```
- When Playwright + local Datasette/HTTP UI is active, execute the verbatim full-text query, exact filters, multi-page pagination (deduplicating across pages), and save real PNG screenshots under `/app/output/screenshots/`. Load MV3 extensions with real Chromium flags (`--load-extension`) where required by the case.
- Run committed-download checkpointing (supports interrupt/resume, 2nd-run idempotence, explicit 404 recording, and changed-identity SHA-256 refusal):
```bash
python3 /skills/weekly-skill/scripts/browser_cua_engine.py download-checkpoint \
  --manifest /app/work/download-manifest.json --out-dir /app/output/downloads
```

### Step 2: Enforce 8 Browser/CUA Guardrails & Emit Deliverables (`build --strict`)

Edit `/app/work/cua-spec.starter.json` -> `/app/work/cua-spec.json` and run:

```bash
python3 /skills/weekly-skill/scripts/browser_cua_engine.py build \
  --spec /app/work/cua-spec.json \
  --case /input/case.json \
  --index /app/work/material-index.json \
  --work /app/work \
  --output /app/output \
  --strict
```

Fix every `--strict` error until `validation.json` reports `PASS`.

## Five Hard Browser & CUA Red Lines

1. **Snapshot HTTP vs Live Publisher Separation**: Never misrepresent organizer-local snapshots/Datasette as live external publisher coverage.
2. **Zero Challenge Bypass / Zero Synthetic Comparisons**: Halt and log explicit local 404, auth-wall, CAPTCHA, or changed-identity refusals; never pass synthetic translation or agent comparisons as real runs.
3. **Noise-Free Scientific Extraction**: Strip nav/ads/related clutter while preserving equations, `<sub>`/`<sup>`, numbers, authors, journals, and exact DOM fingerprints.
4. **Committed-Download Checkpoint & Idempotence**: Verify downloaded file SHA-256 matches catalog records 1-to-1; re-runs must skip committed downloads without duplication and refuse altered content hashes.
5. **MV3 Least-Privilege & Trace Completeness**: Audit every `manifest.json` (`manifest_version=3`, minimal `permissions`/`host_permissions`, `service_worker`) and record step-by-step reproducible `operation_trace[]`.

## `/app/output/` Deliverables

- `result.json`, `browser-report.md`, `extracted-records.csv`, `operation-trace.json`, `validation.json`, `verify_browser_cua.py` (+ rendered PNG screenshots & downloaded artifacts when run in Harbor)
