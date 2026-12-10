# Minimal Demo — `grant-proposal-architect`

This demo includes `/input/sample-case.json`, `/input/organizer-workorder.json`, and an external published source paper (`external_source_paper.md` by Chen et al. 2024).
- Drafts all 7 grant sections directly insertable into a proposal (`grant-draft-sections.md`).
- Aligns 2 objectives 1-to-1 to research contents, technical route steps, and quantitative KPIs (`element-alignment-matrix.csv`).
- Strictly attributes Chen et al. (2024) to `external_author_source` and flags missing real-applicant pilot data, glovebox/ALD access, and institutional sign-offs in `applicant_confirmations_required[]`.

Run `tests/test_workflow.py` to execute the full `init -> build --strict -> verify_grant_proposal.py` pipeline.
