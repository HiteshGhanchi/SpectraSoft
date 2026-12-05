# Questions for sir

Open questions found while checking the software against the manual (Manual.md).
Each one says where it comes up, what the manual says, what the software does now,
and what we need to know.

---

## Q1. How is the ADC value (0-4095) turned into the on-screen intensity (0-1)?

**Page:** Attenuator Adjustment (manual section 6, "Adjustment of Attenuator Sensitivity").
The analysis run (Jobs 2, 3, 5-8 and the drift targets on Page 4) uses a different
representation, see "What the software does now".

**What the manual says**
- Section 6, step 6: "The screen displays an intensity for the current ATT value."
- The reference table (section 5, step 7 and section 6) gives the target as an
  intensity of **0.5 - 0.6**, and says a pre-correction intensity of **0.8 or more
  overflows** (no internal standard).
- The manual never mentions ADC counts, 12 bits or 4095. It does not say how the
  instrument gets from the hardware reading to the number shown on screen.

**What the software does now**
- The MCU command `I` returns `D,<value>`, a 12-bit number from 0 to 4095.
- The software divides it by 4095: `intensity = value / 4095`.
  Example: 1124 / 4095 = 0.2745.
- This is in `core/adjustment/service.py` (`measure_once`), with
  `ADC_MAX_VALUE = 4095` in `import_data/constants.py`.
- The **analysis run does not divide**: `core/analysis/analysis_worker.py`
  (`_apply_ise_ratio`) returns the raw ADC count (0-4095) for a channel with no
  internal standard, and `element ADC / internal-standard ADC * 100` for a channel
  with one. Only the internal-standard check (0.02) in
  `core/analysis/measurement_check.py` divides by 4095.
- So the Page 4 targets filed by Job 8 are raw counts or ratios x 100, not 0-1 values.
- The limits become: 0.5 = about 2048, 0.6 = about 2457, 0.8 = about 3276 (overflow).

**What we do not know**
1. Is the instrument's full scale really 4095 = 1.0, or is the on-screen value
   scaled some other way?
2. Is the on-screen intensity just the raw reading divided by full scale, or is
   something else applied (for example the integration time or a gain)?
3. Is overflow (0.8) really at 80% of the ADC range for this hardware?
4. Should analysis values, and the Page 4 targets and coefficients, use the same 0-1
   scale as the ATT page, or raw counts / ratios x 100 as they do now?

**Why it matters**
ATT is a setting from 0 to 63 that the operator changes, and the intensity from 0
to 1 is the reading it is judged by. The target 0.5 - 0.6 only means something if
this conversion matches the real instrument.

---

## Q2. Should Page 2 show all 45 integrators, and what ATT do unused channels get?

**Page:** Page 2, Attenuator Settings (manual 5.5).

**What the manual says**
- The ATT table lists every integrator (ITG 1 to 45, PgUp for 29-45), used or not.
- ATT is 0 to 63, filed by Attenuator Adjustment or typed in.

**What the software does now**
- Page 2 shows only the channels chosen on Page 3, in analytical order.
- ATT of channels that are not shown is kept when the page is saved.
- A channel with no saved ATT shows 0.

**What we do not know**
1. Is it enough to show only the channels the group uses?
2. Is an ATT of 0 safe for a channel that is never measured, and is ATT written to the
   MCU for all 45 channels or only the used ones?
