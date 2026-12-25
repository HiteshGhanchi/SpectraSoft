# SpectraSoft Plan

This is the single plan file for SpectraSoft. It holds the whole roadmap:
Chapter 0 as a detailed task plan, Chapters 1–10 as charters to expand when
reached. Update the **Status** table and tick checkboxes as work is done.

## Resuming in a new session (read first)

- **Repo:** `/home/ghanchi/durve/SpectraSoft`, remote `origin` =
  `git@github.com:HiteshGhanchi/SpectraSoft.git`. Work on `main`; commit and
  push directly to `main` (owner's instruction).
- **Reference material:** `docs/instrument-manual/QC-E1-instruction-manual.md` (instrument manual — source of truth),
  `docs/user-flow/user-flow.md`, `README.md`, `docs/hardware/reference/` (env-read script from the old standalone test app,
  not yet in the app), `atmega2560pro_virtual_ports.ino` (current firmware).
- **Python environment:** a venv exists at `/home/ghanchi/durve/.venv`
  (Python 3.13, made with `uv`). To recreate:
  ```bash
  cd /home/ghanchi/durve
  uv venv .venv
  grep -viE "pywin32|pefile|pyinstaller|altgraph" SpectraSoft/requirements.txt > /tmp/req.txt
  VIRTUAL_ENV=.venv uv pip install -r /tmp/req.txt pytest
  ```
- **Run tests** (from the repo root):
  `QT_QPA_PLATFORM=offscreen ../.venv/bin/python -m pytest -q`
- **Baseline at 2026-12-04 (commit `a75a993`):** 154 passed, 5 failed. The 5
  failures are main-window tests that open the real database with no tables
  (`no such table: analytical_groups`) — fixed by Chapter 0, Task 1.
- **The app's real database is `core/data.db`** (`get_db_path()` puts it one
  folder above `core/persistence/`). It is git-ignored.
- **Owner preferences:** real hardware only (no simulation); every run and
  configuration state saved; add tests for untested code; skip nitpicks such
  as field length limits.
- **Next step:** walk the app one page at a time with the owner (understand
  the page, answer questions, then work on it) before Chapter 0, Task 1.
  Check each page against "Operating modes requested by sir" below.

We review, fix and test SpectraSoft in the order an operator meets it, the way
you would build a website: first the house (database, saving, hardware rules),
then the homepage and navbar, then each page in the order a user walks through
them. Each chapter is finished — reviewed, tested, verified on the real
instrument, committed — before the next one starts.

`docs/instrument-manual/QC-E1-instruction-manual.md` is the source of truth for what each screen must do. `docs/user-flow/user-flow.md`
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
5. **Tests never touch the real database (`core/data.db`).**
6. **Hardware check before "done":** each chapter that drives the instrument
   ends with a checklist run on the real MCU + spectrometer.

## The story

The order follows the manual's own setup sequence (Manual 5.1, steps 1–26),
then daily use, reports and maintenance.

| # | Chapter | Website analogy | Manual | Plan |
|---|---------|-----------------|--------|------|
| 0 | Foundation: saving, run history, hardware rules | Database, models, error handling | — | Chapter 0 below (detailed task plan) |
| 1 | Startup & app shell | Homepage + navbar | Ch 2, 4 | Chapter 1 below |
| 2 | Reference setup | Site settings | 5.18, source codes | Chapter 2 below |
| 3 | Method registration | Sign-up / profile | 5.1 steps 1–5 (5.3–5.6) | Chapter 3 below |
| 4 | Manual scanning & ATT adjustment | First API call | Steps 6–7 (11.2, Ch 6) | Chapter 4 below |
| 5 | Drift-correction setup: Jobs 5, 8, 3, 6 | Core feature | Steps 8–12 (9.9, 5.7, 9.6, 9.4, 9.8) | Chapter 5 below |
| 6 | Working curves & matrix: Job 7, regression | Data processing | Steps 13–18 (Ch 7, 9.7, 5.8, 5.9) | Chapter 6 below |
| 7 | Completing the method: pages 7–10, Job 4, copy | Remaining settings | Steps 19–25 (5.10–5.17, 8.8) | Chapter 7 below |
| 8 | Daily analysis: Jobs 2, 3, X, Y | Main product flow | Ch 8, 9.4, 9.5 | Chapter 8 below |
| 9 | Reports & run history | Dashboard / history | Ch 10 | Chapter 9 below |
| 10 | Maintenance & backup | Admin panel | Ch 11 | Chapter 10 below |

Chapter 0 is written as a step-by-step task plan. Chapters 1–10 are *charters*:
story, data saved, known issues, review checklist, tests to add, hardware
checks. When we reach a chapter, we review it together and expand it into a
task plan in place, in this file.

## How a chapter is worked

1. Read the manual section(s) together.
2. Walk the screen in the running app (on hardware where relevant).
3. Fill in the chapter's **Review notes**: what works, what is wrong, what is
   missing.
4. Expand into tasks → test first → fix → full suite green.
5. Hardware checklist on the real instrument.
6. Commit and push directly to `main`; mark the chapter done in **Status**.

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
- **The 5 failing tests use the real database (`core/data.db`).** → Chapter 0, Task 1.

Found by reading code:

- Hardware failures are silent: `AttenuatorProgrammer.program_all` only counts
  failures, `SequenceEngine` returns partial results on a failed step, and a
  channel with no ADC reply is skipped. The worker still reports "Done!".
  → Chapter 0, Task 4.
- Only Job X and Job Y save a result row. Jobs 2–8 and ATT adjustment keep no
  history of their burns. → Chapter 0, Tasks 5–6, then each chapter.
- "Copy group" copied `page_07_working_curve`, which is not a column, so it
  reported success and copied nothing. The button was removed (2026-12-05) until
  sir says what 5.17 should copy (manual lines 1158 and 1261 disagree). → Chapter 7.
- Job Selection says only Jobs 2, 3, 5, 6, 7, 8 are available; Jobs 4, X, Y
  may be unfinished. → Chapters 7, 8.
- No tests reference Job Selection, Jobs 4–7, X, Y, the Chemical Standards
  and Regression Calculation pages, the group panel, or the Source Codes page.
- Maintenance hardware operations (waste discharge, manual scanning, lamp test,
  TAN clear, temperature/voltage/vacuum) are journal-only, not wired to
  hardware. → Chapter 10.
- AN and TAN on the job pages are not real counters (per page, not saved).
  → Chapter 10.
