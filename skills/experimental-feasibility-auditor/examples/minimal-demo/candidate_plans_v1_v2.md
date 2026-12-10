# Synthetic Versioned Candidate Plans (`candidate_plans_v1_v2.md`)

> Illustrative synthetic planning fixture only; not an actual lab protocol or vendor quote.

## Candidate Plan `plan_v1` (Draft v1)
- Hypothesis: Higher sintering temperature increases halide pellet ionic conductivity.
- Parameters: Anneal at 1150 C for 12 hours in Tube_Furnace_TF1000, followed by 8 hours EIS.
- Materials: 6 batches LiCl_Precursor_Batch (6 * 600 = 3600 USD) + 12 h furnace (600 USD) + 8 h EIS (320 USD) = 4520 USD.
- Controls: Not specified in v1 draft.
- Risk/Fallback: Not specified in v1 draft.
- Ethics/Safety: Inert argon glovebox handling noted; institutional EHS checklist pending.

## Candidate Plan `plan_v2` (Revised v2)
- Hypothesis: Controlled annealing at 650 C maximizes density without volatilization compared to unannealed control pellet.
- Controls: Include 2 unannealed baseline control pellets and 1 blank cell check.
- Parameters: Anneal at 650 C for 10 hours in Tube_Furnace_TF1000 (within 200 to 1000 C), followed by 6 hours EIS.
- Materials & Cost: 3 batches LiCl_Precursor_Batch (3 * 600 = 1800 USD) + 10 h furnace (500 USD) + 6 h EIS (240 USD) = 2540 USD (within 4000 USD cap).
- Schedule: 10 h anneal + 6 h EIS + 8 h sample prep = 24 hours active time (within 60 h cap); 5-day precursor procurement prerequisite.
- Risk/Fallback: Retain 1 spare batch for lot-variance repeat; abort run if furnace drift exceeds +-10 C.
- Ethics/Safety: No human/animal subjects; requires institutional EHS sign-off for anhydrous halide glovebox transfer before execution.
