# Chapter 6 — Working Curves & Matrix Correction (Steps 13–18)

**Manual:** 5.1 steps 13–18 — 7.1 chemical values, 7.2 standard samples,
9.7 INT.2 for working curve (Job 7), 7.3 working-curve coefficients, 5.8
page 5, 7.4–7.6 matrix correction, 5.9 page 6
**Code:** `ui/regression/`, `ui/analysis/analysis_run_job7.py`,
`ui/anainf/page_05_working_curve.py`, `page_06_matrix.py`,
`core/analysis/working_curve_service.py`, `matrix_correction_service.py`,
`core/persistence/working_curve_repository.py`, `matrix_correction_repository.py`
**Depends on:** Chapter 5

## Story
Enter the standards' known chemical values, assign them to the group, burn
each standard in Job 7, calculate a working curve per element, review and
file it to page 5 as a new active version, then calculate and file matrix
correction coefficients to page 6.

## Data saved
| Object | Table | When |
|---|---|---|
| Standards, known values | `working_standards`, `working_standard_values` + revision | Save |
| Job 7 burns | `run_records(kind="JOB7")` + `run_burns` | Each burn |
| Job 7 measurements | `working_curve_measurements`; run outcome | File |
| Curve versions | `working_curves`, `working_curve_coefficients` | File / activate |
| Matrix versions | `matrix_corrections` | File / activate |

## Known issues
- Job 7 filing was not saved (fixed in Chapter 0 — verify here).
- Chemical Standards and Regression Calculation pages have no tests.

## Review checklist
- [ ] Curve formula and coefficients match 7.3.
- [ ] Too few points → clear error, nothing filed.
- [ ] Filing a new version retires the previous active one.
- [ ] Both matrix methods (7.5 two-element, 7.6 multi-element).

## Tests to add
- `test_job7_files_measurements_and_records_run`
- `test_regression_page_files_new_curve_version`
- `test_matrix_page_files_new_version`

## Hardware checks
- [ ] Job 7 on the standards; curve R² acceptable for each element.