- Firmware: the committed `atmega2560pro_virtual_ports.ino` (Port B pins
  32–38, not inverted) must be confirmed as what is flashed. → Chapter 4.
- Manual items with no screen yet: -HV on/off and manual scanning (Ch 6,
  11.2). → Chapter 4.

## Operating modes requested by sir (2026-12-05)

Sir describes the software as eight operating modes. This is the target
structure; each chapter checks its screens against the matching mode. Notes
were handwritten; words marked **(?)** are our reading and must be confirmed
with sir.

| Mode | What sir wants | What exists today | Gap | Chapter |
|---|---|---|---|---|
| 1 Analysis (as per defined method) | ① Initialise ports ✓ ② Select and load method ③ After loading: -HV ON / OFF ④ Set sensitivity from the method's attenuator page ⑤ Load sequence type and times, run analysis. INT 1 internal-standard check confirms source sequence status **(?)** | Jobs X / Y; method = analytical group; ATT and sequence are sent on every burn | No -HV control; no internal-standard check (manual 8.4 note 2: AR-1 ≤ 0.02 → "Measurement Error"); ports open only on Start | 8 (HV: 4) |
| 2 Recalibration | ① Select and load method ② Set attenuators ③ Load job no., run | Jobs 2 and 3 | Matches; check flow against 9.4 / 9.5 | 5, 8 |
| 3 INT for target (day zero) | Initial target intensities for the H, L, K samples | Job 8 + Page 4 | Matches; filing not saved (Ch 0, Task 2) | 5 |
| 4 INT 2 for working curve = multi-variable regression | ① Add standard samples and enter chemical values **first** ② Measure each standard; store intensity counts **with the ATT values used** ③ Regression. Sample IDs must come from the standard list | Chemical Standards → Job 7 → Regression | Job 7 does not store ATT values; it does not force sample IDs from the standard list **(check)**; sir's note says INT 1 for the measurement while the mode is "INT 2" — Job 7 stores drift-corrected (INT 2) **(ask which)** | 6 |
| 5 Lamp test | Lamp test program (manual 11.3: checks photomultiplier, -HV, ITG) | Journal entry only | No hardware program | 10 |
| 6 Manual scanning | Continuous reading of one channel's signal at a selected ATT value (manual 11.2: set scanning dial to the spectral peak) | Nothing | New screen; needs a firmware/protocol command for repeated single-channel reads | 4 |
| 7 Attenuator setting | ① Load method from list ② Run like manual scanning, plus the ability to change the ATT value | ATT Adjustment, but it fires a full burn sequence per reading | Rework onto the manual-scanning loop | 4 |
| 8 Maintenance | ① Instrument status: read signals 46 / 47 / 48 every 2 s; show each as a bar 0–100 % (0–10 V) plus the digital value ② Vacuum: 0.2–0.5 V maximum **(?)** ③ Temperature ④ Mains voltage: 2 V = 230 V. Also -HV ON / OFF | Journal only. `docs/hardware/reference/task2_env_read.py` reads ITG 46 (vacuum), 47 (temperature), 48 (mains) | New live status screen using the env-read sequence; scaling and alarm limits to confirm | 10 |

Open questions for sir:
1. Mode 1: what exactly is the "INT 1 internal check for source sequence
   operation status"? Is it the manual's AR-1 ≤ 0.02 check?
2. Mode 1 ③: which hardware line switches -HV, and is "1 = ON, 2 = OFF" a key
   assignment or something else?
3. Mode 4: should standards be measured as INT 1 (raw) or INT 2
   (drift-corrected)? Why store ATT values with the counts — to reject points
   taken at a different ATT, or to rescale them?
4. Mode 6: which command reads one channel continuously, and how fast?
5. Mode 8: the vacuum limit (0.2–0.5 V), temperature scaling, and what the app
   should do when a value is out of range.
6. Should the menu be reorganised into these eight modes (Chapter 1)?

---

## Chapter 0 — Foundation: Saving, Run History, Hardware Rules — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make every hardware run and every configuration change durable and
traceable, make hardware failures stop runs loudly, and make the test suite
safe — before any screen is reviewed.

**Architecture:** Two new append-only histories in the existing SQLite
database: `config_revisions` (each saved state of a configuration) and
`run_records` + `run_burns` (each hardware run and its burns, with a snapshot
of the configuration used). All group-page JSON writes go through one helper
that copies, flags the change and records a revision. Hardware steps raise
`HardwareStepError` instead of returning partial data, and the sequence leaves
the instrument in a safe state on failure.

**Tech Stack:** Python 3.13+, PyQt6, SQLAlchemy 2.0 (SQLite), pyserial, pytest.

**Spec:** the Ground rules section at the top of this file

### Global Constraints

- Real hardware only: no simulation path, no fake controller outside `tests/`.
- New tables only; no `ALTER TABLE` on existing tables (`init_db` uses
  `Base.metadata.create_all`, which does not add columns).
- Timestamps are `DateTime(timezone=True)` with `server_default=func.now()`,
  matching `core/persistence/models.py`.
- Run commands from the repo root with the project venv:
  `QT_QPA_PLATFORM=offscreen ../.venv/bin/python -m pytest -q`.
- Branch: `feature/foundation-run-history`. One commit per task.

### Review Focus

1. **The app crashes or is closed mid-run** → the run must not stay "open"
   forever; on next start it is marked `abandoned` with its burns kept.
   (Task 5: `test_abandon_open_runs_marks_open_runs_abandoned`)
2. **A hardware step fails after the spark sequence started** → STOP is set on
   and shutdown is sent before the error reaches the UI.
   (Task 4: `test_full_sequence_raises_and_safes_hardware_when_a_step_fails`)
3. **The operator saves a page without changing anything** → no duplicate
   revision. (Task 3: `test_record_revision_skips_unchanged_data`)
4. **A page is edited in place and saved** (the Job 2 bug) → the change is in
   the database. (Task 2: `test_in_place_edit_through_store_group_page_is_persisted`)
5. **A new direct `group.page_xx = ...` write is added later** → caught by a
   guard test. (Task 2: `test_no_direct_group_page_assignments`)

---

#### Task 1: Tests never touch the real database

**Files:**
- Modify: `core/persistence/database.py` (`get_db_path`)
- Create: `tests/conftest.py`
- Test: `tests/test_database_path.py`

