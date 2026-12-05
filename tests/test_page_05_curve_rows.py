import os
import unittest
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QApplication

from ui.anainf.page_05_working_curve import (
    WorkingCurvePage,
    merge_curve_rows,
    skip_rule_problems,
)


def fresh(ar, itg, name, internal=False):
    return {
        "ar_no": str(ar), "itg": str(itg), "name": name, "element": name, "ele": name,
        "key": name, "internal": internal, "a": "0.00000000", "b": "0.00000000",
        "c": "1.00000000", "d": "0.00000000",
        "yn": "I" if internal else "Y", "norm": "I" if internal else "Y",
        "skip": "", "point": "0.00000",
    }


def saved(itg, name, c, **extra):
    return {"itg": str(itg), "name": name, "element": name, "a": 0.0, "b": 0.0,
            "c": c, "d": 0.0, "yn": "Y", "norm": "Y", "skip": "", "point": 0.0, **extra}


class MergeCurveRowsTests(unittest.TestCase):
    def test_channels_sharing_a_name_keep_their_own_coefficients(self):
        rows = merge_curve_rows(
            [saved(5, "MN", 0.5, ar_no="1", skip="+", point=0.8),
             saved(6, "MN", 2.0, ar_no="2")],
            [fresh(1, 5, "MN"), fresh(2, 6, "MN")],
        )

        self.assertEqual([r["c"] for r in rows], [0.5, 2.0])
        self.assertEqual(rows[0]["skip"], "+")
        self.assertEqual(rows[1]["skip"], "")

    def test_channel_skip_with_one_wavelength_repeats_the_itg(self):
        # Manual 5.5 note 2: the same ITG twice, told apart by AR number.
        rows = merge_curve_rows(
            [saved(5, "CR", 0.5, ar_no="3"), saved(5, "CR", 2.0, ar_no="4")],
            [fresh(3, 5, "CR"), fresh(4, 5, "CR")],
        )

        self.assertEqual([r["c"] for r in rows], [0.5, 2.0])

    def test_row_whose_channel_changed_on_page_3_is_reset_not_reused(self):
        rows = merge_curve_rows(
            [saved(3, "C", 0.1, ar_no="2")],
            [fresh(2, 9, "CU")],
        )

        self.assertEqual(rows[0]["c"], "1.00000000")
        self.assertTrue(rows[0]["reset"])

    def test_rows_saved_without_ar_are_matched_by_name_in_order(self):
        old = [{"name": "MN", "c": 0.5}, {"name": "MN", "c": 2.0}]
        rows = merge_curve_rows(old, [fresh(1, 5, "MN"), fresh(2, 6, "MN")])

        self.assertEqual([r["c"] for r in rows], [0.5, 2.0])

    def test_internal_standard_row_is_fixed_whatever_was_saved(self):
        rows = merge_curve_rows(
            [saved(1, "FE", 9.0, ar_no="1", yn="N")], [fresh(1, 1, "FE", True)]
        )

        self.assertEqual(rows[0]["c"], "1.00000000")
        self.assertEqual(rows[0]["yn"], "I")

    def test_old_skip_point_stored_in_skip_moves_to_point(self):
        rows = merge_curve_rows(
            [{"ar_no": "1", "itg": "5", "name": "CR", "skip": "0.5"}], [fresh(1, 5, "CR")]
        )

        self.assertEqual(rows[0]["point"], "0.5")
        self.assertEqual(rows[0]["skip"], "")


class SkipRuleTests(unittest.TestCase):
    def row(self, ar, name, yn="Y", skip="", point="0.8"):
        return {"ar_no": ar, "name": name, "yn": yn, "skip": skip, "point": point}

    def test_valid_pair_has_no_problem(self):
        rows = [self.row(1, "CR", skip="+"), self.row(2, "cr")]
        self.assertEqual(skip_rule_problems(rows), [])

    def test_plus_row_needs_the_same_name_next(self):
        rows = [self.row(1, "CR", skip="+"), self.row(2, "NI")]
        self.assertIn("same name", skip_rule_problems(rows)[0])
        self.assertIn("same name", skip_rule_problems([self.row(1, "CR", skip="+")])[0])

    def test_plus_row_needs_a_point(self):
        rows = [self.row(1, "CR", skip="+", point="0"), self.row(2, "CR")]
        self.assertTrue(any("POINT" in p for p in skip_rule_problems(rows)))

    def test_both_rows_must_be_y(self):
        rows = [self.row(1, "CR", yn="N", skip="+"), self.row(2, "CR")]
        self.assertTrue(any("Y/N to Y" in p for p in skip_rule_problems(rows)))

    def test_only_the_low_row_carries_plus(self):
        rows = [self.row(1, "CR", skip="+"), self.row(2, "CR", skip="+")]
        self.assertTrue(any("only the low-content" in p for p in skip_rule_problems(rows)))


class PageBehaviourTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def make_page(self, rows):
        with patch.object(WorkingCurvePage, "_load", lambda self: None):
            page = WorkingCurvePage(Mock(), 1, "G")
        page._populate_table(rows)
        return page

    def test_internal_standard_row_cells_are_read_only_and_collect_keeps_itg(self):
        page = self.make_page([fresh(1, 1, "FE", True), fresh(2, 5, "MN"), fresh(3, 6, "MN")])
        editable = Qt.ItemFlag.ItemIsEditable

        self.assertFalse(page.table.item(0, page.COL_C).flags() & editable)
        self.assertTrue(page.table.item(1, page.COL_C).flags() & editable)

        page.table.item(1, page.COL_C).setText("0.5")
        page.table.item(2, page.COL_C).setText("2")
        saved_rows = page._collect()["coefficients"]

        self.assertEqual([r["itg"] for r in saved_rows], ["1", "5", "6"])
        self.assertEqual([r["c"] for r in saved_rows], [1.0, 0.5, 2.0])

    def test_validate_reports_bad_numbers_and_skip_mistakes(self):
        page = self.make_page([fresh(1, 5, "CR"), fresh(2, 6, "NI")])
        page._show_msg = Mock()
        page.table.item(0, page.COL_SKIP).setText("+")
        page.table.item(1, page.COL_A).setText("abc")

        self.assertFalse(page._validate())
        text = page._show_msg.call_args.args[1]
        self.assertIn("AR-No. 2: a must be a number.", text)
        self.assertIn("same name", text)

    def test_each_channel_is_synced_to_the_regression_store_under_its_own_key(self):
        rows = [fresh(1, 5, "MN"), fresh(2, 6, "MN"), fresh(3, 7, "CU")]
        rows[0]["key"], rows[1]["key"] = "MN#1", "MN#2"
        page = self.make_page(rows)
        session = Mock()
        session.get.return_value = Mock(page_05_wc={})
        with patch("ui.anainf.page_05_working_curve.get_session", return_value=session), \
                patch("ui.anainf.page_05_working_curve.update_active_curve_coefficients") as sync:
            page._save()

        synced = [call.args[2] for call in sync.call_args_list]
        self.assertEqual(synced, ["MN#1", "MN#2", "CU"])


if __name__ == "__main__":
    unittest.main()


class ActivatedCurveTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def make_page(self, rows):
        with patch.object(WorkingCurvePage, "_load", lambda self: None):
            page = WorkingCurvePage(Mock(), 1, "G")
        page._populate_table(rows)
        page._show_msg = Mock()
        return page

    def test_table_starts_with_the_ar_number_as_the_manual_shows(self):
        page = self.make_page([fresh(1, 1, "FE", True), fresh(2, 5, "MN")])

        self.assertEqual(page.HEADERS[:2], ["AR-No.", "NAME"])
        self.assertEqual(page.table.item(1, page.COL_AR).text(), "2")

    def test_activated_curve_fills_the_row_of_a_unique_name(self):
        page = self.make_page([fresh(1, 5, "MN"), fresh(2, 7, "CU")])

        page._show_activated_curve("CU", (0.0, 0.5, 2.0, -1.0))

        self.assertEqual(page.table.item(1, page.COL_C).text(), "2.00000000")
        self.assertEqual(page.table.item(1, page.COL_D).text(), "-1.00000000")
        self.assertEqual(page.table.item(0, page.COL_C).text(), "1.00000000")

    def test_activated_curve_goes_to_its_own_row_of_a_channel_skip(self):
        rows = [fresh(1, 5, "MN"), fresh(2, 6, "MN")]
        rows[0]["key"], rows[1]["key"] = "MN#1", "MN#2"
        page = self.make_page(rows)

        page._show_activated_curve("MN#2", (0.0, 0.0, 9.0, 0.0))

        self.assertEqual(page.table.item(0, page.COL_C).text(), "1.00000000")
        self.assertEqual(page.table.item(1, page.COL_C).text(), "9.00000000")
