# Chapter 3 — Method Registration (Setup Steps 1–5)

**Manual:** 5.1 steps 1–5 — 5.3 analytical group, 5.4 analytical condition,
5.5 sequence / internal standard / ATT table, 5.6 order of analytical channels
**Code:** `ui/anainf/group_panel.py`, `page_01_source.py`,
`page_02_attenuator.py`, `page_03_channel.py`, `core/persistence/group_pages.py`
**Depends on:** Chapter 2

## Story
The operator creates an analytical group and registers its method: the spark
sequence (purge, SEQ1–3 source/preburn/integration, clean), which channels are
measured in which sequence, and the internal-standard reference per channel.
ATT values are filled later by the adjustment (Chapter 4).

## Data saved
| Object | Table | When |
|---|---|---|
| Group | `analytical_groups` | New |
| Analytical condition | `page_01_source` + revision | Save |
| ATT table | `page_02_attenuator` + revision | Save / ATT accept |
| Channel order, ISE | `page_03_channel` + revision | Save |

## Review checklist
- [ ] Each page's fields and behaviour match its manual section.
- [ ] Save → reopen shows the same values; a revision is recorded.
- [ ] The values reach the hardware: page 1 drives the sequence timings,
      page 3 decides which channels are read.

## Tests to add
- `test_page_01_round_trip_and_revision`
- `test_page_02_round_trip_and_revision`
- `test_page_03_round_trip_and_revision`

## Hardware checks
- [ ] Timed on the bench in Chapter 5 (Job 5 burn uses these values).
