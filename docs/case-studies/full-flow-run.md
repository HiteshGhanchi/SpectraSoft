# Full flow run on the board, 25-12-2026

One complete run in `SpectraSoft.exe`, from drift targets to the filed report, on the
ATmega2560 board (COM5). It was done on a copy of the data, with the group `hitesh`.

**The readings are test numbers, not real light.** The board ran a test firmware that
answers `channel x 80 + ATT`. A sample was "put on the stand" by setting the ATT of Si and
Mo in the test copy with a script. So this run proves the app, the board link, the maths and
the saving. It does not prove the chemistry. The other elements had no curve, so their
contents in the result (for example TI 1400) are only intensities.

## Samples

| Sample | Si ATT | Mo ATT | Si % | Mo % |
|---|---|---|---|---|
| HS (high drift) | 45 | 50 | | |
| LS (low drift) | 5 | 10 | | |
| S1 | 5 | 10 | 0.10 | 0.20 |
| S2 | 25 | 30 | 0.50 | 0.60 |
| S3 | 45 | 50 | 0.90 | 1.00 |
| TEST-01, burn 1 | 35 | 20 | expected 0.70 | expected 0.40 |
| TEST-01, burn 2 | 36 | 20 | expected 0.72 | expected 0.40 |

After Job 8, 2 counts were added to every sample (for example HS became 47 / 52) to act as
instrument drift.

## Steps and results (9 burns, about 55 s each)

| Step | Expected | Got | Picture |
|---|---|---|---|
| Job 8, HS | Si 285/1400 x 100 = 20.35714, Mo 1010 | same | [HS](full-flow-run/04_job8_HS.png) |
| Job 8, LS | Si 17.50000, Mo 970 | same | [LS](full-flow-run/05_job8_LS.png) |
| Job 3 | alpha 1, beta Si -0.14286, Mo -2 | 1, -0.14284, -2 | [alpha, beta](full-flow-run/06_job3_alpha_beta.png) |
| Chemical Standards | 3 standards saved | saved | [standards](full-flow-run/07_standards.png) |
| Job 7, S1 to S3 | Mo 970, 990, 1010 with the drift removed | same | [S1](full-flow-run/08_job7_S1.png), [S3](full-flow-run/09_job7_S3.png) |
| Regression | Si = 0.28 I - 4.8, Mo = 0.02 I - 19.2 | same (Si d = -4.800005) | [Si curve](full-flow-run/10_regression_Si.png) |
| Page 5 | 3 new curves active | active | [curves](full-flow-run/11_page5_activated.png) |
| Job X, burn 1 | Si 0.70 marked H (limit 0.60), Mo 0.40 | same | [burn 1](full-flow-run/12_jobx_burn1.png) |
| Job X, burn 2, filed | Si average 0.71 H | same | [filed](full-flow-run/13_jobx_filed.png) |
| Report | TEST-01, STEEL-A, 0.71 H | same | [report](full-flow-run/14_report.png) |
| Burn counters | AN 9, TAN 9 | same | |
| Backup | every table equal to the live data | equal | |
| Restart | filed result still there | there | |

The data of this run is in [full-flow-run.ssdata](full-flow-run/full-flow-run.ssdata). Loading it
in the Backup page replaces the data on that laptop (a safety copy is kept first).

## Found and fixed

- Jobs 7 and 4 kept the last sample's values in the table after choosing another sample or
  pressing Reset. The saved data was right.
- Numbers in Jobs 2, 3, 4, 7 and 8 sat at the top of the row, not in line with the names.
- Page 5 showed the curve error as `1.8923386967622894e-15`. It now shows 5 decimals.
- The job selection page did not list Jobs 4, X and Y as available.

These fixes were made after the run. The tests pass and the rebuilt exe starts, but the 9 burns
were not repeated on it.

## Not covered

Real firmware and real samples, Jobs 2, 4, 5, 6 and Y, matrix correction, printing.
