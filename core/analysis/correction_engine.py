"""
SpectraSoft — Correction Engine

Applies the full SpectraSoft correction chain:

1. Page 4 Drift Correction
       I_DC = k * (alpha * I + beta)

2. Page 5 Working Curve
       C0 = a*I_DC^3 + b*I_DC^2 + c*I_DC + d

3. Page 6 Matrix Correction
       L type:
           C = C0 + sum(lj * Cj)

       D type:
           C = C0 * (1 + sum(dj * Cj))

4. Page 7 Master Curve Correction
       C = (C * MC) + AC

5. Page 9 Purity Calculation
       C_base = 100 - sum(C_impurities)

All data is read from the selected Analytical Group.
"""

from import_data.constants import PURITY_TOTAL_PERCENT
from core.analysis.channel_identity import (
    channel_display_name,
    channel_keys,
    normalized_channel_rows,
)


class CorrectionEngine:
    def __init__(self, group_data: dict):
        self.group_data = group_data or {}

    # =========================================================================
    # Full Pipeline
    # =========================================================================

    def apply_all(self, intensities: dict) -> dict:
        """
        Apply full content-analysis correction chain.

        Input:
            pre-correction intensities

        Output:
            final corrected concentrations
        """
        drifted = self.apply_drift(intensities)
        content = self.apply_working_curve(drifted)
        matrix_corrected = self.apply_matrix(content)
        master_corrected = self.apply_master(matrix_corrected)
        purity_corrected = self.apply_purity(master_corrected)

        return purity_corrected

    # =========================================================================
    # Channel (AR-keyed) pipeline
    #
    # Drift (Page 4) and the working curve (Page 5) belong to one analytical row,
    # identified by its AR number (manual 5.5 notes 1 and 2). A channel skip makes
    # two rows give ONE result for the element, so after the curve the pair is
    # merged and the later stages (matrix, master curve, purity) work on one
    # value per element NAME, which Page 3 keeps unique.
    # =========================================================================

    def apply_all_by_channel(self, channel_intensities: dict) -> dict:
        """Full chain from AR-keyed intensities ({"AR:3": value}) to contents by NAME."""
        drifted = self.apply_drift_by_channel(channel_intensities)
        contents = self.apply_working_curve_by_channel(drifted)
        by_element = self.merge_channel_skip(contents)
        return self.apply_purity(self.apply_master(self.apply_matrix(by_element)))

    def apply_drift_by_channel(self, channel_intensities: dict) -> dict:
        """I_DC = k * (alpha * I + beta) for each AR-keyed intensity."""
        rows = self._page_rows_by_channel(
            self.group_data.get("page_04_drift", {}), "rows"
        )
        corrected = {}
        for key, intensity in channel_intensities.items():
            i_value = self._to_float(intensity, 0.0)
            ar = self._ar_from_key(key)
            row = rows.get(ar)
            if not row:
                corrected[key] = i_value
                continue
            alpha = self._to_float(row.get("alpha", ""), 1.0)
            beta = self._to_float(row.get("beta", ""), 0.0)
            k_coeff = self._to_float(row.get("k_coeff", ""), 1.0)
            corrected[key] = k_coeff * ((alpha * i_value) + beta)
        return corrected

    def apply_working_curve_by_channel(self, channel_i_dc: dict) -> dict:
        """C = a*I^3 + b*I^2 + c*I + d for each AR-keyed corrected intensity."""
        rows = self._page_rows_by_channel(
            self.group_data.get("page_05_wc", {}), "coefficients"
        )
        normalized = self.group_data.get("page_05_active_coefficients", {})
        normalized = normalized if isinstance(normalized, dict) else {}
        # The regression store files each channel under a key that is unique in the
        # group (NAME, or NAME#AR when a channel skip shares the name).
        keys = {
            int(c["ar_no"]): c["key"]
            for c in channel_keys(self.group_data.get("page_03_channel", []))
        }

        contents = {}
        for key, i_dc in channel_i_dc.items():
            ar = self._ar_from_key(key)
            coeff = rows.get(ar, {})
            channel_key = keys.get(ar)
            if channel_key is not None:
                for name, row in normalized.items():
                    if self._key(name) == self._key(channel_key) and isinstance(row, dict):
                        coeff = row
            i_value = self._to_float(i_dc, 0.0)
            a = self._to_float(coeff.get("a", 0.0), 0.0)
            b = self._to_float(coeff.get("b", 0.0), 0.0)
            c = self._to_float(coeff.get("c", 1.0), 1.0)
            d = self._to_float(coeff.get("d", 0.0), 0.0)
            contents[key] = a * i_value ** 3 + b * i_value ** 2 + c * i_value + d
        return contents

    def merge_channel_skip(self, channel_contents: dict) -> dict:
        """One content per element NAME; a channel-skip pair gives one value.

        Manual 5.8: the low-content row carries "+" and is followed by the
        high-content row with exactly the same name. POINT is the content where
        the working curve is divided: the low-content curve is used up to POINT,
        the high-content curve above it.
        """
        channels = self._channels()
        coefficient_rows = self._page_rows_by_channel(
            self.group_data.get("page_05_wc", {}), "coefficients"
        )
        by_ar = {self._ar_from_key(k): v for k, v in channel_contents.items()}
        result = {}
        skip_second = set()
        for index, channel in enumerate(channels):
            ar = int(channel["ar_no"])
            if ar in skip_second or ar not in by_ar:
                continue
            label = channel_display_name(channel, index)
            row = coefficient_rows.get(ar, {})
            following = channels[index + 1] if index + 1 < len(channels) else None
            is_pair = (
                str(row.get("skip", "")).strip() == "+"
                and following is not None
                and int(following["ar_no"]) in by_ar
                and self._key(channel_display_name(following)) == self._key(label)
            )
            if is_pair:
                high_ar = int(following["ar_no"])
                high_row = coefficient_rows.get(high_ar, {})
                point = self._to_float(row.get("point", 0.0), 0.0) or self._to_float(
                    high_row.get("point", 0.0), 0.0
                )
                low_value = by_ar[ar]
                value = low_value if low_value <= point else by_ar[high_ar]
                skip_second.add(high_ar)
            else:
                value = by_ar[ar]
            result_key = label
            if result_key in result:
                result_key = f"{label}#{ar}"  # never overwrite another channel
            result[result_key] = value
        return result

    def _channels(self) -> list:
        rows = self.group_data.get("page_03_channel", [])
        return normalized_channel_rows(rows if isinstance(rows, list) else [])

    @staticmethod
    def _ar_from_key(key) -> int:
        text = str(key)
        if text.upper().startswith("AR:"):
            text = text[3:]
        try:
            return int(text)
        except ValueError:
            return 0

    def _page_rows_by_channel(self, page: dict, list_key: str) -> dict:
        """{AR number: page row}. Rows carry ar_no; a row saved for another ITG is
        stale and ignored. Rows saved before AR numbers existed are matched by NAME,
        in order."""
        rows = page.get(list_key, []) if isinstance(page, dict) else []
        rows = [r for r in rows if isinstance(r, dict)] if isinstance(rows, list) else []
        channels = self._channels()
        by_ar, legacy = {}, {}
        for row in rows:
            ar = str(row.get("ar_no", "")).strip()
            if ar:
                by_ar[ar] = row
            else:
                label = row.get("name") or row.get("element") or row.get("ele")
                legacy.setdefault(self._key(label), []).append(row)
        matched = {}
        for index, channel in enumerate(channels):
            ar = int(channel["ar_no"])
            row = by_ar.get(str(ar))
            if row is not None:
                saved_itg = str(row.get("itg", "")).strip()
                if saved_itg and saved_itg != str(channel.get("itg", "")).strip():
                    continue
                matched[ar] = row
                continue
            candidates = legacy.get(self._key(channel_display_name(channel, index)))
            if candidates:
                matched[ar] = candidates.pop(0)
        return matched

    # =========================================================================
    # Page 4: Drift Correction
    # =========================================================================

    def apply_drift(self, intensities: dict) -> dict:
        """
        Apply Page 4 drift correction per element.

        Formula:
            I_DC = k * (alpha * I + beta)

        If an element has no Page 4 row, neutral correction is used.
        """
        drift_rows = self._get_page4_drift_rows()
        corrected = {}

        for elem_name, intensity in intensities.items():
            lookup_key = self._key(elem_name)
            row = drift_rows.get(lookup_key)

            i_value = self._to_float(intensity, 0.0)

            if not row:
                corrected[elem_name] = i_value
                continue

            alpha = self._to_float(row.get("alpha", ""), 1.0)
            beta = self._to_float(row.get("beta", ""), 0.0)
            k_coeff = self._to_float(row.get("k_coeff", ""), 1.0)

            corrected[elem_name] = k_coeff * ((alpha * i_value) + beta)

        return corrected

    def _get_page4_drift_rows(self) -> dict:
        """
        Build lookup:
            ELEMENT_NAME_UPPER -> Page 4 row
        """
        page4 = self.group_data.get("page_04_drift", {})

        if not isinstance(page4, dict):
            return {}

        rows = page4.get("rows", [])

        if not isinstance(rows, list):
            return {}

        lookup = {}

        for row in rows:
            name = str(row.get("name", "")).strip()

            if name:
                lookup[self._key(name)] = row

        return lookup

    # =========================================================================
    # Page 5: Working Curve
    # =========================================================================

    def apply_working_curve(self, intensities: dict) -> dict:
        """
        Apply Page 5 working curve.

        Formula:
            C = a*I^3 + b*I^2 + c*I + d

        This should be used after drift correction.
        """
        coeffs = self._get_page5_coefficients()
        results = {}

        for elem_name, intensity in intensities.items():
            lookup_key = self._key(elem_name)
            coeff = coeffs.get(lookup_key, {})

            a = self._to_float(coeff.get("a", 0.0), 0.0)
            b = self._to_float(coeff.get("b", 0.0), 0.0)
            c = self._to_float(coeff.get("c", 1.0), 1.0)
            d = self._to_float(coeff.get("d", 0.0), 0.0)

            i_value = self._to_float(intensity, 0.0)

            results[elem_name] = (
                a * (i_value ** 3) +
                b * (i_value ** 2) +
                c * i_value +
                d
            )

        return results

    def _get_page5_coefficients(self) -> dict:
        """
        Build lookup:
            ELEMENT_NAME_UPPER -> Page 5 coefficient row
        """
        page5 = self.group_data.get("page_05_wc", {})
        lookup = {}
        if isinstance(page5, dict):
            rows = page5.get("coefficients", [])
            if isinstance(rows, list):
                for row in rows:
                    for key in ["element", "name", "ele"]:
                        value = str(row.get(key, "")).strip()
                        if value:
                            lookup[self._key(value)] = row

        normalized = self.group_data.get("page_05_active_coefficients", {})
        if isinstance(normalized, dict):
            for name, row in normalized.items():
                if isinstance(row, dict):
                    lookup[self._key(name)] = row

        return lookup

    # =========================================================================
    # Page 6: Matrix Correction
    # =========================================================================

    def apply_matrix(self, concentrations: dict) -> dict:
        """
        Apply Page 6 matrix correction.

        L = additive / overlap correction:
            C = C0 + Σ(lj * Cj)

        D = multiplicative / matrix correction:
            C = C0 * (1 + Σ(dj * Cj))

        Both together (manual 5.9): C = C0 (1 + Σ dj Cj) + Σ lj Cj.
        A row filed for one section of a channel skip ("NAME#AR") applies to
        the merged channel NAME; the first row of a pair wins.
        """

        corrections = self._get_page6_corrections()

        if not corrections:
            return dict(concentrations)

        original = dict(concentrations)
        corrected = dict(concentrations)

        # Group correction rows by target element
        grouped = {}

        for row in corrections:
            target = self._canonical_key(self._strip_ar(
                row.get("target_element")
                or row.get("target_name")
                or ""
            ))

            if not target:
                continue

            seen = {
                (self._strip_ar(r.get("interfering_element") or r.get("interfering_name")),
                 str(r.get("type", "")).strip().upper())
                for r in grouped.get(target, [])
            }
            this = (
                self._strip_ar(row.get("interfering_element") or row.get("interfering_name")),
                str(row.get("type", "")).strip().upper(),
            )
            if this in seen:
                continue
            grouped.setdefault(target, []).append(row)

        # Apply corrections
        for elem_name, c0 in original.items():
            target_key = self._canonical_key(elem_name)

            if target_key not in grouped:
                corrected[elem_name] = c0
                continue

            base_value = self._to_float(c0, 0.0)

            l_sum = 0.0
            d_sum = 0.0

            # Iterate through all correction rows for this target
            for row in grouped[target_key]:
                corr_type = str(row.get("type", "")).strip().upper()
                coeff = self._to_float(row.get("coeff", 0.0), 0.0)

                interfering_key = self._canonical_key(self._strip_ar(
                    row.get("interfering_element")
                    or row.get("interfering_name")
                    or ""
                ))

                if not interfering_key:
                    continue

                interfering_value = self._get_canonical_value(original, interfering_key)

                if corr_type == "L":
                    l_sum += coeff * interfering_value

                elif corr_type == "D":
                    d_sum += coeff * interfering_value

            # Manual 5.9: C = C0 (1 + sum dj Cj) + sum lj Cj
            corrected[elem_name] = base_value * (1.0 + d_sum) + l_sum

        return corrected

    def _get_page6_corrections(self) -> list:
        page6 = self.group_data.get("page_06_matrix", {})
        legacy = page6.get("corrections", []) if isinstance(page6, dict) else []
        if not isinstance(legacy, list):
            legacy = []

        normalized = self.group_data.get("page_06_active_corrections", [])
        if not isinstance(normalized, list):
            normalized = []

        normalized_rows = []
        normalized_keys = set()
        for row in normalized:
            if not isinstance(row, dict):
                continue
            target = row.get("target_element_key") or row.get("target_element")
            interfering = row.get("interfering_element_key") or row.get("interfering_element")
            correction_type = row.get("correction_type") or row.get("type")
            key = (self._canonical_key(target), self._canonical_key(interfering), str(correction_type or "").strip().upper())
            if not key[0] or not key[1] or key[2] not in {"L", "D"}:
                continue
            normalized_keys.add(key)
            normalized_rows.append({
                "target_name": key[0],
                "interfering_name": key[1],
                "type": key[2],
                "coeff": row.get("coefficient", row.get("coeff", 0.0)),
            })

        authoritative = self.group_data.get("page_06_authoritative_keys", [])
        if not isinstance(authoritative, list):
            authoritative = []
        authoritative_keys = {
            (self._key(row[0]), self._key(row[1]), str(row[2]).strip().upper())
            for row in authoritative
            if isinstance(row, (list, tuple)) and len(row) == 3
        }

        merged = list(normalized_rows)
        for row in legacy:
            if not isinstance(row, dict):
                continue
            key = (
                self._canonical_key(row.get("target_element") or row.get("target_name")),
                self._canonical_key(row.get("interfering_element") or row.get("interfering_name")),
                str(row.get("type", "")).strip().upper(),
            )
            if key not in normalized_keys and key not in authoritative_keys:
                merged.append(row)
        return merged

    # =========================================================================
    # Page 7: Master Curve Correction
    # =========================================================================

    def apply_master(self, concentrations: dict) -> dict:
        """
        Apply Page 7 master curve / y-correction.

        Formula:
            C_master = (C * MC) + AC

        Defaults:
            MC = 1.0000
            AC = 0.00000
        """
        master_rows = self._get_page7_master_rows()

        if not master_rows:
            return dict(concentrations)

        corrected = {}

        for elem_name, value in concentrations.items():
            row = master_rows.get(self._canonical_key(elem_name))

            c_value = self._to_float(value, 0.0)

            if not row:
                corrected[elem_name] = c_value
                continue

            ac = self._to_float(row.get("ac", ""), 0.0)
            mc = self._to_float(row.get("mc", ""), 1.0)
            target = self._to_float(row.get("target", ""), 0.0)

            if target > 0.0:
                # manual 5.10: above the target the content is C + AC, otherwise
                # C x MC (AC and MC are two forms of the same correction, never both)
                corrected[elem_name] = c_value + ac if c_value > target else c_value * mc
            else:
                corrected[elem_name] = (c_value * mc) + ac

        return corrected

    def _get_page7_master_rows(self) -> dict:
        """
        Build lookup:
            ELEMENT_NAME_UPPER -> Page 7 row
        """
        page7 = self.group_data.get("page_07_master", {})

        if not isinstance(page7, dict):
            return {}

        rows = page7.get("rows", [])

        if not isinstance(rows, list):
            return {}

        lookup = {}

        for row in rows:
            name = str(row.get("name", "")).strip()

            key = self._canonical_key(name)
            if key and key not in lookup:
                lookup[key] = row  # channel-skip pair: the first row serves the merged value

        return lookup

    # =========================================================================
    # Page 9: Purity Calculation
    # =========================================================================

    def apply_purity(self, concentrations: dict) -> dict:
        """
        Apply purity / balance calculation.

        Schema:
            AnalyticalGroup.page_09_purity

        Logic:
            calculation = "Y" enables purity calculation.

            mark:
                "+" = base element to calculate by balance
                "-" = impurity element to subtract from 100
                ""  = ignored

        Formula:
            C_base = 100 - sum(C_impurities)

        If calculation is N or setup is invalid, concentrations are returned unchanged.
        """
        purity = self.group_data.get("page_09_purity", {})

        if not isinstance(purity, dict):
            return dict(concentrations)

        calculation = str(purity.get("calculation", "N")).strip().upper()

        if calculation != "Y":
            return dict(concentrations)

        rows = purity.get("rows", [])

        if not isinstance(rows, list):
            return dict(concentrations)

        base_elements = []
        impurity_elements = []

        for row in rows:
            name = str(row.get("name", "")).strip()
            mark = str(row.get("mark", "")).strip()

            if not name:
                continue

            if mark == "+":
                base_elements.append(self._canonical_key(name))

            elif mark == "-":
                impurity_elements.append(self._canonical_key(name))

        base_elements = list(dict.fromkeys(base_elements))

        # Require exactly one base element.
        if len(base_elements) != 1:
            return dict(concentrations)

        base_name = base_elements[0]

        impurity_sum = 0.0

        # a channel skip lists one NAME on two rows: count it once
        impurity_elements = [
            key for key in dict.fromkeys(impurity_elements) if key != base_name
        ]

        for elem in impurity_elements:
            impurity_sum += self._get_canonical_value(
                concentrations,
                self._canonical_key(elem),
                0.0,
            )

        base_value = PURITY_TOTAL_PERCENT - impurity_sum

        corrected = dict(concentrations)

        # Preserve original key style if base already exists.
        base_existing_key = next(
            (
                key
                for key in corrected
                if self._canonical_key(key) == self._canonical_key(base_name)
            ),
            None,
        )

        if base_existing_key:
            corrected[base_existing_key] = base_value
        else:
            corrected[base_name] = base_value

        return corrected

    # =========================================================================
    # Formatting Helpers for Page 8
    # =========================================================================

    def get_display_order_rows(self) -> list:
        """
        Return Page 8 display rows.

        Job X can use this to decide final element order/format.

        If no Page 8 rows exist, returns [].
        """
        page8 = self.group_data.get("page_08_display", {})

        if not isinstance(page8, dict):
            return []

        rows = page8.get("rows", [])

        if not isinstance(rows, list):
            return []

        return rows

    def order_for_display(self, concentrations: dict) -> list:
        """
        Return ordered list of:
            [
                {
                    "name": element_name,
                    "value": concentration,
                    "formatted": text,
                    "order": order,
                    "fig": fig,
                    "deci": deci,
                    "magn": magn
                }
            ]

        Rule:
        - If any Page 8 ORDER > 0:
            show only ORDER > 0, sorted by ORDER.
        - If all ORDER values are 0 or Page 8 missing:
            show all concentrations in input order.
        """
        rows = self.get_display_order_rows()

        if not rows:
            return [
                {
                    "name": elem,
                    "value": value,
                    "formatted": self.format_value(value),
                    "order": 0,
                    "fig": 0,
                    "deci": 0,
                    "magn": 0,
                }
                for elem, value in concentrations.items()
            ]

        page8_lookup = {}

        for row in rows:
            name = str(row.get("name", "")).strip()

            if name:
                page8_lookup[self._key(name)] = row

        any_order = False

        for row in rows:
            order = self._to_int(row.get("order", 0), 0)

            if order > 0:
                any_order = True
                break

        output = []

        for elem, value in concentrations.items():
            row = page8_lookup.get(self._key(elem), {})

            order = self._to_int(row.get("order", 0), 0)
            fig = self._to_int(row.get("fig", 0), 0)
            deci = self._to_int(row.get("deci", 0), 0)
            magn = self._to_int(row.get("magn", 0), 0)

            if any_order and order <= 0:
                continue

            output.append({
                "name": elem,
                "value": value,
                "formatted": self.format_value(value, deci=deci, magn=magn, fig=fig),
                "order": order,
                "fig": fig,
                "deci": deci,
                "magn": magn,
            })

        if any_order:
            output.sort(key=lambda x: x["order"])

        return output

    @staticmethod
    def format_value(value, deci: int = 0, magn: int = 0, fig: int = 0) -> str:
        """Format a result using Page 8 (see core.analysis.display_format)."""
        from core.analysis.display_format import format_result

        return format_result(value, fig=fig, deci=deci, magn=magn)

    # =========================================================================
    # Shared Helpers
    # =========================================================================

    def _key(self, value) -> str:
        return str(value or "").strip().upper()

    @staticmethod
    def _strip_ar(value) -> str:
        """"MN#4" -> "MN": the merged channel-skip channel carries the NAME."""
        return str(value or "").split("#", 1)[0].strip()

    def _canonical_key(self, value) -> str:
        key = self._key(value)
        channels = self.group_data.get("page_03_channel", [])
        if isinstance(channels, list):
            for entry in channels:
                if not isinstance(entry, dict):
                    continue
                element = self._key(entry.get("ele"))
                name = self._key(entry.get("name"))
                if key and key in {element, name} and element:
                    return element
        return key

    def _get_canonical_value(self, data: dict, lookup_key: str, default: float = 0.0) -> float:
        for key, value in data.items():
            if self._canonical_key(key) == lookup_key:
                return self._to_float(value, default)
        return default

    def _to_float(self, value, default: float = 0.0) -> float:
        try:
            text = str(value).strip()

            if text == "":
                return default

            return float(text)

        except (TypeError, ValueError):
            return default

    def _to_int(self, value, default: int = 0) -> int:
        try:
            text = str(value).strip()

            if text == "":
                return default

            return int(float(text))

        except (TypeError, ValueError):
            return default

    def _find_existing_key(self, data: dict, lookup_key: str):
        for key in data.keys():
            if self._key(key) == lookup_key:
                return key

        return None

    def _get_value_case_insensitive(
        self,
        data: dict,
        lookup_key: str,
        default: float = 0.0
    ) -> float:
        existing_key = self._find_existing_key(data, lookup_key)

        if existing_key is None:
            return default

        return self._to_float(data.get(existing_key), default)
