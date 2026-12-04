# Chapter 9 — Reports & Run History

**Manual:** Ch 10 — daily reports, long-term repeatability, analytical
frequency, stability, data modification, histogram
**Code:** `ui/report/result_report_page.py`, `core/analysis/report_service.py`,
`core/persistence/result_repository.py`, `run_repository.py`, `config_history.py`
**Depends on:** Chapter 8

## Story
Review filed results in each report mode, and browse the run history: every
run, its burns (including failures) and the exact configuration it used, plus
the revision history of each configuration page.

## Review checklist
- [ ] Each report mode against its manual section and a hand calculation.
- [ ] Run history: filter by group, job, date, status; open a run.
- [ ] Revision history: list per page, compare two revisions.

## Tests to add
- `test_run_history_lists_and_filters_runs`
- `test_run_detail_shows_burns_and_snapshot`
- `test_revision_compare_lists_changes`
