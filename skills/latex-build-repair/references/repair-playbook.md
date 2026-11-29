# LaTeX diagnosis and repair playbook

Use this reference after reading the case and establishing the root document. Read the section for the observed failure, plus the final verification section. Preserve the case's template, scientific facts, and explicit engine requirements over any generic preference here.

## 1. Locate causes rather than symptoms

Read `build-report.json`, the selected job's complete `.log`, and the relevant source around each reported file and line. TeX's first visible message is not always the first independent cause: an earlier unmatched brace, missing file, or package option conflict can invalidate later definitions. Follow the source inclusion order and classify messages into these groups:

| Evidence | Likely subsystem | Productive next check |
|---|---|---|
| `File '….cls' not found` | Template dependency | Restore the supplied class and companion files; verify case-sensitive paths. |
| `File '….sty' not found` | Package dependency | Identify whether the package is required by the class, original source, or a new edit. |
| `Option clash for package …` | Load order/options | Find class-enabled and duplicate loads; consolidate options at one justified location. |
| `Command … already defined` | Macro conflict | Locate both definitions; avoid overwriting template commands globally. |
| `Undefined control sequence` | Missing definition or cascade | Identify the exact token and check package, spelling, scope, and preceding errors. |
| `Environment … undefined` | Package/class definition | Check the exact environment name and which package supplies it. |
| `Missing $ inserted`, `Extra }`, `Runaway argument` | Delimiters/nesting | Inspect the first unmatched math or brace boundary, not every later message. |
| `Extra alignment tab` | Table row structure | Compare each row's alignment-token count with the column specification. |
| `File … not found` after figure/bibliography inclusion | Resource path | Check literal path, case, extension, and location relative to the root. |
| `Citation … undefined` | Citation/backend/passes | Verify the key, `.bib` resource, backend, and complete build sequence. |
| `Reference … undefined` | Label/pass convergence | Check unique labels and rerun after resolving earlier errors. |
| font-not-found or fontspec errors | Engine/font availability | Verify the exact installed font name and whether the required engine supports it. |
| `Overfull \hbox` | Rendered layout | Inspect the page and repair the local paragraph, equation, or table causing overflow. |

Use the command-specific logs for bibliography tools. Do not reinterpret a nonzero exit, timeout, or absent log as success merely because an older PDF exists. The build runner replaces the selected job's PDF and log before compilation to prevent that stale-artifact error.

If the same edit-and-build strategy fails twice, reduce the problem in a disposable copy: retain the class, the smallest relevant preamble, and one failing environment. A minimal reproduction is diagnostic evidence, not the final deliverable. Transfer the justified repair back to the full project and rerun it.

## 2. Template and document structure

- Keep the required `\documentclass`, class options, template-provided commands, and section hierarchy. Do not switch to `article` or another convenient class to evade an error.
- Compare required metadata against the template examples: title, authors, affiliations, corresponding author, abstract, keywords, funding, declarations, and dates as applicable. Distinguish intentionally omitted optional fields from missing required fields.
- During migration, map content element by element from the authoritative manuscript. Preserve source wording and claim strength; do not add affiliation, funding, ORCID, email, or other metadata that the material does not establish.
- Inspect class-loaded packages before adding another copy. Package order changes should be narrow and explained in the change record.
- For local macros, preserve their arguments and intended scope. Commands containing `@` normally require a package/internal-macro context; do not blindly insert `\makeatletter` around document text without locating the source convention.
- Respect explicit compilation flags and shell-escape policy. If minted, external graphics, or another external program is unavailable, record that dependency instead of silently changing the scientific content or enabling unsafe execution.

## 3. Mathematics and numbering

Check the original mathematical expression before changing its TeX representation. Extraction from PDF can lose delimiter sizes, hats, vector arrows, subscripts, or equation alignment; inspect the rendered source page when needed.

- Use `amsmath` environments supported by the class. In `align`, `&` marks alignment and `\\` ends rows; do not use an alignment character merely for spacing.
- Choose starred/unstarred or `equation`/`split` structures to preserve the intended numbering. Place `\label` inside the numbered environment it identifies. Use `\eqref` or the template's convention instead of literal equation numbers.
- Do not introduce `\tag` values copied from another version unless the task explicitly asks for fixed numbering. Automatic numbering can legitimately change when content moves between templates.
- Repair unmatched `\left`/`\right`, braces, and math/text transitions at their actual positions. For a multiline expression, use suitable fixed-size delimiters or an environment that supports the intended breaks.
- Preserve roman/upright conventions for descriptive subscripts, operators, and units as required by the field and template. Do not change a variable's meaning merely to make notation look conventional.
- Wide equations require local structural treatment—aligned breaks, a `split`, or a justified multline layout. Global shrinking can make notation unreadable and conceal an incorrect formula.
- After rebuilding, compare rendered delimiters, indices, accents, alignment, number, and reference with the authoritative expression. Extracted text alone is insufficient for mathematical layout verification.

