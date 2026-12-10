# Academic Translation & Bilingual Fidelity Rules

1. Lock every domain term in `terminology_glossary[]` and block all `forbidden_variants` across abstract, body, captions, and footnotes.
2. Preserve exact significant digits (`1.50 != 1.5`), comparison operators (`<`, `<=`, `>`, `>=`, `!=`), `sci_tokens` (`CO2`/`PM2.5`/`IL-6`), and compound-unit denominators (`mg/kg` != `mg/L`).
3. Preserve canonical cross-reference IDs (`Fig. 2a` <-> `图 2a` allowed; `2a` -> `2b` forbidden) and numeric/author-year citations (`[1]`, `(Smith et al., 2020)`).
4. Keep epistemic hedging (`may`, `suggests`, `preliminary`, `初步表明`) and negation scope faithful without escalating to unhedged proof.
