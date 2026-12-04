# Chapter 1 — Startup & App Shell (Homepage + Navbar)

**Manual:** Ch 2 (system start/stop), Ch 4 (master menu)
**Code:** `main.py`, `core/persistence/database.py`, `ui/main_window.py`,
`ui/anainf/group_panel.py`, `ui/theme.py`, `ui/help/workflow_guide_page.py`,
`tools/check_hardware_connection.py`
**Depends on:** Chapter 0

## Story
The operator starts the app: the database opens (or is created and seeded),
runs left open by a crash are marked abandoned, and the main window shows the
menu, the analytical-group list and the work area. The manual's master menu
has six entries — Analytical information, Attenuator adjustment, Regression
calculation, Analysis, Report, Maintenance; the app spreads these over more
top-level menus.

## Data saved
| Object | Table | When |
|---|---|---|
| Analytical group | `analytical_groups` | New / Delete |
| Abandoned runs | `run_records.status` | Every start |

## Review checklist
- [ ] Start on an empty DB, an existing DB, and a restored backup.
- [ ] Menu: does it follow the manual's six-entry master menu, and where do
      Master Elements, Source Codes, Settings, Result Settings fit?
- [ ] Every menu item opens the right page; group-dependent pages warn when none is selected.
- [ ] Deleting a group that has runs and results — decide the rule.
- [ ] Leaving a page while a burn is running.

## Tests to add
- `test_main_window_opens_on_fresh_database`
- `test_menu_actions_open_expected_pages`
- `test_group_panel_create_and_delete`

## Hardware checks
- [ ] `python tools/check_hardware_connection.py` finds the MCU and reads `# Spectroscopy Controller Ready.`