**Interfaces:**
- Produces: env var `SPECTRASOFT_DB_PATH` — when set, `get_db_path()` returns
  it unchanged. Every later task's tests rely on the session-wide temp DB.

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_database_path.py
import os
from pathlib import Path

PROJECT_DB = Path(__file__).resolve().parents[1] / "core" / "data.db"  # where get_db_path() puts the real DB

def test_db_path_honours_environment_override(monkeypatch, tmp_path):
    target = tmp_path / "custom.db"
    monkeypatch.setenv("SPECTRASOFT_DB_PATH", str(target))
    from core.persistence.database import get_db_path
    assert get_db_path() == str(target)

def test_test_suite_never_uses_project_database():
    from core.persistence import database
    assert Path(database.DB_PATH).resolve() != PROJECT_DB
```

- [ ] **Step 2: Run to verify they fail**

Run: `QT_QPA_PLATFORM=offscreen ../.venv/bin/python -m pytest tests/test_database_path.py -v`
Expected: both FAIL.

- [ ] **Step 3: Implement**
  - `get_db_path()`: if `os.environ.get("SPECTRASOFT_DB_PATH")` is set, return it;
    otherwise existing behaviour.
  - `tests/conftest.py`, at module top **before any project import**: set
    `QT_QPA_PLATFORM=offscreen` (setdefault) and `SPECTRASOFT_DB_PATH` to
    `<tempfile.mkdtemp(prefix="spectrasoft-tests-")>/data.db`. Add a
    `scope="session", autouse=True` fixture that calls
    `core.persistence.database.init_db()`.

- [ ] **Step 4: Run the full suite**

Run: `QT_QPA_PLATFORM=offscreen ../.venv/bin/python -m pytest -q`
Expected: all pass, including the 5 previously failing main-window tests.
Confirm the real database was not touched: `core/data.db` (if it exists) has the same modification time as before the run.

- [ ] **Step 5: Commit** — `test: isolate test suite from the project database`

---

#### Task 2: All group-page writes are saved (fixes Jobs 2/3/7/8 and group copy)

**Files:**
- Create: `core/persistence/group_pages.py`
- Modify (replace every direct write; list from
  `grep -rn "\.page_[0-9][0-9]_[a-z_]* *=" ui core`):
  `ui/anainf/page_01_source.py:447`, `page_02_attenuator.py:423`,
  `page_03_channel.py:658`, `page_04_drift.py:559`,
  `page_05_working_curve.py:773`, `page_06_matrix.py:674,798`,
  `page_07_master.py:552`, `page_08_display.py:539`, `page_09_purity.py:547`,
  `ui/regression/chemical_standards_page.py:521`,
  `ui/analysis/analysis_run_job2.py:711,769`, `job3.py:827,898`,
  `job4.py:772,839`, `job7.py:675,727`, `job8.py:696,710` (read line, write line),
  `core/adjustment/service.py:147`
- Test: `tests/test_group_pages.py`

**Interfaces:**
- Produces (in `core/persistence/group_pages.py`):
  - `PAGE_FIELDS: tuple[str, ...]` — the 11 `page_*` JSON columns of `AnalyticalGroup`:
    `page_01_source, page_02_attenuator, page_03_channel, page_04_drift,
    page_05_wc, page_05_wc_measurements, page_05_chemical_standards,
    page_06_matrix, page_07_master, page_08_display, page_09_purity` plus any
    other `page_*` JSON column present on the model (derive from the model,
    not by hand).
  - `load_group_page(group: AnalyticalGroup, field: str) -> dict | list` —
    returns a `copy.deepcopy` (empty `{}` if `None`).
  - `store_group_page(session, group: AnalyticalGroup, field: str, data) -> None`
    — `ValueError` if `field not in PAGE_FIELDS`; assigns a deepcopy, calls
    `sqlalchemy.orm.attributes.flag_modified`, and (from Task 3) records a
    revision. Does **not** commit; callers keep their own `session.commit()`.
  - `copy_group_pages(session, source_id: int, target_id: int, fields: tuple[str, ...] = PAGE_FIELDS) -> None`

- [ ] **Step 1: Write the failing tests**

```python
def test_in_place_edit_through_store_group_page_is_persisted(session_factory):
    # seed group with page_04_drift={"rows":[{"name":"FE","k_coeff":""}]}
    # new session: page = load_group_page(g, "page_04_drift"); edit rows[0]["k_coeff"]="1.2345"
    # store_group_page(s, g, "page_04_drift", page); s.commit()
    # new session: assert rows[0]["k_coeff"] == "1.2345"

def test_load_group_page_returns_independent_copy(session_factory): ...
    # mutate the returned dict; group's attribute is unchanged

def test_store_group_page_rejects_unknown_field(session_factory):
    # store_group_page(..., "page_07_working_curve", {}) raises ValueError

def test_copy_group_pages_copies_every_page(session_factory):
    # src has distinct data in every PAGE_FIELDS column; after copy, dst equals src for each

def test_no_direct_group_page_assignments():
    # scan ui/**/*.py and core/**/*.py (except core/persistence/group_pages.py
    # and core/persistence/models.py) for regex r"\.page_\d\d_\w+\s*=(?!=)"
    # assert the list of offending "file:line" strings == []
