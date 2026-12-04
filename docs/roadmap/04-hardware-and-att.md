# Chapter 4 — First Hardware Contact: Manual Scanning & ATT Adjustment (Steps 6–7)

**Manual:** 5.1 steps 6–7 — 11.2 manual scanning (entrance slit), Ch 6
attenuator sensitivity adjustment
**Code:** `core/hardware/`, `atmega2560pro_virtual_ports.ino`,
`core/adjustment/service.py`, `ui/adjustment/`, `Major_code2/` (reference)
**Depends on:** Chapter 3

## Story
The operator connects the instrument and aligns the entrance slit (manual
scanning). Then, in ATT adjustment, a high-content standard is burned while
the operator raises or lowers the ATT for one element until the intensity sits
in the manual's range, and accepts it into the ATT table. The manual's screen
also has -HV on/off, Start / Stop / Pause and a display scale.

Sequence on the wire: STOP pulse → RESET → argon purge (RESET/START/RESET) →
prespark with source code → integration → STOP pulse → per-channel ADC read →
clean → STOP on → shutdown.

## Data saved
| Object | Table | When |
|---|---|---|
| Each adjustment run and its burns | `run_records(kind="ATT_ADJUST")`, `run_burns` | Each burn |
| Accepted ATT (old → new) | `page_02_attenuator` + revision; run outcome | Accept |
| Manual scanning result | `run_records(kind="SCAN")` | Each scan |

## Known issues
- Firmware in the repo (Port B pins 32–38, not inverted) must be confirmed as flashed.
- Port B layout (bits 0–3 source, 0x10 STOP, 0x20 START, 0x30 RESET) to confirm against wiring.
- -HV control and manual scanning are not in the app.
- ATT adjustment runs are not saved yet.

## Review checklist
- [ ] Command stream of each sequence step matches the bench.
- [ ] Stop / abort leaves STOP on and the source off.
- [ ] -HV: which hardware line, and should the app control it?
- [ ] Manual scanning: which commands drive the scanning dial?

## Tests to add
- `test_att_adjustment_run_is_recorded_with_outcome`
- `test_att_accept_records_page_02_revision`
- `test_abort_mid_sequence_sets_stop_and_shutdown`

## Hardware checks
- [ ] Flash firmware; `# Spectroscopy Controller Ready.` on connect.
- [ ] STOP / START / RESET bytes drive the expected source-unit lines.
- [ ] Full burn: every channel returns `D,<value>`.
- [ ] ATT up/down on one channel moves the intensity as expected.
- [ ] USB pulled mid-burn: error names the step; failed burn saved.
