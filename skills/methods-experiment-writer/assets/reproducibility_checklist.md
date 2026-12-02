# Domain-Adaptive Reproducibility & Validity-Boundary Checklist

Select only the section matching the study type. Do not force ML headings onto wet-lab or clinical studies.

## A. Computational / Machine Learning Studies
- [ ] **Code & entry point:** Repository/commit or script path, exact CLI command, working directory, config selection & CLI override chain resolved (`code_default < static_config < cli_override < runtime_log`).
- [ ] **Environment & hardware:** OS, Python/framework/CUDA versions, GPU/CPU model & count, mixed precision (`fp16`/`bf16`), determinism flags.
- [ ] **Data & splits:** Dataset name, version/accession/date, preprocessing order, split unit (sample vs subject/group), train/val/test counts summing to total, leakage controls.
- [ ] **Stochasticity & baselines:** Random seed(s), number of independent repeats, statistical unit, baseline implementation/version & budget parity (tuning/compute/data).
- [ ] **Concrete validity boundaries:** Which datasets, scales, hardware budgets, or missing overrides limit generality or exact replication.

## B. Wet-Lab / Physical / Materials Studies
- [ ] **Materials & reagents:** Chemical/biological reagent names, vendor, catalog/lot number, purity/grade, concentration (`mg/mL`, `mM`), solvent/buffer & pH.
- [ ] **Biological / physical samples:** Species/strain/cell line/material batch, passage or provenance, sample count (`n`), inclusion/exclusion criteria.
- [ ] **Instruments & calibration:** Instrument model, settings (wavelength, voltage, RPM/×g, temperature, pressure), calibration/blanking procedure.
- [ ] **Executable protocol order:** Step-by-step sequence (`input -> operation -> duration/condition -> output -> stopping/QC criterion`).
- [ ] **Controls & replicates:** Positive/negative/vehicle controls, biological vs technical replicates kept distinct, blinding/randomization.

## C. Clinical / Observational Studies
- [ ] **Cohort & ethics:** Study design, site(s), enrollment window, IRB/ethics approval & consent statement, inclusion/exclusion cascade counts.
- [ ] **Variables & measurement:** Exposure, outcome, covariates, measurement instrument/assay definitions, missing-data imputation/exclusion rules.
- [ ] **Statistical protocol:** Primary/secondary endpoints, statistical unit (patient vs visit/lesion), hypothesis test/model, multiple-testing correction, effect size & uncertainty definition.
- [ ] **Concrete validity boundaries:** Selection bias, unmeasured confounders, follow-up loss, or external cohort scope limits.