```

`session_factory`: a fixture in this test file using
`create_engine("sqlite:///:memory:")` + `Base.metadata.create_all`, as the
existing repository tests do.

- [ ] **Step 2: Run to verify they fail** — `pytest tests/test_group_pages.py -v` → FAIL (module missing).

- [ ] **Step 3: Implement `group_pages.py`**, then replace every write site
  listed above. In Jobs 2/3/4/7/8 read with `load_group_page` and write with
  `store_group_page`. (The group-panel Copy button is removed for now; when sir
  confirms what 5.17 copies, add `copy_group_pages` and bring the button back
  with an overwrite confirmation.)

- [ ] **Step 4: Run** `pytest -q` → all pass; guard test reports no offenders.

- [ ] **Step 5: Commit** — `fix: persist group page edits made in place (Jobs 2/3/7/8, group copy)`

---

#### Task 3: Configuration revision history

**Files:**
- Modify: `core/persistence/models.py` (add `ConfigRevision`)
- Create: `core/persistence/config_history.py`
- Modify: `core/persistence/group_pages.py` (`store_group_page` records a revision)
- Test: `tests/test_config_history.py`

**Interfaces:**
- Produces:
  - Model `ConfigRevision`, table `config_revisions`: `id` PK, `scope`
    String(30) not null (`"group_page"`, `"instrument"`, `"source_codes"`,
    `"master_elements"`, `"result_settings"`), `analytical_group_id` FK
    nullable indexed, `key` String(60) not null, `data` JSON not null,
    `content_hash` String(64) not null, `created_at`.
  - `canonical_hash(data) -> str` — sha256 hex of
    `json.dumps(data, sort_keys=True, separators=(",", ":"), default=str)`.
  - `record_revision(session, scope: str, key: str, data, group_id: int | None = None) -> ConfigRevision | None`
    — returns `None` (adds nothing) when the hash equals the latest revision
    for the same `(scope, key, group_id)`. Does not commit.
  - `list_revisions(session, scope: str | None = None, key: str | None = None, group_id: int | None = None) -> list[ConfigRevision]` — newest first.
  - `build_config_snapshot(session, group_id: int) -> dict` with keys
    `group` (`id`, `name`, `pages`: `{field: data}` for `PAGE_FIELDS`),
    `working_curves` (active curves:
    `id`, `element_key`, `name`, `curve_type`, `a`, `b`, `c`, `d`),
    `matrix_corrections` (active rows: `id`, `target_element_key`,
    `interfering_element_key`, `correction_type`, `coefficient`,
    `version_name`), `result_settings` (dict or `{}`), `source_codes`
    (`{entry_no: name}`).

- [ ] **Step 1: Write the failing tests**
  - `test_record_revision_skips_unchanged_data` — two identical calls → 1 row.
  - `test_record_revision_adds_row_when_data_changes` — 2 rows, newest first.
  - `test_canonical_hash_ignores_key_order` — `{"a":1,"b":2}` vs `{"b":2,"a":1}` equal.
  - `test_store_group_page_records_group_page_revision` — after store+commit,
    `list_revisions(scope="group_page", key="page_01_source", group_id=g.id)` has 1 row with the data.
  - `test_build_config_snapshot_contains_pages_and_active_curves` — seed group,
    one active and one inactive working curve; snapshot lists only the active one and includes page data.

- [ ] **Step 2: Run** → FAIL.
- [ ] **Step 3: Implement.** Wiring of non-group scopes (instrument, source
  codes, master elements, result settings) happens in Chapters 2 and 7.
- [ ] **Step 4: Run** `pytest -q` → all pass.
- [ ] **Step 5: Commit** — `feat: keep a revision history of configuration changes`

---

#### Task 4: Hardware failures stop the run and leave the instrument safe

**Files:**
- Create: `core/hardware/errors.py`
- Modify: `core/hardware/attenuator_programmer.py`,
  `core/hardware/protocols/uart_protocol.py` (`integrate`),
  `core/hardware/sequence_engine.py` (`execute_full_sequence`),
  `core/analysis/analysis_worker.py` (drop the `print` of the count)
- Test: `tests/test_hardware_abstraction.py` (extend existing fakes)

**Interfaces:**
- Produces: `class HardwareStepError(RuntimeError)` with
  `__init__(self, step: str, detail: str)`, attributes `step`, `detail`,
  `str(err) == f"{step}: {detail}"`.
- Behaviour:
  - `AttenuatorProgrammer.program_all(rows) -> int` raises
    `HardwareStepError("program_attenuators", "ITG 3, 17 not acknowledged")`
    (comma-separated failed ITGs) if any channel fails.
  - `UARTSpectrometerController.integrate` raises
    `HardwareStepError("integrate", f"AR {ar} ITG {itg}: no ADC reply")` (or the
    command that was not acknowledged) instead of skipping the channel.
  - `SequenceEngine.execute_full_sequence` raises `HardwareStepError` naming
    the failed step (`"stop_pulse"`, `"reset"`, `"argon_purge"`, `"prespark"`,
    `"integrate"`, `"clean"`, `"stop_on"`) instead of returning partial
    results. On any exception it calls `controller.set_stop_bit_on()` then
    `controller.shutdown()` (each in its own try/except so one failure does not
    hide the other) and re-raises the original error.
  - The worker's existing `except Exception → error.emit(str(e))` reports it.

- [ ] **Step 1: Write the failing tests**
  - `test_program_all_raises_when_any_attenuator_is_not_acknowledged` — fake
    controller rejects ITG 3 and 17 → `HardwareStepError`, `step == "program_attenuators"`, `"3" in detail and "17" in detail`.
  - `test_integrate_raises_when_adc_reply_missing` — `ADCTransport` returns no
    `D,` line for the 2nd element → `HardwareStepError`, `step == "integrate"`.
  - `test_full_sequence_raises_and_safes_hardware_when_a_step_fails` — fake
    controller whose `argon_purge` returns False → raises with
    `step == "argon_purge"`; `calls` ends with `("set_stop_bit_on",)`, `("shutdown",)`.
  - Update existing tests that expected partial dicts.
- [ ] **Step 2: Run** → FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `pytest -q` → all pass.
- [ ] **Step 5: Commit** — `fix: stop runs on unacknowledged hardware steps and leave instrument safe`

---

#### Task 5: Run history storage

**Files:**
- Modify: `core/persistence/models.py` (add `RunRecord`, `RunBurn`)
- Create: `core/persistence/run_repository.py`
- Modify: `core/persistence/database.py` (`init_db` calls `abandon_open_runs`)
- Modify: `core/hardware/interfaces/spectrometer.py`, `uart_protocol.py`,
  `core/hardware/transports/uart_transport.py` (add `describe`, `port_name`)
- Test: `tests/test_run_repository.py`

**Interfaces:**
- Consumes: `build_config_snapshot`, `canonical_hash` (Task 3).
- Produces:
  - `RunRecord` (`run_records`): `id` PK, `run_uid` String(36) unique
    (`uuid4`), `kind` String(20) not null (`"JOB2"…"JOB8"`, `"JOBX"`,
    `"JOBY"`, `"ATT_ADJUST"`), `analytical_group_id` FK nullable indexed,
    `group_name` String(120), `sample_name` String(120) nullable, `status`
    String(20) not null default `"open"` (`open`, `completed`, `discarded`,
    `abandoned`), `started_at`, `finished_at` nullable, `config_snapshot`
    JSON, `config_hash` String(64), `hardware_info` JSON, `outcome` JSON,
    `analysis_result_id` FK→`analysis_results.id` nullable.
  - `RunBurn` (`run_burns`): `id` PK, `run_id` FK indexed, `burn_no` int,
    `status` String(10) (`ok`, `failed`), `occurred_at`, `raw_adc` JSON,
    `intensities` JSON, `overflows` JSON, `error_message` Text nullable.
  - `start_run(session, kind: str, group_id: int | None, sample_name: str | None = None, hardware_info: dict | None = None) -> RunRecord`
  - `record_burn(session, run_id: int, result: dict) -> RunBurn` — reads
    `result["channel_raw_adc"]`, `result["channel_intensities"]`,
    `result["overflows"]`; `burn_no` = existing burn count + 1; also stores
    `result.get("hardware_info")` on the run if the run has none.
  - `record_failed_burn(session, run_id: int, message: str) -> RunBurn`
  - `finish_run(session, run_id: int, status: str, outcome: dict | None = None, analysis_result_id: int | None = None) -> RunRecord`
    — `status` must be `completed` or `discarded` (`ValueError` otherwise);
    `ValueError` if the run is not `open`.
  - `abandon_open_runs(session) -> int`
  - `list_runs(session, group_id: int | None = None, kind: str | None = None, status: str | None = None, limit: int = 200) -> list[RunRecord]` — newest first.
  - All functions commit.
  - `SpectrometerController.describe() -> dict`; UART returns
    `{"protocol": "uart", "port": transport.port_name, "baud": transport.baud_rate}`.
    `UARTTransport.port_name` property returns `_port_name`.

- [ ] **Step 1: Write the failing tests**
  - `test_run_lifecycle_records_burns_and_snapshot` — start (group with page
    data) → 2× `record_burn` → `finish_run("completed", outcome={"filed": 3})`;
    assert `burn_no` 1 and 2, raw ADC stored, `config_snapshot["group"]["pages"]` matches, `config_hash` == `canonical_hash(config_snapshot)`.
  - `test_failed_burn_is_kept_with_message`.
  - `test_finish_run_twice_raises`.
  - `test_finish_run_rejects_unknown_status`.
  - `test_abandon_open_runs_marks_open_runs_abandoned` — completed run untouched.
  - `test_config_hash_changes_when_page_changes`.
  - `test_uart_controller_describe_reports_port_and_baud`.
- [ ] **Step 2: Run** → FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `pytest -q` → all pass.
- [ ] **Step 5: Commit** — `feat: store every hardware run, its burns and the configuration used`

---

#### Task 6: `RunSession` helper and Job 5 as the reference integration

**Files:**
- Create: `core/analysis/run_session.py`
- Modify: `core/analysis/analysis_worker.py` (result dict gains
  `"hardware_info": controller.describe()`)
- Modify: `ui/analysis/analysis_run_job5.py` (`_on_start`, `_on_result`,
  `_on_error`, `_on_reset`, `_on_cancel`, `_go_back`)
- Test: `tests/test_run_session.py`, `tests/test_job5_run_history.py`

**Interfaces:**
- Consumes: Task 5 repository functions.
- Produces: `class RunSession` — every method opens and closes its own session
  via `session_factory`:
  - `__init__(self, kind: str, group_id: int, session_factory=get_session)`
  - `run_id -> int | None` (property; `None` until the first burn)
  - `record_burn(self, sample_name: str, result: dict) -> None` — starts the
    run on first call.
  - `record_failure(self, sample_name: str, message: str) -> None` — starts the
    run on first call.
  - `complete(self, outcome: dict | None = None, analysis_result_id: int | None = None) -> None` — no-op if never started.
  - `discard(self) -> None` — no-op if never started.
- Job 5 wiring: a `RunSession("JOB5", group_id)` is created on the first
  Start; `_on_result` → `record_burn`; `_on_error` → `record_failure`;
  The sample name comes from `self.sample_name.text().strip()`.
  Reset (clearing burns) → `discard()` and a new session next Start; leaving
  the page (`_on_cancel` / `_go_back`) → `complete()`. Chapters 4–8 wire ATT
  adjustment and the other jobs the same way.

- [ ] **Step 1: Write the failing tests**
  - `test_run_session_is_lazy_until_first_burn` — no rows before; after one burn, 1 open run.
  - `test_run_session_complete_and_discard`.
  - `test_job5_page_saves_each_burn_and_completes_on_leave` — create a group in
    the test DB, build `Job5RunPage(MagicMock(), gid, name, "INT.1")`, call
    `_on_result` twice with a worker-shaped dict (`{"channel_raw_adc": {"AR:1": 100}, "channel_intensities": {"AR:1": 0.5}, "overflows": []}`),
    then `_go_back()`; assert one `completed` `JOB5` run with 2 burns.
    (Verified 2026-12-04: the page builds with a `MagicMock` main window once
    the DB exists; `_go_back` works with the mock.)
  - `test_job5_page_records_failed_burn` — with `patch("ui.analysis.analysis_run_job5.QMessageBox")` (`_on_error` opens a modal dialog),
    `_on_error("integrate: AR 2 ITG 5: no ADC reply")` → burn `status == "failed"` with that message.
- [ ] **Step 2: Run** → FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `pytest -q` → all pass.
- [ ] **Step 5: Commit** — `feat: record Job 5 runs through RunSession`

---

#### Task 7: Hardware verification (on the real instrument)

No code. Run on the bench with the committed firmware flashed.

- [ ] Move any existing `core/data.db` aside, start the app (`python main.py`); it opens without errors.
- [ ] Open Job 5 on a configured group, burn twice. Inspect
  `run_records` / `run_burns` (`sqlite3 core/data.db "select id,kind,status from run_records; select run_id,burn_no,status from run_burns;"`): 1 open run, 2 `ok` burns.
- [ ] Leave the page → run is `completed`.
- [ ] Unplug USB mid-burn → error shown naming the step; a `failed` burn is
  saved; spark stand is left with STOP on.
- [ ] Kill the app mid-run, restart → that run is `abandoned`.
- [ ] Merge `feature/foundation-run-history` into `main`.

---

## Chapter 1 — Startup & App Shell (Homepage + Navbar)

**Manual:** Ch 2 (system start/stop), Ch 4 (master menu)
**Code:** `main.py`, `core/persistence/database.py`, `ui/main_window.py`,
`ui/anainf/group_panel.py`, `ui/theme.py`, `ui/help/workflow_guide_page.py`,
`tools/check_hardware_connection.py`
**Depends on:** Chapter 0

### Story
The operator starts the app: the database opens (or is created and seeded),
runs left open by a crash are marked abandoned, and the main window shows the
menu, the analytical-group list and the work area. The manual's master menu
has six entries — Analytical information, Attenuator adjustment, Regression
calculation, Analysis, Report, Maintenance; the app spreads these over more
top-level menus.

### Data saved
| Object | Table | When |
|---|---|---|
| Analytical group | `analytical_groups` | New / Delete |
| Abandoned runs | `run_records.status` | Every start |

### Review checklist
- [ ] Start on an empty DB, an existing DB, and a restored backup.
- [ ] Menu: does it follow the manual's six-entry master menu, and where do
      Master Elements, Source Codes, Settings, Result Settings fit?
- [ ] Every menu item opens the right page; group-dependent pages warn when none is selected.
- [ ] Deleting a group that has runs and results — decide the rule.
- [ ] Leaving a page while a burn is running.

### Tests to add
- `test_main_window_opens_on_fresh_database`
- `test_menu_actions_open_expected_pages`
- `test_group_panel_create_and_delete`

### Hardware checks
- [ ] `python tools/check_hardware_connection.py` finds the MCU and reads `# Spectroscopy Controller Ready.`

