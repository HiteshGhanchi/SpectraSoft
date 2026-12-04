# Chapter 2 — Reference Setup

**Manual:** 5.1 preface and 5.18 (element name & wavelength table, set by the
manufacturer), source codes used by 5.4, emission unit (HPSG-300 / HVS)
**Code:** `ui/settings/master_elements_page.py`, `ui/settings/source_codes_page.py`,
`ui/settings/instrument_configuration_page.py`,
`core/persistence/reference_data.py`, `core/persistence/configuration.py`,
`import_data/`
**Depends on:** Chapter 1

## Story
The instrument's fixed facts: the 45 element channels (ITG → element,
wavelength), the 16 source codes (now sent on Port B bits 0–3; Normal Spark =
9), and the installed emission unit. The manual says the element table is not
changed without the manufacturer's direction — set once, then protected.

## Data saved
| Object | Table | When |
|---|---|---|
| Element channels | `master_elements` + `config_revisions` | Save |
| Source codes | `source_codes` + `config_revisions` | Save |
| Emission unit | `instrument_configuration` + `config_revisions` | Save |

## Review checklist
- [ ] Element table matches the physical instrument.
- [ ] Source-code table matches the source unit wiring.
- [ ] Should editing the element table be locked or confirmed?

## Tests to add
- `test_master_elements_save_records_revision`
- `test_source_codes_save_records_revision`
- `test_instrument_configuration_save_records_revision`

## Hardware checks
- [ ] Each source code in use produces the expected Port B byte on the bench.
