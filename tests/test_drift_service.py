import unittest

from core.analysis.drift_service import (
    DEFAULT_DRIFT_ROW,
    calculate_alpha_beta,
    calculate_k,
    file_target_values,
    file_target_values_by_ar,
    normalize_drift_row,
    recalibrate_one_point,
    recalibrate_two_point,
    rows_matching_sample,
    target_fill_state,
)


class DriftServiceTests(unittest.TestCase):
    def test_default_row_matches_manual_initial_state(self):
        row = normalize_drift_row({"name": "Fe"})

        self.assertEqual(row["name"], "Fe")
        self.assertEqual(row["h_sample"], "")
        self.assertEqual(row["l_sample"], "")
        self.assertEqual(row["k_sample"], "")
        self.assertEqual(row["h_target"], DEFAULT_DRIFT_ROW["h_target"])
        self.assertEqual(row["l_target"], "0.00000")
        self.assertEqual(row["k_target"], "0.00000")
        self.assertEqual(row["alpha"], "1.0000")
        self.assertEqual(row["beta"], "0.00000")
        self.assertEqual(row["k_coeff"], "1.0000")

    def test_file_target_values_updates_only_matching_h_l_k_roles(self):
        rows = [
            {"name": "Fe", "h_sample": "HIGH", "l_sample": "LOW", "k_sample": "CHECK"},
            {"name": "C", "h_sample": "HIGH", "l_sample": "*", "k_sample": ""},
        ]

        updated = file_target_values(rows, "high", {"Fe": 0.75, "C": 0.25})

        self.assertEqual(updated, 2)
        self.assertEqual(rows[0]["h_target"], "0.75000")
        self.assertEqual(rows[1]["h_target"], "0.25000")
        self.assertNotIn("l_target", rows[0])

    def test_alpha_beta_follow_two_point_formula(self):
        alpha, beta = calculate_alpha_beta(
            h_target=0.9,
            l_target=0.3,
            h_intensity=0.8,
            l_intensity=0.2,
        )

        self.assertAlmostEqual(alpha, 1.0)
        self.assertAlmostEqual(beta, 0.1)

    def test_alpha_beta_reject_equal_measurements(self):
        with self.assertRaises(ValueError):
            calculate_alpha_beta(0.9, 0.3, 0.5, 0.5)

    def test_k_follows_one_point_formula(self):
        self.assertAlmostEqual(calculate_k(0.8, 0.5, 1.0, 0.1), 1.3333333333)

    def test_k_rejects_zero_corrected_intensity(self):
        with self.assertRaises(ValueError):
            calculate_k(0.8, 0.0, 1.0, 0.0)


class DriftTargetFilingByArTests(unittest.TestCase):
    def _rows(self):
        base = {"h_sample": "", "l_sample": "", "k_sample": "",
                "h_target": "0.00000", "l_target": "0.00000", "k_target": "0.00000"}
        return [
            {**base, "ar_no": "1", "name": "FE", "h_sample": "*", "l_sample": "*", "k_sample": "*"},
            {**base, "ar_no": "2", "name": "MN", "h_sample": "A"},
            {**base, "ar_no": "3", "name": "MN", "h_sample": "A"},
            {**base, "ar_no": "4", "name": "C", "l_sample": "A"},
        ]

    def test_channels_sharing_a_name_each_get_their_own_value(self):
        rows = self._rows()

        updated = file_target_values_by_ar(rows, "a", {2: 10.0, 3: 20.0, 4: 30.0})

        self.assertEqual(updated, 3)
        self.assertEqual(rows[1]["h_target"], "10.00000")
        self.assertEqual(rows[2]["h_target"], "20.00000")
        self.assertEqual(rows[3]["l_target"], "30.00000")
        self.assertEqual(rows[3]["h_target"], "0.00000")

    def test_star_rows_and_other_samples_are_not_touched(self):
        rows = self._rows()

        self.assertEqual(file_target_values_by_ar(rows, "B", {1: 5.0, 2: 6.0}), 0)
        self.assertEqual(file_target_values_by_ar(rows, "*", {1: 5.0}), 0)
        self.assertEqual(rows[0]["h_target"], "0.00000")

    def test_rows_matching_sample(self):
        rows = self._rows()

        self.assertEqual([r["ar_no"] for r in rows_matching_sample(rows, "A")], ["2", "3", "4"])
        self.assertEqual(rows_matching_sample(rows, ""), [])

    def test_target_fill_state_follows_manual_colours(self):
        row = {"h_sample": "A", "l_sample": "B", "k_sample": "C",
               "h_target": "0.00000", "l_target": "0.00000", "k_target": "0.00000"}
        self.assertEqual(target_fill_state(row), "")

        row["h_target"] = "12.00000"
        self.assertEqual(target_fill_state(row), "")
        row["l_target"] = "8.00000"
        self.assertEqual(target_fill_state(row), "blue")
        row["k_target"] = "10.00000"
        self.assertEqual(target_fill_state(row), "red")

    def test_internal_standard_row_has_no_colour(self):
        row = {"h_sample": "*", "l_sample": "*", "k_sample": "*",
               "h_target": "1", "l_target": "1", "k_target": "1"}
        self.assertEqual(target_fill_state(row), "")


