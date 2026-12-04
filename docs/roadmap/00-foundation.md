# Chapter 0 — Foundation: Saving, Run History, Hardware Rules — Implementation Plan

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

**Spec:** `docs/roadmap/README.md` (Ground rules 1–6)

## Global Constraints

- Real hardware only: no simulation path, no fake controller outside `tests/`.
- New tables only; no `ALTER TABLE` on existing tables (`init_db` uses
  `Base.metadata.create_all`, which does not add columns).
- Timestamps are `DateTime(timezone=True)` with `server_default=func.now()`,
  matching `core/persistence/models.py`.
- Run commands from the repo root with the project venv:
  `QT_QPA_PLATFORM=offscreen ../.venv/bin/python -m pytest -q`.
- Branch: `feature/foundation-run-history`. One commit per task.

## Review Focus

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

### Task 1: Tests never touch the real database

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

PROJECT_DB = Path(__file__).resolve().parents[1] / "data.db"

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
Confirm no `data.db` was created in the repo root (`ls data.db` → not found).

- [ ] **Step 5: Commit** — `test: isolate test suite from the project database`

---

### Task 2: All group-page writes are saved (fixes Jobs 2/3/7/8 and group copy)

**Files:**
- Create: `core/persistence/group_pages.py`
- Modify (replace every direct write; list from
  `grep -rn "\.page_[0-9][0-9]_[a-z_]* *=" ui core`):
  `ui/anainf/page_01_source.py:447`, `page_02_attenuator.py:423`,
  `page_03_channel.py:658`, `page_04_drift.py:559`,
  `page_05_working_curve.py:773`, `page_06_matrix.py:674,798`,
  `page_07_master.py:552`, `page_08_display.py:539`, `page_09_purity.py:547`,
  `ui/regression/chemical_standards_page.py:521`,
  `ui/analysis/analysis_run_job2.py:711,769`, `job3.py:~827,898`,
  `job4.py:~772,839`, `job7.py:~675,727`, `job8.py:~696,710`,
  `core/adjustment/service.py:147`, `ui/anainf/group_panel.py:329`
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
  `store_group_page`. `group_panel.py` copy action calls `copy_group_pages`
  (all fields — manual 5.17 copies the whole analytical information).

- [ ] **Step 4: Run** `pytest -q` → all pass; guard test reports no offenders.

- [ ] **Step 5: Commit** — `fix: persist group page edits made in place (Jobs 2/3/7/8, group copy)`

---

### Task 3: Configuration revision history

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
    `instrument` (`emission_unit_type`), `working_curves` (active curves:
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

### Task 4: Hardware failures stop the run and leave the instrument safe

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

### Task 5: Run history storage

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

### Task 6: `RunSession` helper and Job 5 as the reference integration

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
  Reset (clearing burns) → `discard()` and a new session next Start; leaving
  the page (`_on_cancel` / `_go_back`) → `complete()`. Chapters 4–8 wire ATT
  adjustment and the other jobs the same way.

- [ ] **Step 1: Write the failing tests**
  - `test_run_session_is_lazy_until_first_burn` — no rows before; after one burn, 1 open run.
  - `test_run_session_complete_and_discard`.
  - `test_job5_page_saves_each_burn_and_completes_on_leave` — create a group in
    the test DB, build `Job5RunPage(MagicMock(), gid, name, "INT.1")`, call
    `_on_result` twice with a worker-shaped dict, then `_go_back()`; assert one
    `completed` `JOB5` run with 2 burns.
  - `test_job5_page_records_failed_burn` — `_on_error("integrate: AR 2 ITG 5: no ADC reply")` → burn `status == "failed"` with that message.
- [ ] **Step 2: Run** → FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `pytest -q` → all pass.
- [ ] **Step 5: Commit** — `feat: record Job 5 runs through RunSession`

---

### Task 7: Hardware verification (on the real instrument)

No code. Run on the bench with the committed firmware flashed.

- [ ] Start the app on an empty `data.db`; it opens without errors.
- [ ] Open Job 5 on a configured group, burn twice. Inspect
  `run_records` / `run_burns` (`sqlite3 data.db "select id,kind,status from run_records; select run_id,burn_no,status from run_burns;"`): 1 open run, 2 `ok` burns.
- [ ] Leave the page → run is `completed`.
- [ ] Unplug USB mid-burn → error shown naming the step; a `failed` burn is
  saved; spark stand is left with STOP on.
- [ ] Kill the app mid-run, restart → that run is `abandoned`.
- [ ] Merge `feature/foundation-run-history` into `main`.
