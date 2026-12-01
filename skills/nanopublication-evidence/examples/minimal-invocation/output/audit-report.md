# Nanopublication Audit Report

- **Case ID**: `demo-001`
- **Status**: `success`
- **Claims**: 4
- **Sources**: 1

## C1 — In adult mice, drug A increased plasma marker X by 20% relative to vehicle.
- **Triple**: `drug A` — `increases` → `plasma marker X` | polarity=`positive`, modality=`asserted`, confidence=`high`
- **Confidence Basis**: 1/1 evidence quotes verified in source text: src-1 p1 p1.3 L8-8 (exact); evidence_type=direct; QC: 0 error(s), 0 warning(s)
- **Evidence `C1-E1`** [src-1 p1 p1.3 L8-8]: "In adult mice, drug A increased plasma marker X by 20% relative to vehicle."

## C2 — Drug A reduced marker Y.
- **Triple**: `drug A` — `decreases` → `marker Y` | polarity=`positive`, modality=`asserted`, confidence=`high`
- **Confidence Basis**: 1/1 evidence quotes verified in source text: src-1 p1 p1.3 L8-8 (exact); evidence_type=direct; QC: 0 error(s), 0 warning(s)
- **Evidence `C2-E1`** [src-1 p1 p1.3 L8-8]: "Drug A reduced marker Y."

## C3 — The authors suggest that drug A may activate pathway P.
- **Triple**: `drug A` — `activates` → `pathway P` | polarity=`positive`, modality=`suggested`, confidence=`high`
- **Confidence Basis**: 1/1 evidence quotes verified in source text: src-1 p1 p1.3 L9-9 (exact); evidence_type=direct; source modality=suggested; QC: 0 error(s), 0 warning(s)
- **Evidence `C3-E1`** [src-1 p1 p1.3 L9-9]: "These results suggest that A may activate pathway P."

## C4 — No effect of drug A on marker X was observed in juvenile mice.
- **Triple**: `drug A` — `increases` → `marker X` | polarity=`negative`, modality=`asserted`, confidence=`high`
- **Confidence Basis**: 1/1 evidence quotes verified in source text: src-1 p1 p1.3 L9-9 (exact); evidence_type=direct; QC: 0 error(s), 0 warning(s)
- **Evidence `C4-E1`** [src-1 p1 p1.3 L9-9]: "No effect on marker X was observed in juvenile mice."
