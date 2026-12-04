# Chapter 5 — Drift-Correction Setup (Steps 8–12)

**Manual:** 5.1 steps 8–12 — 9.9 INT.1 raw intensity (Job 5), 5.7 drift
correction samples & targets (page 4), 9.6 INT.2 for target (Job 8),
9.4 two-point recalibration (Job 3), 9.8 INT.2 drift-corrected (Job 6)
**Code:** `ui/analysis/job_selection.py`, `analysis_run_job5.py`, `job8.py`,
`job3.py`, `job6.py`, `ui/anainf/page_04_drift.py`,
`core/analysis/analysis_worker.py`, `correction_engine.py`, `drift_service.py`
**Depends on:** Chapter 4

## Story
1. **Job 5** — burn setting-up samples, read raw intensities.
2. **Page 4** — register the H, L, K recalibration samples.
3. **Job 8** — burn them; their intensities are filed as page 4 targets.
4. **Job 3** — two-point recalibration: α = (H_t − L_t)/(I_H − I_L),
   β = H_t − α·I_H; k = 1.0.
5. **Job 6** — drift-corrected intensity I_DC = k(α·I + β).

Internal-standard rows use `*` for H/L/K, target 0, α 1.0, β 0.0, k 1.0.

## Data saved
| Object | Table | When |
|---|---|---|
| Every burn of Jobs 5, 8, 3, 6 | `run_records` + `run_burns` | Each burn |
| Recalibration samples | `page_04_drift` + revision | Save |
| Job 8 targets | `page_04_drift` + revision; run outcome | File |
| Job 3 α, β | `page_04_drift` + revision; run outcome | File |

## Known issues
- Job 8 and Job 3 filings were not saved (fixed in Chapter 0, Task 2 — verify here).
- No tests reference Job Selection or Jobs 5, 6.

## Review checklist
- [ ] Job 5 intensity = channel ADC / ISE ADC (hand-check one burn); overflow at 0.8.
- [ ] Job 8 skips blank and `*` rows; targets reopen on page 4.
- [ ] Job 3 α, β match the formula above.
- [ ] Job 6 matches I_DC = k(α·I + β).

## Tests to add
- `test_job8_files_targets_and_records_run`
- `test_job3_files_alpha_beta_and_records_run`
- `test_job6_applies_drift_correction_and_records_run`
- `test_job_selection_opens_each_job`

## Hardware checks
- [ ] Job 5 repeat burns on one sample: stable intensities.
- [ ] Job 8 on H and L → Job 3 → Job 6 on H returns ≈ H target.