## 4. Tables, figures, and floats

### Tables

- Count columns in the declaration and alignment tokens in every row, including multiline cells and `\multicolumn` entries. Keep `\\` outside commands where the syntax requires it.
- For wrapped content, use an explicit total width and appropriate paragraph or `tabularx` columns rather than relying on overflow. In two-column layouts, establish whether the table is meant to span one or both columns before using a starred float.
- Preserve every reported number, sign, uncertainty, unit, and header association. Do not round values to make columns fit.
- Use `booktabs`, `longtable`, `multirow`, or `siunitx` only when compatible with the template and the needed structure. A long table is not interchangeable with a floating `table` environment.
- Avoid `\resizebox` or global font reduction as the default response to width warnings. Prefer meaningful column widths, wrapping, or page-spanning placement; if scaling is explicitly required, inspect legibility afterward.
- Resolve overfull boxes in the actual final layout. A source-only count of characters does not establish that a table fits.

### Figures and floats

- Verify included image paths, formats supported by the selected engine, and dimensions. Do not substitute a screenshot of TeX source for a real editable figure or table.
- Keep captions and labels in the order required by the class so references resolve to the correct counter. Check that subfigure packages do not conflict with the template.
- Treat float placement as a layout constraint, not a reason to delete content. If an explicit placement policy is supplied, honor it; otherwise prefer template-compatible placement and inspect the result.
- Compare regenerated figures or tables with original values. If vector/raster originals are missing, identify the exact reconstruction limit rather than claiming identity.

## 5. Cross-references and bibliographies

A standard BibTeX sequence is engine → `bibtex` → engine → engine; biblatex with Biber is engine → `biber` → engine → engine. Chapter- or unit-level bibliographies can require additional auxiliary jobs. Additional passes may be needed for labels, tables of contents, or glossary-like material. Continue until rerun warnings disappear and generated state such as `.aux`, `.toc`, `.lof`, and `.lot` is stable, within the declared pass limit; a first-pass TOC can need another engine pass even without an explicit rerun warning.

- Match citation keys exactly, including case. Check `\bibliography` resources or `\addbibresource` paths relative to the root and build setup.
- Determine the backend from biblatex options. Do not run BibTeX against a Biber-configured document merely because BibTeX happens to exist.
- Treat malformed `.bib` syntax, duplicate keys, missing fields, and unsupported entry types as separate issues. Correct only fields established by supplied records; unknown metadata remains unknown.
- Never invent a DOI, title, author list, volume, or pages to eliminate a warning. If the task allows bibliographic lookup, verify the record independently and retain the source.
- Do not replace unresolved `\cite`, `\ref`, or `\eqref` with hard-coded labels. That suppresses evidence of a broken link and becomes wrong after edits.
- Generated `.bbl` files may be retained for inspection but do not replace the editable `.bib` source unless the case specifically requests a self-contained bibliography artifact.
- If a bibliography tool's cache or environment is the suspected cause, use its actual diagnostic output. Avoid broad cache deletion or an unrelated package change.

## 6. Unicode, fonts, and engine constraints

Honor `% !TEX program` directives and class documentation. `fontspec`, `xeCJK`, and many CJK thesis configurations commonly require XeLaTeX; LuaTeX-specific packages require LuaLaTeX. The build script's automatic selection is a heuristic only when no explicit requirement exists.

For a font error, inspect the exact family name and available font-discovery tools. An installed font under a different family name is not evidence that the requested font matched. Record substitutions and any visual differences. For pdfLaTeX Unicode failures, determine whether the source declared the correct input encoding or whether the required template/engine was mistakenly changed; do not delete non-ASCII scientific text to make compilation pass.

## 7. Rendered and semantic inspection

Inspect both source and final PDF. Use text extraction for factual comparisons and rendered pages for notation, clipping, font, and float issues. At minimum inspect the first page, every previously failing page, wide tables/equations, the bibliography, and any page with suspicious extraction or an abnormal page break.

Maintain traceability for consequential content:

| Output item | Authoritative input | Change made | Verification | Remaining uncertainty |
|---|---|---|---|---|
| Formula/table/citation/section | File plus page, section, or line | Actual source edit or `unchanged` | Build evidence plus text/render inspection | Specific unresolved item, if any |

A different template may change line breaks, numbering, and page locations legitimately. Do not describe those expected differences as scientific discrepancies. Conversely, matching page appearance alone does not prove that values, math, or links are correct.

## 8. Rebuild and status rules