---

## Chapter 2 — Reference Setup

**Manual:** 5.1 preface and 5.18 (element name & wavelength table, set by the
manufacturer), source codes used by 5.4 and 11.6
**Code:** `ui/settings/master_elements_page.py`, `ui/settings/source_codes_page.py`,
`core/persistence/reference_data.py`,
`import_data/`
**Depends on:** Chapter 1

### Story
The instrument's fixed facts: the 45 element channels (ITG → element,
wavelength), the 16 source codes (now sent on Port B bits 0–3; Normal Spark =
9). The manual says the element table is not
changed without the manufacturer's direction — set once, then protected.
There is no emission-unit (HPSG-300 / HVS) setting: the manual has none.
ATT Adjustment uses each group's Page 1 integration time and shows the
manual's HPSG/HVS table as reference only (removed 2026-12-05).

### Data saved
| Object | Table | When |
|---|---|---|
| Element channels | `master_elements` + `config_revisions` | Save |
| Source codes | `source_codes` + `config_revisions` | Save |

### Review checklist
- [ ] Element table matches the physical instrument.
- [ ] Source-code table matches the source unit wiring.
- [ ] Should editing the element table be locked or confirmed?

### Tests to add
- `test_master_elements_save_records_revision`
- `test_source_codes_save_records_revision`

