# Questions for sir

Open questions found while checking the software against the manual (docs/instrument-manual/QC-E1-instruction-manual.md).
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

---

## Q5. Should the averages measured in Jobs 2 and 3 be kept, or only printed?

**Where:** Job 2 (1-point, manual 9.5) and Job 3 (2-point, manual 9.4).

**What the manual says**
- When the N measurements of a sample are done, the average per element is shown on
  screen and "sent to the printer", then "Set next Sample" appears (9.4 step 7, 9.5 step 7).
- Only the results of Cal (F3) are filed in the Drift Correction table: alpha and beta
  (Job 3), or k (Job 2). The sample averages themselves are not said to be filed.
- Job 8 is different: its averages are filed in the H, L and K intensity items (9.6 step 8).
- The manual does not say what happens to the sample averages when the job is left.

**What the software does now**
- Job 2 and Job 3 keep the sample averages only in memory until Cal is pressed or the
  page is left. They are not saved. Print and Export CSV are separate buttons.
- Job 8 files its averages into Page 4 automatically after the Nth burn.

**Questions**
1. Is it correct that the sample averages of Jobs 2 and 3 are not stored anywhere?
2. Should they be printed automatically after the Nth burn, as the manual says, instead of
   with a Print button?

---

## Q6. Cal pressed halfway, and what to do with the internal-standard channel

**Where:** Jobs 2 and 3 (manual 9.4 and 9.5, note 1) and Page 4 (manual 5.7).

**What the manual says**
- If Cal is pressed halfway, only the elements that have values are calculated; the other
  elements keep their previous values.
- Page 4 gives the internal-standard channel the fixed values `*`, 0, 1, 0, 1 (5.7).
- The manual does not say whether the internal-standard row appears in the job screens.

**What the software does now**
- Cal calculates only the channels whose samples were measured; others keep previous values.
- The internal-standard row is not listed in the jobs and is never changed by Cal.
- A channel whose target is 0 (not filed by Job 8) is skipped with the reason "run Job 8 first".

**Questions**
1. Is it right to leave the internal-standard row out of Jobs 2, 3 and 8?
2. If a target is still 0, should Cal skip the channel (as now) or show an error?

---

## Q7. Jobs 2, 3 and 8 have not been tried on the real instrument

**Where:** Jobs 2, 3 and 8.

**What we know**
- The logic and screens are checked with tests only. The real firmware returns 0 on inputs
  that are not wired, so a full run with real samples has not been done.
- The manual does not give the 1-point formula in words. The software uses
  k = K target / (alpha x I + beta), taken from manual 5.7 (k = H_target / (alpha x I_H + beta)).

**Question**
- Is k = K target / (alpha x I + beta) the right 1-point formula, with alpha and beta taken
  from Page 4 (alpha 1 and beta 0 when they were never calibrated)?

---

## Q8. Is 100% correction (Y/N) meant to be on by default for every element?

**Where:** Page 5, Working Curve Coefficients, Y/N column (manual 5.8).

**What the manual says**
- Y/N says whether an element needs 100% correction: Y yes, N no, I internal standard.
- The manual says to use 100% correction when the internal standard varies by more than 5%.
- Its example screen shows Y for every element except the internal standard.

**What the software does now**
- New rows start at Y (and I for the internal standard).

**Questions**
1. Is Y the right default, or should rows start blank or N until the lab decides?
2. When should the software apply 100% correction in an analysis? It is not applied
   anywhere yet.

---

## Q9. How exactly does a channel skip choose between the low and the high curve?

**Where:** Page 5, SKIP and POINT (manual 5.8), and the content analysis.

**What the manual says**
- Channel skip is used when the working curve is split into a low-content and a
  high-content curve. The low-content row has "+" in SKIP; the next row has the same
  name and is the high-content curve.
- POINT is "the content when dividing the working curve" (6 digits including the point).
- The manual does not say which row holds POINT, or whether the comparison uses the
  low-curve content or the high-curve content.

**What the software does now**
- It calculates the content on the low-content curve first. If that content is at or
  below POINT it is the result; otherwise the high-content curve of the next row is used.
- POINT is read from the "+" row (from the next row if the "+" row has none).
- Page 5 asks for a POINT above 0 on every "+" row.

**Questions**
1. Is the low-content curve the one tested against POINT?
2. Should POINT be entered on the "+" row, the high row, or both?
3. Is a content exactly equal to POINT on the low or the high curve?

---

## Q10. Matrix correction on a channel skip, and the order of D and L

**Where:** Page 6 (manual 5.9, Note 1) and the content analysis.

**What the manual says**
- The equation is C = C0 (1 + sum dj Cj) + sum lj Cj.
- On a channel skip the coefficient is calculated separately on each section of the
  working curve. The manual does not say which section's coefficient applies to the one
  merged result.

**What the software does now**
- It follows the equation above (D acts on C0, L is added afterwards).
- Each section of a channel skip is registered under its own AR-No. The analysis merges
  the two sections into one content first, then applies the first section's coefficient.

**Questions**
1. Should the correction be applied to each section before the merge (low section with its
   own coefficient, high section with its own)?
2. When both D and L are registered for one element, is the equation above exactly the order used?

---

## Q11. How are AC and MC applied to one result, and which row serves a channel skip?

**Where:** Page 7 (manual 5.10), Job 4 (manual 8.8) and the content analysis.

**What the manual says**
- AC = Ct - C0 (additive) and MC = Ct / C0 (multiplicative) are both calculated and filed.
- The analysis text reads "C > Ct then C_AC = C + AC" and "C > Ct then C_MC = C x MC".
  The second condition looks like a misprint.

**What the software does now**
- Job 4 files both AC and MC (within D1: AC 0, MC 1; beyond D2: "Range Over!!", old values stay).
- When Page 7 has a TARGET, a result above it becomes C + AC and any other result C x MC
  (the second "C > Ct" is read as "otherwise"). Without a TARGET it uses C x MC + AC as before.
- For a channel-skip pair Job 4 files the same AC and MC on both rows and the analysis uses the first row.

**Questions**
1. Is the result C + AC for one side of the target and C x MC for the other (which side)?
   Or should only one of the two be used?
2. For a channel-skip pair, which row's AC and MC apply to the merged result?

---

## Q12. How are results rounded and written on screen and in reports (Page 8)?

**Where:** Page 8, FIG., DECI. and MAGN. (manual 5.11) and the result screens and reports.

**What the manual says**
- Its example table for the value .12345: FIG 3, DECI 3 gives ".123"; FIG 4, DECI 2, MAGN 2
  gives "12.34"; FIG 4, DECI 2, MAGN 3 gives "****".
- A value shown with a leading point (".123"), and 12.345 shown as 12.34.

**What the software does now**
- It rounds (12.345 is shown as 12.35) and writes a leading zero ("0.123").
- It shows "****" when the digits exceed FIG., and FIG. 0 shows a floating value.
- Jobs X and Y pass DECI. and MAGN. only; FIG. is not used there yet.

**Questions**
1. Should the value be cut off (12.34) or rounded (12.35)?
2. Is the leading zero dropped on purpose (".123")?
3. The manual also has a Data Transmission format (5.12) with the same four items.
   Our software skips that page. Is it needed?
