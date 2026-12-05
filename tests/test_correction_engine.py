import unittest

from core.analysis.correction_engine import CorrectionEngine


class CorrectionEngineTests(unittest.TestCase):
    def test_full_pipeline_applies_each_registered_stage(self):
        group_data = {
            "page_04_drift": {
                "rows": [{"name": "Fe", "alpha": "2", "beta": "1", "k_coeff": "0.5"}]
            },
            "page_05_wc": {
                "coefficients": [{"element": "Fe", "a": "0", "b": "0", "c": "2", "d": "0"}]
            },
            "page_06_matrix": {
                "corrections": [
                    {"target_name": "Fe", "interfering_name": "C", "type": "L", "coeff": "1"},
                    {"target_name": "Fe", "interfering_name": "Si", "type": "D", "coeff": "0.1"},
                ]
            },
            "page_07_master": {
                "rows": [{"name": "Fe", "mc": "2", "ac": "1"}]
            },
            "page_09_purity": {
                "calculation": "Y",
                "rows": [{"name": "Fe", "mark": "+"}, {"name": "C", "mark": "-"}],
            },
        }

        result = CorrectionEngine(group_data).apply_all({"Fe": 3, "C": 2, "Si": 1})

        # Fe: drift 3 -> 3.5, WC -> 7, matrix -> 9.9, master -> 20.8,
        # then purity balance replaces Fe with 100 - C.
        self.assertAlmostEqual(result["Fe"], 98.0)
        self.assertEqual(result["C"], 2)
        self.assertEqual(result["Si"], 1)

    def test_display_order_uses_page_eight_when_orders_are_configured(self):
        engine = CorrectionEngine(
            {
                "page_08_display": {
                    "rows": [
                        {"name": "Si", "order": 2, "deci": 2, "magn": 0},
                        {"name": "Fe", "order": 1, "deci": 1, "magn": 0},
                    ]
                }
            }
        )

        ordered = engine.order_for_display({"Fe": 12.34, "Si": 5.678})

        self.assertEqual([row["name"] for row in ordered], ["Fe", "Si"])
        self.assertEqual([row["formatted"] for row in ordered], ["12.3", "5.68"])

    def test_normalized_matrix_rows_override_matching_legacy_rows(self):
        engine = CorrectionEngine(
            {
                "page_06_matrix": {
                    "corrections": [
                        {"target_name": "Fe", "interfering_name": "C", "type": "L", "coeff": 1.0},
                    ]
                },
                "page_06_active_corrections": [
                    {"target_element_key": "FE", "interfering_element_key": "C", "correction_type": "L", "coefficient": 2.0},
                ],
            }
        )

        self.assertEqual(engine.apply_matrix({"Fe": 10.0, "C": 3.0})["Fe"], 16.0)

    def test_normalized_rows_suppress_matching_legacy_rows_and_keep_other_legacy_rows(self):
        engine = CorrectionEngine(
            {
                "page_06_matrix": {
                    "corrections": [
                        {"target_name": "Fe", "interfering_name": "C", "type": "L", "coeff": 1.0},
                        {"target_name": "Fe", "interfering_name": "Si", "type": "D", "coeff": 0.1},
                    ]
                },
                "page_06_active_corrections": [
                    {"target_element_key": "FE", "interfering_element_key": "C", "correction_type": "L", "coefficient": 2.0},
                ],
            }
        )

        result = engine.apply_matrix({"Fe": 10.0, "C": 3.0, "Si": 1.0})
        self.assertAlmostEqual(result["Fe"], 10.0 * 1.1 + 6.0)  # manual 5.9

    def test_multiple_normalized_rows_follow_manual_equation_using_original_values(self):
        engine = CorrectionEngine(
            {
                "page_06_active_corrections": [
                    {"target_element_key": "FE", "interfering_element_key": "C", "correction_type": "L", "coefficient": 1.0},
                    {"target_element_key": "FE", "interfering_element_key": "SI", "correction_type": "D", "coefficient": 0.1},
                ]
            }
        )

        self.assertAlmostEqual(
            engine.apply_matrix({"Fe": 10.0, "C": 2.0, "Si": 3.0})["Fe"],
            10.0 * 1.3 + 2.0,  # C = C0 (1 + d Cj) + l Cj
        )

    def test_channel_skip_rows_apply_to_the_merged_name_once(self):
        engine = CorrectionEngine(
            {
                "page_06_matrix": {
                    "corrections": [
                        {"target_element": "MN#4", "interfering_element": "C", "type": "L", "coeff": 1.0},
                        {"target_element": "MN#5", "interfering_element": "C", "type": "L", "coeff": 5.0},
                    ]
                },
            }
        )
        self.assertEqual(engine.apply_matrix({"MN": 10.0, "C": 2.0})["MN"], 12.0)

    def test_retired_normalized_key_suppresses_matching_legacy_row(self):
        engine = CorrectionEngine(
            {
                "page_06_matrix": {
                    "corrections": [
                        {"target_name": "Fe", "interfering_name": "C", "type": "L", "coeff": 1.0},
                    ]
                },
                "page_06_active_corrections": [],
                "page_06_authoritative_keys": [["FE", "C", "L"]],
            }
        )

        self.assertEqual(engine.apply_matrix({"Fe": 10.0, "C": 3.0})["Fe"], 10.0)

    def test_matrix_uses_page3_ele_when_runtime_uses_display_name(self):
        engine = CorrectionEngine(
            {
                "page_03_channel": [
                    {"name": "Iron", "ele": "FE"},
                    {"name": "Carbon", "ele": "C"},
                ],
                "page_06_active_corrections": [
                    {"target_element_key": "FE", "interfering_element_key": "C", "correction_type": "L", "coefficient": 2.0},
                ],
            }
        )

        self.assertEqual(engine.apply_matrix({"Iron": 10.0, "Carbon": 3.0})["Iron"], 16.0)

    def test_inactive_matrix_candidate_does_not_suppress_legacy_correction(self):
        engine = CorrectionEngine(
            {
                "page_06_matrix": {
                    "corrections": [
                        {"target_element": "FE", "interfering_element": "C", "type": "L", "coeff": 1.0},
                    ]
                },
                "page_06_active_corrections": [],
                "page_06_authoritative_keys": [],
            }
        )

        self.assertEqual(engine.apply_matrix({"FE": 10.0, "C": 3.0})["FE"], 13.0)

    def test_legacy_display_name_is_canonicalized_for_target_grouping(self):
        engine = CorrectionEngine(
            {
                "page_03_channel": [
                    {"name": "Iron", "ele": "FE"},
                    {"name": "Carbon", "ele": "C"},
                ],
                "page_06_matrix": {
                    "corrections": [
                        {"target_name": "Iron", "interfering_name": "Carbon", "type": "L", "coeff": 2.0},
                    ]
                },
            }
        )

        self.assertEqual(engine.apply_matrix({"Iron": 10.0, "Carbon": 3.0})["Iron"], 16.0)

    def test_master_and_purity_use_page3_display_names_with_canonical_runtime_keys(self):
        engine = CorrectionEngine(
            {
                "page_03_channel": [
                    {"name": "Iron", "ele": "FE"},
                    {"name": "Carbon", "ele": "C"},
                ],
                "page_07_master": {
                    "rows": [{"name": "Iron", "ac": 1.0, "mc": 2.0}]
                },
                "page_09_purity": {
                    "calculation": "Y",
                    "rows": [
                        {"name": "Iron", "mark": "+"},
                        {"name": "Carbon", "mark": "-"},
                    ],
                },
            }
        )

        result = engine.apply_all({"Iron": 10.0, "Carbon": 2.0})
        self.assertEqual(result["Iron"], 98.0)


