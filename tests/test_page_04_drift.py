import os
import unittest
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtWidgets import QApplication, QTableWidget, QTableWidgetItem

from ui.anainf.page_04_drift import (
    DriftCorrectionPage,
    merge_drift_rows,
    number_is_valid,
)

_APP = QApplication.instance() or QApplication([])


def fresh(ar, itg, name, anchor=False):
    star = "*" if anchor else ""
    return {
        "ar_no": str(ar), "itg": str(itg), "name": name,
        "h_sample": star, "l_sample": star, "k_sample": star,
        "h_target": "0.00000", "l_target": "0.00000", "k_target": "0.00000",
        "alpha": "1.0000", "beta": "0.00000", "k_coeff": "1.0000",
    }


def saved(itg, name, **values):
    row = fresh(0, itg, name)
    row.update(values)
    return row


class MergeDriftRowsTests(unittest.TestCase):
    def test_entered_values_survive_a_rename(self):
        old = [saved(2, "C", ar_no="1", h_sample="A", h_target="0.50000"),
               saved(3, "SI", ar_no="2", alpha="1.2000")]
        new = [fresh(1, 2, "Carbon"), fresh(2, 3, "Si")]

        merged = merge_drift_rows(old, new)

        self.assertEqual([r["name"] for r in merged], ["Carbon", "Si"])
        self.assertEqual(merged[0]["h_sample"], "A")
        self.assertEqual(merged[0]["h_target"], "0.50000")
        self.assertEqual(merged[1]["alpha"], "1.2000")

    def test_row_whose_channel_changed_on_page_3_goes_back_to_defaults(self):
        old = [saved(2, "C", ar_no="1", h_sample="A")]

        merged = merge_drift_rows(old, [fresh(1, 9, "NI")])

        self.assertEqual(merged[0]["h_sample"], "")
        self.assertEqual(merged[0]["alpha"], "1.0000")
        self.assertTrue(merged[0]["reset"])

    def test_channels_with_the_same_itg_or_name_are_told_apart_by_ar(self):
        old = [saved(4, "MN", ar_no="1", h_sample="X"),
               saved(4, "MN", ar_no="2", h_sample="Y")]
        new = [fresh(1, 4, "MN"), fresh(2, 4, "MN")]

        merged = merge_drift_rows(old, new)

        self.assertEqual([r["h_sample"] for r in merged], ["X", "Y"])

    def test_new_channel_gets_defaults_and_removed_channel_is_dropped(self):
        old = [saved(2, "C", ar_no="1", h_sample="A"), saved(3, "SI", ar_no="2", h_sample="B")]
        new = [fresh(1, 2, "C")]

        merged = merge_drift_rows(old, new)

        self.assertEqual(len(merged), 1)
        self.assertEqual(merged[0]["h_sample"], "A")

    def test_rows_saved_without_ar_are_matched_by_name_in_order(self):
        legacy = [saved(4, "MN", h_sample="X"), saved(4, "MN", h_sample="Y")]
        for row in legacy:
            row.pop("ar_no")

        merged = merge_drift_rows(legacy, [fresh(1, 4, "MN"), fresh(2, 4, "MN")])

        self.assertEqual([r["h_sample"] for r in merged], ["X", "Y"])

    def test_internal_standard_row_is_forced_to_the_manual_values(self):
        old = [saved(1, "FE", ar_no="1", h_sample="A", alpha="2.0000")]

        merged = merge_drift_rows(old, [fresh(1, 1, "FE", anchor=True)])

        self.assertEqual(merged[0]["h_sample"], "*")
        self.assertEqual(merged[0]["alpha"], "1.0000")

    def test_star_is_cleared_when_channel_is_no_longer_internal_standard(self):
        old = [saved(1, "FE", ar_no="1", h_sample="*", l_sample="*", k_sample="*")]

        merged = merge_drift_rows(old, [fresh(1, 1, "FE")])

        self.assertEqual(
            [merged[0]["h_sample"], merged[0]["l_sample"], merged[0]["k_sample"]],
            ["", "", ""],
        )

    def test_without_page_3_rows_saved_rows_are_kept(self):
        old = [saved(2, "C", ar_no="1", h_sample="A")]

        self.assertEqual(merge_drift_rows(old, [])[0]["h_sample"], "A")


