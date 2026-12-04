# Chapter 8 — Daily Analysis (Content Analysis)

**Manual:** Ch 8 — 8.3 job selection, 8.4 operation mode O, 8.5 content
analysis (Job X), 8.6 modify / cancel, 8.7 three-time analysis (Job Y);
9.5 one-point recalibration (Job 2), 9.4 two-point (Job 3)
**Code:** `ui/analysis/analysis_run_job2.py`, `jobx.py`, `joby.py`,
`job_selection.py`, `core/analysis/correction_engine.py`,
`result_evaluation.py`, `core/persistence/result_repository.py`
**Depends on:** Chapter 7

## Story
Routine: recalibrate (Job 2 one-point → k = K_t / (α·I_K + β), or Job 3),
then analyse production samples (Job X): intensity → drift correction →
working curve → matrix correction → result, checked against product limits.
Job Y runs a third analysis when the first two exceed the variance limit and
averages the pair with the least variance. Results can be modified (marked
`*`) and individual burns cancelled.

## Data saved
| Object | Table | When |
|---|---|---|
| Every burn | `run_records(kind="JOB2/JOBX/JOBY")` + `run_burns` | Each burn |
| Job 2 k | `page_04_drift` + revision; run outcome | File |
| Content result | `analysis_results` linked from `run_records.analysis_result_id` | File |
| Modification / cancelled burn | kept alongside the original, never overwriting it | Modify / Cancel |

## Known issues
- Job 2 k was not saved (reproduced; fixed in Chapter 0).
- Jobs X, Y marked "not available" in Job Selection; untested.

## Review checklist
- [ ] Job X full chain hand-checked on one element.
- [ ] Job Y variance rule per 8.7.
- [ ] Modify / cancel per 8.6, originals kept.
- [ ] Operation mode O (8.4): which options apply to this app.

## Tests to add
- `test_job2_files_k_and_records_run`
- `test_jobx_files_result_linked_to_run`
- `test_joby_third_analysis_rule`
- `test_modify_result_keeps_original`

## Hardware checks
- [ ] Morning routine: Job 3 or Job 2 → Job X on a certified sample; result within tolerance.