### Hardware checks
- [ ] Each source code in use produces the expected Port B byte on the bench.

---

## Chapter 3 — Method Registration (Setup Steps 1–5)

**Manual:** 5.1 steps 1–5 — 5.3 analytical group, 5.4 analytical condition,
5.5 sequence / internal standard / ATT table, 5.6 order of analytical channels
**Code:** `ui/anainf/group_panel.py`, `page_01_source.py`,
`page_02_attenuator.py`, `page_03_channel.py`, `core/persistence/group_pages.py`
**Depends on:** Chapter 2

### Story
The operator creates an analytical group and registers its method: the spark
sequence (purge, SEQ1–3 source/preburn/integration, clean), which channels are
measured in which sequence, and the internal-standard reference per channel.
ATT values are filled later by the adjustment (Chapter 4).

### Data saved
| Object | Table | When |
|---|---|---|
| Group | `analytical_groups` | New |
| Analytical condition | `page_01_source` + revision | Save |
| ATT table | `page_02_attenuator` + revision | Save / ATT accept |
| Channel order, ISE | `page_03_channel` + revision | Save |

### Review checklist
- [ ] Each page's fields and behaviour match its manual section.
- [ ] Save → reopen shows the same values; a revision is recorded.
- [ ] The values reach the hardware: page 1 drives the sequence timings,
      page 3 decides which channels are read.

### Tests to add
- `test_page_01_round_trip_and_revision`
- `test_page_02_round_trip_and_revision`
- `test_page_03_round_trip_and_revision`

### Hardware checks
- [ ] Timed on the bench in Chapter 5 (Job 5 burn uses these values).

---

## Chapter 4 — First Hardware Contact: Manual Scanning & ATT Adjustment (Steps 6–7)

**Manual:** 5.1 steps 6–7 — 11.2 manual scanning (entrance slit), Ch 6
attenuator sensitivity adjustment
**Code:** `core/hardware/`, `atmega2560pro_virtual_ports.ino`,
`core/adjustment/service.py`, `ui/adjustment/`, `docs/hardware/reference/` (reference)
**Depends on:** Chapter 3

### Story
The operator connects the instrument and aligns the entrance slit (manual
scanning). Then, in ATT adjustment, a high-content standard is burned while
the operator raises or lowers the ATT for one element until the intensity sits
in the manual's range, and accepts it into the ATT table. The manual's screen
also has -HV on/off, Start / Stop / Pause and a display scale.

Sequence on the wire: STOP pulse → RESET → argon purge (RESET/START/RESET) →
prespark with source code → integration → STOP pulse → per-channel ADC read →
clean → STOP on → shutdown.

### Data saved
| Object | Table | When |
|---|---|---|
| Each adjustment run and its burns | `run_records(kind="ATT_ADJUST")`, `run_burns` | Each burn |
| Accepted ATT (old → new) | `page_02_attenuator` + revision; run outcome | Accept |
| Manual scanning result | `run_records(kind="SCAN")` | Each scan |

### Known issues
- Firmware in the repo (Port B pins 32–38, not inverted) must be confirmed as flashed.
- Port B layout (bits 0–3 source, 0x10 STOP, 0x20 START, 0x30 RESET) to confirm against wiring.
- -HV control and manual scanning are not in the app.
- ATT adjustment runs are not saved yet.

### Review checklist
- [ ] Command stream of each sequence step matches the bench.
- [ ] Stop / abort leaves STOP on and the source off.
- [ ] -HV: which hardware line, and should the app control it?
- [ ] Manual scanning: which commands drive the scanning dial?

### Tests to add
- `test_att_adjustment_run_is_recorded_with_outcome`
- `test_att_accept_records_page_02_revision`
- `test_abort_mid_sequence_sets_stop_and_shutdown`

