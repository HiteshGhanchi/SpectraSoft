# SpectraSoft Roadmap — The App as a Story

We review, fix and test SpectraSoft in the order an operator meets it, the way
you would build a website: first the house (database, saving, hardware rules),
then the homepage and navbar, then each page in the order a user walks through
them. Each chapter is finished — reviewed, tested, verified on the real
instrument, committed — before the next one starts.

`Manual.md` is the source of truth for what each screen must do. `USER_FLOW.md`
describes how the software interprets it.

## Ground rules (apply to every chapter)

1. **Real hardware only.** No simulation, no CSV-substituted data, no fake
   controller in the app. Fakes exist only inside `tests/`.
2. **Fail loudly.** A hardware step that is not acknowledged stops the run with
   an error naming the step. A partial result is never shown as a success.
3. **Everything is saved.**
   - Every hardware run (every Job, ATT adjustment) is a `RunRecord` with each
     burn's raw ADC, intensities and overflows — including failed burns.
   - Each run stores a snapshot of the configuration it used (pages 1–10,
     active working curves, matrix corrections, instrument settings).
   - Every configuration change is kept as a `ConfigRevision`, so any earlier
     state can be seen.
4. **Every chapter adds tests** for the code it touches; the suite stays green.
5. **Tests never touch the real `data.db`.**
6. **Hardware check before "done":** each chapter that drives the instrument
   ends with a checklist run on the real MCU + spectrometer.

## The story

The order follows the manual's own setup sequence (Manual 5.1, steps 1–26),
then daily use, reports and maintenance.

| # | Chapter | Website analogy | Manual | Plan |
|---|---------|-----------------|--------|------|
| 0 | Foundation: saving, run history, hardware rules | Database, models, error handling | — | [00-foundation.md](00-foundation.md) (detailed task plan) |
| 1 | Startup & app shell | Homepage + navbar | Ch 2, 4 | [01-startup-and-shell.md](01-startup-and-shell.md) |
| 2 | Reference setup | Site settings | 5.18, source codes, emission unit | [02-reference-setup.md](02-reference-setup.md) |
| 3 | Method registration | Sign-up / profile | 5.1 steps 1–5 (5.3–5.6) | [03-method-registration.md](03-method-registration.md) |
| 4 | Manual scanning & ATT adjustment | First API call | Steps 6–7 (11.2, Ch 6) | [04-hardware-and-att.md](04-hardware-and-att.md) |
| 5 | Drift-correction setup: Jobs 5, 8, 3, 6 | Core feature | Steps 8–12 (9.9, 5.7, 9.6, 9.4, 9.8) | [05-drift-correction-setup.md](05-drift-correction-setup.md) |
| 6 | Working curves & matrix: Job 7, regression | Data processing | Steps 13–18 (Ch 7, 9.7, 5.8, 5.9) | [06-working-curves-and-matrix.md](06-working-curves-and-matrix.md) |
| 7 | Completing the method: pages 7–10, Job 4, copy | Remaining settings | Steps 19–25 (5.10–5.17, 8.8) | [07-completing-the-method.md](07-completing-the-method.md) |
| 8 | Daily analysis: Jobs 2, 3, X, Y | Main product flow | Ch 8, 9.4, 9.5 | [08-daily-analysis.md](08-daily-analysis.md) |
| 9 | Reports & run history | Dashboard / history | Ch 10 | [09-reports-and-history.md](09-reports-and-history.md) |
| 10 | Maintenance & backup | Admin panel | Ch 11 | [10-maintenance.md](10-maintenance.md) |

Chapter 0 is written as a step-by-step task plan. Chapters 1–10 are *charters*:
story, data saved, known issues, review checklist, tests to add, hardware
checks. When we reach a chapter, we review it together and expand it into a
task plan in the same file.

## How a chapter is worked

1. Read the manual section(s) together.
2. Walk the screen in the running app (on hardware where relevant).
3. Fill in the chapter's **Review notes**: what works, what is wrong, what is
   missing.
4. Expand into tasks → test first → fix → full suite green.
5. Hardware checklist on the real instrument.
6. Commit on a branch, push, merge.

## Status

| Chapter | Status |
|---------|--------|
| 0 | Planned |
| 1–10 | Charter written |

## Findings so far (2026-12-04)

Confirmed by running code:

- **Group-page JSON edited in place is never saved.** Jobs 2, 3, 7 and 8 load
  `group.page_0X_...`, edit it, assign the same object back and commit;
  SQLAlchemy sees no change. Reproduced: a K coefficient written by the Job 2
  code path reads back as `''`. → Chapter 0, Task 2.
- **The 5 failing tests use the real project `data.db`.** → Chapter 0, Task 1.

Found by reading code:

- Hardware failures are silent: `AttenuatorProgrammer.program_all` only counts
  failures, `SequenceEngine` returns partial results on a failed step, and a
  channel with no ADC reply is skipped. The worker still reports "Done!".
  → Chapter 0, Task 4.
- Only Job X and Job Y save a result row. Jobs 2–8 and ATT adjustment keep no
  history of their burns. → Chapter 0, Tasks 5–6, then each chapter.
- "Copy group" (`ui/anainf/group_panel.py:329`) copies `page_07_working_curve`,
  which is not a column. It reports success and copies nothing. → Chapter 0,
  Task 2 and Chapter 7.
- Job Selection says only Jobs 2, 3, 5, 6, 7, 8 are available; Jobs 4, X, Y
  may be unfinished. → Chapters 7, 8.
- No tests reference Job Selection, Jobs 4–7, X, Y, the Chemical Standards
  and Regression Calculation pages, the group panel, or the Source Codes page.
- Maintenance hardware operations (waste discharge, manual scanning, lamp test,
  TAN clear, temperature/voltage/vacuum) are journal-only, not wired to
  hardware. → Chapter 10.
- Firmware: the committed `atmega2560pro_virtual_ports.ino` (Port B pins
  32–38, not inverted) must be confirmed as what is flashed. → Chapter 4.
- Manual items with no screen yet: -HV on/off and manual scanning (Ch 6,
  11.2). → Chapter 4.