class TwoPointRecalibrationTests(unittest.TestCase):
    def _row(self, ar, name, h="A", l="B", h_target="10", l_target="2", **extra):
        row = {"ar_no": str(ar), "name": name, "h_sample": h, "l_sample": l,
               "h_target": h_target, "l_target": l_target,
               "alpha": "1.0000", "beta": "0.00000", "k_coeff": "1.2345"}
        row.update(extra)
        return row

    def test_alpha_beta_follow_the_manual_formula_and_k_becomes_one(self):
        rows = [self._row(2, "C")]

        result = recalibrate_two_point(rows, {"A": {2: 8.0}, "B": {2: 4.0}})

        # alpha = (10 - 2) / (8 - 4) = 2, beta = 10 - 2 * 8 = -6
        self.assertEqual(result["updated"], 1)
        self.assertEqual(rows[0]["alpha"], "2.0000")
        self.assertEqual(rows[0]["beta"], "-6.00000")
        self.assertEqual(rows[0]["k_coeff"], "1.0000")

    def test_channels_sharing_a_name_use_their_own_intensities(self):
        rows = [self._row(4, "MN"), self._row(5, "MN")]

        recalibrate_two_point(rows, {"A": {4: 8.0, 5: 6.0}, "B": {4: 4.0, 5: 2.0}})

        self.assertEqual(rows[0]["alpha"], "2.0000")
        self.assertEqual(rows[1]["alpha"], "2.0000")
        self.assertEqual(rows[0]["beta"], "-6.00000")
        self.assertEqual(rows[1]["beta"], "-2.00000")

    def test_unfinished_rows_keep_previous_values_and_report_why(self):
        rows = [
            self._row(1, "FE", h="*", l="*"),
            self._row(2, "C", h="A", l="X"),
            self._row(3, "SI", h_target="0.00000"),
            self._row(4, "MN"),
            self._row(5, "P"),
        ]
        samples = {"A": {3: 8.0, 4: 5.0, 5: 3.0}, "B": {3: 4.0, 4: 5.0}}

        result = recalibrate_two_point(rows, samples)

        self.assertEqual(result["updated"], 0)
        self.assertEqual(result["skipped"], {
            "not_registered": 1, "not_measured": 1, "targets_not_filed": 1,
            "equal_intensities": 1, "no_value": 1,
        })
        for row in rows:
            self.assertEqual(row["alpha"], "1.0000")
            self.assertEqual(row["k_coeff"], "1.2345")


class OnePointRecalibrationTests(unittest.TestCase):
    def _row(self, ar, name, k="K1", k_target="12", alpha="2.0000", beta="-1.00000", **extra):
        row = {"ar_no": str(ar), "name": name, "k_sample": k, "k_target": k_target,
               "alpha": alpha, "beta": beta, "k_coeff": "1.0000"}
        row.update(extra)
        return row

    def test_k_follows_the_manual_formula_and_keeps_alpha_and_beta(self):
        rows = [self._row(2, "C")]

        result = recalibrate_one_point(rows, {"K1": {2: 4.0}})

        # k = 12 / (2 * 4 - 1) = 12 / 7
        self.assertEqual(result["updated"], 1)
        self.assertEqual(rows[0]["k_coeff"], f"{12 / 7:.4f}")
        self.assertEqual(rows[0]["alpha"], "2.0000")
        self.assertEqual(rows[0]["beta"], "-1.00000")

    def test_channels_sharing_a_name_use_their_own_intensities(self):
        rows = [self._row(4, "MN", alpha="1.0000", beta="0.00000"),
                self._row(5, "MN", alpha="1.0000", beta="0.00000")]

        recalibrate_one_point(rows, {"K1": {4: 6.0, 5: 3.0}})

        self.assertEqual(rows[0]["k_coeff"], "2.0000")
        self.assertEqual(rows[1]["k_coeff"], "4.0000")

    def test_unfinished_rows_keep_k_and_report_why(self):
        rows = [
            self._row(1, "FE", k="*"),
            self._row(2, "C", k="X"),
            self._row(3, "SI", k_target="0.00000"),
            self._row(4, "MN", alpha="1.0000", beta="-5.00000"),
            self._row(5, "P"),
        ]

        result = recalibrate_one_point(rows, {"K1": {3: 4.0, 4: 5.0}})

        self.assertEqual(result["updated"], 0)
        self.assertEqual(result["skipped"], {
            "not_registered": 1, "not_measured": 1, "targets_not_filed": 1,
            "corrected_zero": 1, "no_value": 1,
        })
        self.assertTrue(all(r["k_coeff"] == "1.0000" for r in rows))


if __name__ == "__main__":
    unittest.main()