Perform one final build from the delivered source tree with no dependence on editor state, stale auxiliary files, or undeclared personal files. Use the build runner's `--clean` guard with a new or empty build directory and a pristine source tree; it refuses generated source-local auxiliary state or nonempty output directories instead of reusing or deleting them. Keep the exact command sequence, complete compiler log, categorized diagnostics, generated-state convergence history, and source/PDF hashes. If package, font, or platform versions materially affect the result, record only versions observed through tools or logs.

Use status conservatively:

- **Completed:** all requested editable and compiled artifacts exist; required checks were performed; no unresolved material issue remains.
- **Partial:** useful editable output exists, but a specific requested artifact, source fact, or verification remains incomplete.
- **Blocked:** a missing resource, tool, permission, or contradictory requirement prevents the requested result. Include any independently useful partial artifacts and exact evidence.

A successful compiler command with unresolved references is not a completed build. A blocked compiler with a carefully edited source is not a total failure: deliver that source and the blocker truthfully. Do not claim a visual check, reproducibility check, or semantic comparison that was not actually performed.

## 9. Reusable delivery and comparison checklist

This checklist supports independent review; it is neither a whiteboard nor a substitute for the platform's fixed cases. Mark an item only from an inspected artifact or recorded command. Use `not applicable` with a reason rather than silently skipping a requested check.

### Completion and editability

- [ ] `case_id`, every original `output_contract` field, main editable artifact, status, uncertainties, and change records are present and consistent.
- [ ] The delivered tree contains the required `.tex` root, subfiles, local class/style files, `.bib` records, figures, and other declared dependencies; it does not depend on an editor session or an undeclared personal path.
- [ ] The requested class/template, engine, required metadata, section structure, and audience/format constraints are satisfied.
- [ ] A compiled PDF is included when available and required; a partial result retains independently useful editable source and exact blocker evidence.
- [ ] `delivery-validation.json` is valid for the claimed status, including artifact containment and explicitly unavailable/null partial artifacts.

### Scientific and typesetting fidelity

- [ ] Important values, terminology, formulas, table cells, citations, and key claims map to an input file plus page, section, or line; no unverified source detail was added.
- [ ] Mathematical alignment, delimiters, indices, units, numbering, and references were checked in the rendered output, not only in extracted text.
- [ ] Table headers, spans, units, column widths, and float placement were inspected for clipping and overlap; no value was altered merely to improve fit.
- [ ] Citation keys, bibliography entries, cross-references, and numbering match the supplied records and respond correctly to another clean build.
- [ ] Modifications and unconfirmed items are explicit, including unfavorable or unresolved results.

### Build and reproducibility evidence

- [ ] The exact root, engine, backend, commands, pass count, and tool version were recorded from the executed build rather than assumed.
- [ ] The final engine log has no errors, unresolved citations/references, or rerun request; generated state is stable. Historical diagnostics that were resolved are not confused with final diagnostics.
- [ ] The final successful build used `--clean`, a new/empty build directory, and a source tree free of generated auxiliary state.
- [ ] Source-tree and PDF hashes are recorded. A second build was compared at the appropriate level: bytes when identical, otherwise page/text/rendered content with the cause of byte variation stated.
- [ ] Package/font provenance and platform limitations are included only where observed and relevant.

### Fair baseline/Skill comparison evidence

Use the same original input, template/tool environment, task, and comparable resource conditions for baseline and Skill runs. Retain the original baseline report; do not reconstruct it from memory. Compare actual rather than imagined quantities:

| Comparison question | Evidence to retain |
|---|---|
| Did completion or correctness improve? | Baseline and final status, independent root-cause lists, unstructured-to-editable artifact changes, and the same semantic/render checks on both outputs. |
| Did diagnosis become more efficient? | Actual command count and timestamps, engine/bibliography invocations, distinct repair iterations, and any avoided unsuccessful strategy supported by logs. |
| Did the new method matter? | Generated-state convergence history, dependency-closure decisions, categorized diagnostics, and a specific failure that the method detected or avoided. |
| Where is the boundary? | Missing tools/fonts, dynamic TeX constructs, manual template constraints, untested visual checks, and any case still partial or blocked. |

A command-count reduction alone does not prove efficiency: fewer passes with an empty TOC or unresolved citations can be worse than a converged build. Likewise, additional passes with stable cross-references can improve quality. Report both outcomes and cost, and leave scoring to the platform. Never invent a baseline, repetition, wall-clock measurement, benchmark result, or improvement percentage.


## Verify the delivery against the recorded clean build

After the clean build of the delivered project, pass its JSON report to `validate_delivery.py --build-report /app/output/build/build-report.json` along with the normal case, result and output arguments. Validation recomputes hashes for the current PDF and source tree and checks the clean build status. The report, PDF and delivered tree must be within the output directory. After edits, rebuild from the final tree and rerun the check. Inspect the actual PDF separately for layout and content.
