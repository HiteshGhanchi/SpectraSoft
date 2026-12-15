# Hardware reference (not yet implemented in the app)

Scripts kept from the old standalone test app (`Major_code2`) for features the app does not have yet.

| File | What it does | Needed for |
|---|---|---|
| `task2_env_read.py` | Reads vacuum (channel 46, `O,A,2D`), temperature (47, `2E`) and mains voltage (48, `2F`): select channel, wait 100 ms, `O,A,7C`, wait 10 ms, `O,A,3C`, wait 100 ms, `I`, read `D,<value>` | Maintenance screen (instrument status) |
| `task2_env_readings_sample.csv` | Sample output of that script | Checking scaling |

The old script was written for 115200 baud; the current firmware and app use 9600.
Scaling and alarm limits are still to be confirmed (see `docs/roadmap/plan.md`).
