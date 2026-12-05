# Questions for sir

Open questions found while checking the software against the manual (Manual.md).
Each one names the page, says what the manual says, what the software does now, and
asks the question in plain words.

---

## Q1. How should the ADC reading (0 to 4095) be turned into the intensity on screen?

**Where:** Attenuator Adjustment (manual section 6), the analysis run (Jobs 2, 3, 5, 6,
7, 8), and the target values on Page 4.

**What the manual says**
- Section 6, step 6: "The screen displays an intensity for the current ATT value."
- The reference table in sections 5 (step 7) and 6 gives the target as an intensity of
  **0.5 to 0.6**, and says a pre-correction intensity of **0.8 or more** overflows
  (when no internal standard is specified).
- The manual never mentions ADC counts, 12 bits or 4095. It does not say how the
  instrument gets from the hardware reading to the number shown on screen.

**What the software does now**
- The MCU command `I` returns `D,<value>`, a 12-bit number from 0 to 4095.
- **Attenuator Adjustment** divides it by 4095: `intensity = value / 4095`
  (for example 1124 / 4095 = 0.2745). So 0.5 is about 2048, 0.6 is about 2457 and
  0.8 (overflow) is about 3276.
- **The analysis run does not divide.** For a channel with no internal standard it uses
  the raw count (0 to 4095). For a channel with an internal standard it uses
  `channel count / internal-standard count x 100`. Only the internal-standard check
  (0.02, manual 8.4 note 2) divides by 4095.
- Because of this, the target values that Job 8 files into Page 4 are raw counts or
  ratios x 100, not values between 0 and 1.

**Questions**
1. Is the full scale of the instrument really 4095 = 1.0 on the manual's scale?
2. Is the on-screen intensity simply the reading divided by full scale, or is something
   else applied (for example the integration time or a gain)?
3. Is the overflow limit 0.8 really 80% of the ADC range on this hardware?
4. Should the analysis values, and the Page 4 targets and coefficients, use the same
   0-to-1 scale as the ATT page, or keep raw counts and ratios x 100 as they do now?

---

## Q2. Should Page 2 list all 45 integrators, and what ATT do unused channels get?

**Where:** Page 2, Attenuator Settings (manual 5.5).

**What the manual says**
- The ATT table lists every integrator (ITG 1 to 45, with PgUp for 29 to 45), used or not.
- ATT is a whole number from 0 to 63. It is filed by Attenuator Adjustment, or typed in.

**What the software does now**
- Page 2 shows only the channels chosen on Page 3, in analytical order.
- The ATT of channels that are not shown is kept when the page is saved.
- A channel with no saved ATT shows 0.

**Questions**
1. Is it enough to show only the channels the group uses?
2. Is an ATT of 0 safe for a channel that is never measured?
3. Is ATT written to the MCU for all 45 channels, or only for the used ones?

---

## Q3. Where is the number of analyses N set for Job 8 (and Jobs 2 and 3), and what is its default?

**Where:** Job 8, "INT.2 for target" (manual 9.6), reached from Page 4.

**What the manual says**
- N, the number of analyses, is set in Mode O (manual 9.3, item 3), up to 21.
- In Job 8, after the Nth measurement the message "File Completed" appears and the
  average (AVE) is filed in the H, L and K target items of Page 4.

**What the software does now**
- The software has no Mode O screen. Job 8 has its own N box (1 to 21, default 1).
  Targets are filed automatically after the Nth burn.

**Questions**
1. Should N come from a Mode O setting shared by all jobs instead of a box on each job?
2. What is the default N?

---

## Q4. Does Job 8 file the raw intensity or the drift-corrected intensity?

**Where:** Job 8, "INT.2 for target" (manual 9.6), and Page 4 (manual 5.7).

**What the manual says**
- Job 8 is called "INT.2 for target". The manual (9.2) describes INT.2 as the
  drift-corrected intensity, meaning the raw intensity corrected with the coefficients
  alpha, beta and k.
- Manual 5.7 says the targets are the intensities measured at the first set-up, and the
  neutral values for a new group are alpha 1, beta 0, k 1.

**What the software does now**
- Job 8 files the plain measured value (raw intensity). It does not apply alpha, beta or k.
- With the neutral values (alpha 1, beta 0, k 1) the two are the same, which is the case
  when targets are filed at first set-up.

**Question**
- When Job 8 is run again later, after alpha, beta or k have changed, should it file the
  drift-corrected intensity (INT.2) or still the raw one?
