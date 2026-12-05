import os
import unittest
from unittest.mock import Mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtWidgets import QAbstractItemView, QApplication

from core.analysis.correction_engine import CorrectionEngine
from ui.anainf import page_07_master
from ui.anainf.page_07_master import MasterCurvePage

_app = QApplication.instance() or QApplication([])


class FakeGroup:
    page_03_channel = [
        {"ar_no": 1, "itg": 1, "name": "FE", "ele": "FE"},
        {"ar_no": 3, "itg": 4, "name": "MN", "ele": "MN"},
        {"ar_no": 4, "itg": 4, "name": "MN", "ele": "MN"},
    ]
    page_07_master = {}


class FakeSession:
    def get(self, *_):
        return FakeGroup

    def close(self):
        pass


class MasterPageRowTests(unittest.TestCase):
    def setUp(self):
        self._orig = page_07_master.get_session
        page_07_master.get_session = lambda: FakeSession()
        FakeGroup.page_07_master = {}
        self.page = MasterCurvePage(Mock(), 1, "G")

    def tearDown(self):
        page_07_master.get_session = self._orig

    def test_rows_carry_the_saved_ar_numbers(self):
        self.assertEqual(
            [r["ar_no"] for r in self.page._rows_from_page3()], ["1", "3", "4"]
        )

    def test_saved_values_follow_ar_not_name(self):
        rows = self.page._rows_from_page3()
        saved = [
            {"ar_no": "3", "name": "MN", "target": "0.50000", "spl": "A"},
            {"ar_no": "4", "name": "MN", "target": "9.00000", "spl": "B"},
        ]
        merged = self.page._merge_page3_with_saved(rows, saved)
        self.assertEqual([r["target"] for r in merged[1:]], ["0.50000", "9.00000"])

    def test_reassigned_row_starts_clean(self):
        rows = self.page._rows_from_page3()
        saved = [{"ar_no": "1", "name": "CU", "target": "5.00000", "ac": "2.00000"}]
        merged = self.page._merge_page3_with_saved(rows, saved)
        self.assertEqual(merged[0]["target"], "0.00000")

    def test_shared_name_is_not_matched_by_name_alone(self):
        rows = self.page._rows_from_page3()
        saved = [{"name": "MN", "target": "7.00000"}]  # legacy row, no AR
        merged = self.page._merge_page3_with_saved(rows, saved)
        self.assertEqual(merged[1]["target"], "0.00000")

    def test_spl_is_one_character(self):
        self.page.table.item(0, self.page.COL_SPL).setText("AB")
        ok, message = self.page._validate_rows()
        self.assertFalse(ok)
        self.assertIn("SPL", message)

    def test_table_stays_editable(self):
        self.assertTrue(
            self.page.table.editTriggers() & QAbstractItemView.EditTrigger.DoubleClicked
        )

    def test_engine_uses_first_row_of_a_channel_skip_pair(self):
        engine = CorrectionEngine({"page_07_master": {"rows": [
            {"name": "MN", "ac": "1.0", "mc": "1.0"},
            {"name": "MN", "ac": "9.0", "mc": "1.0"},
        ]}})
        self.assertEqual(engine.apply_master({"MN": 2.0})["MN"], 3.0)


if __name__ == "__main__":
    unittest.main()
