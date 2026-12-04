# Chapter 7 — Completing the Method (Steps 19–25)

**Manual:** 5.1 steps 19–25 — 5.10 master-curve correction (page 7) and Job 4
(8.8), 5.11 display/print order (page 8), 5.12 transmission format, 5.13
purity (page 9), 5.14 standard values / product specs, 5.15 R control,
5.16 special formula, 5.17 copy analytical information, 5.19 histogram control
**Code:** `ui/anainf/page_07_master.py`, `page_08_display.py`,
`page_09_purity.py`, `page_10_result_settings.py`,
`ui/analysis/analysis_run_job4.py`, `ui/anainf/group_panel.py` (copy)
**Depends on:** Chapter 6

## Story
Finish the method: master-curve correction sample and target, then Job 4
(after recalibration) to obtain the master-curve coefficients; the order
results are shown and printed; purity; product limits and R-control widths;
special formulas. Finally the whole method can be copied to another group.

## Data saved
| Object | Table | When |
|---|---|---|
| Pages 7, 8, 9 | `page_07_master`, `page_08_display`, `page_09_purity` + revisions | Save |
| Job 4 burns and coefficients | `run_records(kind="JOB4")`; `page_07_master` + revision | File |
| Product limits, R control, result settings | `product_specifications`, `r_control_settings`, `result_calculation_settings` + revisions | Save |
| Group copy | all page JSON via `copy_group_pages` + revisions | Copy |

## Known issues
- Job 4 marked "not available" in Job Selection; untested.
- Copy group copied nothing (fixed in Chapter 0); per 5.17 it copies the whole method.
- 5.12 transmission, 5.16 special formula, 5.19 histogram control — implemented?

## Review checklist
- [ ] Each page against its manual section.
- [ ] Job 4 runs only after recalibration and files its coefficients.
- [ ] Copy produces an identical method in the destination group.

## Tests to add
- `test_pages_07_to_10_round_trip_and_revision`
- `test_job4_files_master_correction_and_records_run`
- `test_group_copy_copies_whole_method`

## Hardware checks
- [ ] Job 4 on the master sample.