class NumberCheckTests(unittest.TestCase):
    def test_number_is_valid(self):
        for good in ("", "  ", "0", "1.5", "-0.25", "1e-3"):
            self.assertTrue(number_is_valid(good), good)
        for bad in ("abc", "1,5", "nan", "inf", "1.2.3"):
            self.assertFalse(number_is_valid(bad), bad)

    def _page_with_table(self, values):
        page = DriftCorrectionPage.__new__(DriftCorrectionPage)
        page.table = QTableWidget(len(values), len(DriftCorrectionPage.HEADERS))
        for row, cells in enumerate(values):
            for col, text in cells.items():
                page.table.setItem(row, col, QTableWidgetItem(text))
        return page

    def test_invalid_cells_are_reported_by_ar_no_and_column(self):
        P = DriftCorrectionPage
        page = self._page_with_table([
            {P.COL_AR: "1", P.COL_ALPHA: "1.0000"},
            {P.COL_AR: "2", P.COL_H_TARGET: "abc", P.COL_K_COEFF: "x"},
        ])

        self.assertEqual(
            page._invalid_number_cells(),
            [("2", "H Target"), ("2", "k")],
        )

    def test_save_is_blocked_with_a_warning_for_a_bad_number(self):
        P = DriftCorrectionPage
        page = self._page_with_table([{P.COL_AR: "1", P.COL_BETA: "oops"}])
        shown = []
        page._show_msg = lambda *args: shown.append(args)
        page._save = lambda: shown.append("saved")

        page._on_ok()

        self.assertEqual(len(shown), 1)
        self.assertNotEqual(shown[0], "saved")
        self.assertIn("AR-No. 1: β", shown[0][1])


if __name__ == "__main__":
    unittest.main()


class InternalStandardRowLockTests(unittest.TestCase):
    def test_internal_standard_row_cells_are_read_only(self):
        import os
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PyQt6.QtCore import Qt
        from PyQt6.QtWidgets import QApplication
        from unittest.mock import Mock, patch
        from ui.anainf.page_04_drift import DriftCorrectionPage

        QApplication.instance() or QApplication([])
        with patch.object(DriftCorrectionPage, "_load", lambda self: None), \
                patch.object(DriftCorrectionPage, "_rows_from_page3", lambda self: []):
            page = DriftCorrectionPage(Mock(), 1, "G")
        base = {"h_target": "", "l_target": "", "k_target": "", "alpha": "", "beta": "", "k_coeff": ""}
        page._populate_table([
            {**base, "ar_no": "1", "name": "FE", "h_sample": "*", "l_sample": "*", "k_sample": "*"},
            {**base, "ar_no": "2", "name": "MN", "h_sample": "", "l_sample": "", "k_sample": ""},
        ])
        editable = Qt.ItemFlag.ItemIsEditable
        self.assertFalse(page.table.item(0, page.COL_H).flags() & editable)
        self.assertFalse(page.table.item(0, page.COL_ALPHA).flags() & editable)
        self.assertTrue(page.table.item(1, page.COL_H).flags() & editable)


class SaveBeforeJobTests(unittest.TestCase):
    def test_opening_a_job_saves_page_4_first_and_stops_on_bad_numbers(self):
        from ui.anainf.page_04_drift import DriftCorrectionPage

        page = DriftCorrectionPage.__new__(DriftCorrectionPage)
        calls = []
        page._validate = lambda: True
        page._save = lambda: calls.append("save")
        self.assertTrue(DriftCorrectionPage._save_before_job(page))
        self.assertEqual(calls, ["save"])

        page._validate = lambda: False
        self.assertFalse(DriftCorrectionPage._save_before_job(page))
        self.assertEqual(calls, ["save"])


class SavedArNumberTests(unittest.TestCase):
    def test_page_4_rows_use_the_ar_number_saved_on_page_3(self):
        import os
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from unittest.mock import Mock, patch
        from ui.anainf.page_04_drift import DriftCorrectionPage

        QApplication.instance() or QApplication([])
        with patch.object(DriftCorrectionPage, "_load", lambda self: None):
            page = DriftCorrectionPage(Mock(), 1, "G")
        group = Mock(page_03_channel=[
            {"ar_no": 1, "itg": "1", "ele": "FE", "name": "Fe", "ise_ref": 0},
            {"ar_no": 4, "itg": "5", "ele": "C", "name": "C", "ise_ref": 0},
        ])
        session = Mock()
        session.get.return_value = group

        with patch("ui.anainf.page_04_drift.get_session", return_value=session):
            rows = page._rows_from_page3()

        self.assertEqual([r["ar_no"] for r in rows], ["1", "4"])