### Hardware checks
- [ ] Flash firmware; `# Spectroscopy Controller Ready.` on connect.
- [ ] STOP / START / RESET bytes drive the expected source-unit lines.
- [ ] Full burn: every channel returns `D,<value>`.
- [ ] ATT up/down on one channel moves the intensity as expected.
- [ ] USB pulled mid-burn: error names the step; failed burn saved.

---

## Chapter 5 — Drift-Correction Setup (Steps 8–12)

**Manual:** 5.1 steps 8–12 — 9.9 INT.1 raw intensity (Job 5), 5.7 drift
correction samples & targets (page 4), 9.6 INT.2 for target (Job 8),
9.4 two-point recalibration (Job 3), 9.8 INT.2 drift-corrected (Job 6)
**Code:** `ui/analysis/job_selection.py`, `analysis_run_job5.py`, `job8.py`,
`job3.py`, `job6.py`, `ui/anainf/page_04_drift.py`,
`core/analysis/analysis_worker.py`, `correction_engine.py`, `drift_service.py`
**Depends on:** Chapter 4

### Story
1. **Job 5** — burn setting-up samples, read raw intensities.
2. **Page 4** — register the H, L, K recalibration samples.
3. **Job 8** — burn them; their intensities are filed as page 4 targets.
4. **Job 3** — two-point recalibration: α = (H_t − L_t)/(I_H − I_L),
   β = H_t − α·I_H; k = 1.0.
5. **Job 6** — drift-corrected intensity I_DC = k(α·I + β).

Internal-standard rows use `*` for H/L/K, target 0, α 1.0, β 0.0, k 1.0.

### Data saved
| Object | Table | When |
|---|---|---|
| Every burn of Jobs 5, 8, 3, 6 | `run_records` + `run_burns` | Each burn |
| Recalibration samples | `page_04_drift` + revision | Save |
| Job 8 targets | `page_04_drift` + revision; run outcome | File |
| Job 3 α, β | `page_04_drift` + revision; run outcome | File |

### Known issues
- Job 8 and Job 3 filings were not saved (fixed in Chapter 0, Task 2 — verify here).
- No tests reference Job Selection or Jobs 5, 6.

### Review checklist
- [ ] Job 5 intensity = channel ADC / ISE ADC (hand-check one burn); overflow at 0.8.
- [ ] Job 8 skips blank and `*` rows; targets reopen on page 4.
- [ ] Job 3 α, β match the formula above.
- [ ] Job 6 matches I_DC = k(α·I + β).

### Tests to add
- `test_job8_files_targets_and_records_run`
- `test_job3_files_alpha_beta_and_records_run`
- `test_job6_applies_drift_correction_and_records_run`
- `test_job_selection_opens_each_job`

### Hardware checks
- [ ] Job 5 repeat burns on one sample: stable intensities.
- [ ] Job 8 on H and L → Job 3 → Job 6 on H returns ≈ H target.

---

## Chapter 6 — Working Curves & Matrix Correction (Steps 13–18)

**Manual:** 5.1 steps 13–18 — 7.1 chemical values, 7.2 standard samples,
9.7 INT.2 for working curve (Job 7), 7.3 working-curve coefficients, 5.8
page 5, 7.4–7.6 matrix correction, 5.9 page 6
**Code:** `ui/regression/`, `ui/analysis/analysis_run_job7.py`,
`ui/anainf/page_05_working_curve.py`, `page_06_matrix.py`,
`core/analysis/working_curve_service.py`, `matrix_correction_service.py`,
`core/persistence/working_curve_repository.py`, `matrix_correction_repository.py`
**Depends on:** Chapter 5

### Story
Enter the standards' known chemical values, assign them to the group, burn
each standard in Job 7, calculate a working curve per element, review and
file it to page 5 as a new active version, then calculate and file matrix
correction coefficients to page 6.

### Data saved
| Object | Table | When |
|---|---|---|
| Standards, known values | `working_standards`, `working_standard_values` + revision | Save |
| Job 7 burns | `run_records(kind="JOB7")` + `run_burns` | Each burn |
| Job 7 measurements | `working_curve_measurements`; run outcome | File |
| Curve versions | `working_curves`, `working_curve_coefficients` | File / activate |
| Matrix versions | `matrix_corrections` | File / activate |

### Known issues
- Job 7 filing was not saved (fixed in Chapter 0 — verify here).
- Regression Calculation now follows manual 7.3 (FLAG marks, S.D., all three
  curves, AR / ITG / ELE / NAME picker) and Matrix Calculation fits all matrix
  elements of a target together (manual 7.4-7.5 Type 1) and leaves out standards
  flagged `*` or `/`; both have tests. Still open: Type 2 (the curve and the
  coefficients fitted in one regression) is not built; registering a working
  curve should clear that element's matrix coefficients to 0.0 (manual 7.3 (7)),
  which the app does not do; the intensity of a standard cannot be edited on the
  Regression page (manual 7.3 (5), -0.1 = unused).
- Chemical Standards follows the manual 7.1 table (channels down, standards
  across, registration order, 10-character names) and has tests. A rename keeps
  the Job 7 intensities and FLAG marks; a delete removes them.
- Deleting an analytical group now deletes everything it owns, and a new group
  starts empty even when it gets the id of a deleted one
  (`core/persistence/group_repository.py`).

### Review checklist
- [ ] Curve formula and coefficients match 7.3.
- [ ] Too few points → clear error, nothing filed.
- [ ] Filing a new version retires the previous active one.
- [ ] Both matrix methods (7.5 two-element, 7.6 multi-element).

### Tests to add
- `test_job7_files_measurements_and_records_run`
- `test_regression_page_files_new_curve_version`
- `test_matrix_page_files_new_version`

### Hardware checks
- [ ] Job 7 on the standards; curve R² acceptable for each element.

---

## Chapter 7 — Completing the Method (Steps 19–25)

**Manual:** 5.1 steps 19–25 — 5.10 master-curve correction (page 7) and Job 4
(8.8), 5.11 display/print order (page 8), 5.12 transmission format, 5.13
purity (page 9), 5.14 standard values / product specs, 5.15 R control,
5.16 special formula, 5.17 copy analytical information, 5.19 histogram control
**Code:** `ui/anainf/page_07_master.py`, `page_08_display.py`,
`page_09_purity.py`, `page_10_result_settings.py`,
`ui/analysis/analysis_run_job4.py`, `ui/anainf/group_panel.py` (Copy, removed for now)
**Depends on:** Chapter 6

