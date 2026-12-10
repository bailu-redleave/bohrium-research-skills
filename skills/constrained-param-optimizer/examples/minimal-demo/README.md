# Minimal Demo — `experimental-plan-architect`

This self-contained demo illustrates refining `draft_plan_v1.md` against `resource_booking_contract.csv` and `sample-case.json`:
- Trims the out-of-range 750 degC furnace target down into the TF-800 ceiling (`[350, 650]` degC, refined top level 550 degC).
- Reconciles itemized costs (`<= 1200 USD`) and protocol schedule (`<= 18 h`).
- Adds confounder-mapped controls (dark adsorption blank, support-only negative control, commercial P25 positive benchmark).
- Replaces vague safety notes with concrete quantitative stop-loss triggers and fallback protocols.

Run `tests/test_workflow.py` to execute the full `init -> build --strict -> verify_plan_design.py` pipeline on this demo.
