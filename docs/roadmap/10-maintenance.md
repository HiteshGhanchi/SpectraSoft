# Chapter 10 — Maintenance & Backup

**Manual:** Ch 11 — 11.1 waste discharge, 11.3 lamp test, 11.4 date/time,
11.5 system backup, 11.6 maintenance information, 11.7 TAN clear,
11.8 temperature / voltage / vacuum (11.2 manual scanning is in Chapter 4)
**Code:** `ui/maintenance/`, `core/maintenance/`,
`core/persistence/backup_service.py`, `portable_package.py`,
`Major_code2/task2_env_read.py` (environment sensors reference)
**Depends on:** Chapter 4

## Story
Record maintenance, back up and restore the whole system, move data with the
portable package, and run the instrument's maintenance operations.

## Known issues
- Waste discharge, lamp test, TAN clear and the environment display are
  journal-only; no hardware commands yet.
- Backups copy every table, so run history and revisions are included.

## Review checklist
- [ ] Backup → restore keeps runs, burns and revisions; an older backup still restores.
- [ ] Which maintenance operations get real hardware commands.

## Tests to add
- `test_backup_restore_keeps_run_history`
- `test_environment_readings_are_recorded` (if 11.8 is wired)

## Hardware checks
- [ ] Each wired maintenance operation on the bench.