### Story
Finish the method: master-curve correction sample and target, then Job 4
(after recalibration) to obtain the master-curve coefficients; the order
results are shown and printed; purity; product limits and R-control widths;
special formulas. Finally the whole method can be copied to another group.

### Data saved
| Object | Table | When |
|---|---|---|
| Pages 7, 8, 9 | `page_07_master`, `page_08_display`, `page_09_purity` + revisions | Save |
| Job 4 burns and coefficients | `run_records(kind="JOB4")`; `page_07_master` + revision | File |
| Product limits, R control, result settings | `product_specifications`, `r_control_settings`, `result_calculation_settings` + revisions | Save |
| Group copy | all page JSON via `copy_group_pages` + revisions | Copy |

### Known issues
- Job 4 marked "not available" in Job Selection; untested.
- Copy group copied nothing (fixed in Chapter 0); per 5.17 it copies the whole method.
- 5.12 transmission, 5.16 special formula, 5.19 histogram control — implemented?

### Review checklist
- [ ] Each page against its manual section.
- [ ] Job 4 runs only after recalibration and files its coefficients.
- [ ] Copy produces an identical method in the destination group.

### Tests to add
- `test_pages_07_to_10_round_trip_and_revision`
- `test_job4_files_master_correction_and_records_run`
- `test_group_copy_copies_whole_method`

### Hardware checks
- [ ] Job 4 on the master sample.

---

## Chapter 8 — Daily Analysis (Content Analysis)

**Manual:** Ch 8 — 8.3 job selection, 8.4 operation mode O, 8.5 content
analysis (Job X), 8.6 modify / cancel, 8.7 three-time analysis (Job Y);
9.5 one-point recalibration (Job 2), 9.4 two-point (Job 3)
**Code:** `ui/analysis/analysis_run_job2.py`, `jobx.py`, `joby.py`,
`job_selection.py`, `core/analysis/correction_engine.py`,
`result_evaluation.py`, `core/persistence/result_repository.py`
**Depends on:** Chapter 7

### Story
Routine: recalibrate (Job 2 one-point → k = K_t / (α·I_K + β), or Job 3),
then analyse production samples (Job X): intensity → drift correction →
working curve → matrix correction → result, checked against product limits.
Job Y runs a third analysis when the first two exceed the variance limit and
averages the pair with the least variance. Results can be modified (marked
`*`) and individual burns cancelled.

### Data saved
| Object | Table | When |
|---|---|---|
| Every burn | `run_records(kind="JOB2/JOBX/JOBY")` + `run_burns` | Each burn |
| Job 2 k | `page_04_drift` + revision; run outcome | File |
| Content result | `analysis_results` linked from `run_records.analysis_result_id` | File |
| Modification / cancelled burn | kept alongside the original, never overwriting it | Modify / Cancel |

### Known issues
- Job 2 k was not saved (reproduced; fixed in Chapter 0).
- Jobs X, Y marked "not available" in Job Selection; untested.

### Review checklist
- [ ] Job X full chain hand-checked on one element.
- [ ] Job Y variance rule per 8.7.
- [ ] Modify / cancel per 8.6, originals kept.
- [ ] Operation mode O (8.4): which options apply to this app.

### Tests to add
- `test_job2_files_k_and_records_run`
- `test_jobx_files_result_linked_to_run`
- `test_joby_third_analysis_rule`
- `test_modify_result_keeps_original`

### Hardware checks
- [ ] Morning routine: Job 3 or Job 2 → Job X on a certified sample; result within tolerance.

---

## Chapter 9 — Reports & Run History

**Manual:** Ch 10 — daily reports, long-term repeatability, analytical
frequency, stability, data modification, histogram
**Code:** `ui/report/result_report_page.py`, `core/analysis/report_service.py`,
`core/persistence/result_repository.py`, `run_repository.py`, `config_history.py`
**Depends on:** Chapter 8

### Story
Review filed results in each report mode, and browse the run history: every
run, its burns (including failures) and the exact configuration it used, plus
the revision history of each configuration page.

### Review checklist
- [ ] Each report mode against its manual section and a hand calculation.
- [ ] Run history: filter by group, job, date, status; open a run.
- [ ] Revision history: list per page, compare two revisions.

### Tests to add
- `test_run_history_lists_and_filters_runs`
- `test_run_detail_shows_burns_and_snapshot`
- `test_revision_compare_lists_changes`

---

## Chapter 10 — Maintenance & Backup

**Manual:** Ch 11 — 11.1 waste discharge, 11.3 lamp test, 11.4 date/time,
11.5 system backup, 11.6 maintenance information, 11.7 TAN clear,
11.8 temperature / voltage / vacuum (11.2 manual scanning is in Chapter 4)
**Code:** `ui/maintenance/`, `core/maintenance/`,
`core/persistence/backup_service.py`, `portable_package.py`,
`docs/hardware/reference/task2_env_read.py` (environment sensors reference)
**Depends on:** Chapter 4

### Story
Record maintenance, back up and restore the whole system, move data with the
portable package, and run the instrument's maintenance operations.

### Known issues
- Waste discharge, lamp test, TAN clear and the environment display are
  journal-only; no hardware commands yet.
- Backups copy every table, so run history and revisions are included.
- **AN and TAN counters are placeholders.** The job pages show `AN` and `TAN`,
  but both only count burns on the page that is open, start at 0 each time, and
  are not saved. Manual 9.1: TAN is the total number of emissions (cleared by
  11.7 TAN Clear; the counter electrode is cleaned or replaced every 300
  burns), and AN is the number of emissions since the last waste discharge.
  To do (agreed 2026-12-16): keep both counts in the database, add one for every
  burn on every job (and ATT Adjustment and Manual Scanning), reset AN from
  Waste Discharge, reset TAN from TAN Clear, and show the stored values on the
  job pages. Open question for sir: which operations count as an emission.

### Review checklist
- [ ] Backup → restore keeps runs, burns and revisions; an older backup still restores.
- [ ] Which maintenance operations get real hardware commands.
- [ ] AN and TAN survive closing the page and the app, and Waste Discharge and
      TAN Clear reset the right one.

### Tests to add
- `test_backup_restore_keeps_run_history`
- `test_environment_readings_are_recorded` (if 11.8 is wired)
- `test_tan_counts_every_burn_and_survives_restart`
- `test_waste_discharge_resets_an_not_tan` / `test_tan_clear_resets_tan`

### Hardware checks
- [ ] Each wired maintenance operation on the bench.