if __name__ == "__main__":
    unittest.main()


class ChannelPipelineTests(unittest.TestCase):
    def group(self):
        return {
            "page_03_channel": [
                {"ar_no": 1, "itg": "1", "ele": "FE", "name": "Fe"},
                {"ar_no": 2, "itg": "5", "ele": "MN1", "name": "Mn"},
                {"ar_no": 3, "itg": "6", "ele": "MN2", "name": "Mn"},
                {"ar_no": 4, "itg": "7", "ele": "C", "name": "C"},
            ],
            "page_04_drift": {"rows": [
                {"ar_no": "2", "itg": "5", "name": "Mn", "alpha": "2", "beta": "0", "k_coeff": "1"},
                {"ar_no": "3", "itg": "6", "name": "Mn", "alpha": "3", "beta": "0", "k_coeff": "1"},
            ]},
            "page_05_wc": {"coefficients": [
                {"ar_no": "2", "itg": "5", "name": "Mn", "a": 0, "b": 0, "c": 1, "d": 0,
                 "skip": "+", "point": "10"},
                {"ar_no": "3", "itg": "6", "name": "Mn", "a": 0, "b": 0, "c": 0.1, "d": 0,
                 "skip": "", "point": "0"},
                {"ar_no": "4", "itg": "7", "name": "C", "a": 0, "b": 0, "c": 2, "d": 1},
            ]},
        }

    def test_two_channels_with_one_name_get_their_own_drift(self):
        engine = CorrectionEngine(self.group())

        drifted = engine.apply_drift_by_channel({"AR:2": 4, "AR:3": 4})

        self.assertEqual(drifted, {"AR:2": 8.0, "AR:3": 12.0})

    def test_channel_skip_uses_low_curve_up_to_the_point_and_high_curve_above(self):
        engine = CorrectionEngine(self.group())

        low = engine.apply_all_by_channel({"AR:1": 1, "AR:2": 2, "AR:3": 2, "AR:4": 3})
        high = engine.apply_all_by_channel({"AR:1": 1, "AR:2": 8, "AR:3": 8, "AR:4": 3})

        # AR 2: 2*2 = 4 content on the low curve (4 <= POINT 10) -> 4
        self.assertAlmostEqual(low["Mn"], 4.0)
        # AR 2: 16 content > POINT -> high curve of AR 3: 8*3*0.1 = 2.4
        self.assertAlmostEqual(high["Mn"], 2.4)
        self.assertAlmostEqual(low["C"], 7.0)
        self.assertEqual(len([k for k in low if k == "Mn"]), 1)

    def test_regression_curve_is_used_per_channel_key(self):
        group = self.group()
        group["page_05_active_coefficients"] = {
            "MN#2": {"a": 0, "b": 0, "c": 5, "d": 0},
            "MN#3": {"a": 0, "b": 0, "c": 7, "d": 0},
        }

        contents = CorrectionEngine(group).apply_working_curve_by_channel(
            {"AR:2": 1.0, "AR:3": 1.0}
        )

        self.assertEqual(contents, {"AR:2": 5.0, "AR:3": 7.0})

    def test_stale_page_row_for_another_itg_is_ignored(self):
        group = self.group()
        group["page_04_drift"]["rows"][0]["itg"] = "99"

        drifted = CorrectionEngine(group).apply_drift_by_channel({"AR:2": 4})

        self.assertEqual(drifted["AR:2"], 4.0)

    def test_rows_saved_without_ar_are_matched_by_name_in_order(self):
        group = self.group()
        for row in group["page_04_drift"]["rows"]:
            row.pop("ar_no")
            row.pop("itg")

        drifted = CorrectionEngine(group).apply_drift_by_channel({"AR:2": 1, "AR:3": 1})

        self.assertEqual(drifted, {"AR:2": 2.0, "AR:3": 3.0})
