# Content and visual review

Use this for PDF-to-LaTeX reconstruction and template migration. Write the report after rendering the final build from the delivered source tree. Pass its actual path as `--review-report /app/output/build/content-review.json` and set `--review-kind pdf-to-latex` or `--review-kind template-migration` on the final delivery validation command. Keep the case's original result fields and use its evidence field if it has one.

| Report key | What to record |
|---|---|
| `case_id`, `kind` | Exact case identifier and the same review kind passed to the validator. |
| `source_tree_sha256`, `pdf_sha256` | Copy both from the verified final clean build report. Recheck affected content and pages after any change. |
| `content` | A map with entries `sections`, `equations`, `tables`, `figures`, and `citations`. For each present category, use `{"status":"checked","samples":[…]}`. Each sample gives a source page or section, a target TeX file and label or line, and an observation describing what was compared. A category absent from the actual input uses `{"status":"not_applicable","reason":"…"}`. |
| `visual` | List of rendered samples. Each has `page` (one-based PDF page number), `status` set to `checked`, `image` (PNG path relative to output), and `observation` describing the inspection. |
| `unchecked_required` | List required regions or checks still missing, with the reason and impact. Leave this empty only when required checks are complete. |

For each content sample use keys `source`, `target`, and `observation`. Include all task-critical items, first-page metadata, and representative examples of the other categories. Inspect previously broken pages, wide equations and tables, and the bibliography where present. Use the original PDF or manuscript to resolve extraction errors. If a required equation, semantic region, or visual check remains unresolved, retain the evidence and mark the result partial.
