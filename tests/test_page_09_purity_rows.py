import os
import unittest
from unittest.mock import Mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtWidgets import QAbstractItemView, QApplication

from core.analysis.correction_engine import CorrectionEngine
from ui.anainf import page_09_purity
from ui.anainf.page_09_purity import PurityCalculationPage

_app = QApplication.instance() or QApplication([])


class FakeGroup:
    page_03_channel = [
        {"ar_no": 1, "itg": 1, "name": "FE", "ele": "FE"},
        {"ar_no": 3, "itg": 4, "name": "MN", "ele": "MN"},
        {"ar_no": 4, "itg": 4, "name": "MN", "ele": "MN"},
        {"ar_no": 6, "itg": 6, "name": "C", "ele": "C"},
    ]
    page_09_purity = {}


class FakeSession:
    def get(self, *_):
        return FakeGroup

    def close(self):
        pass


class PurityPageTests(unittest.TestCase):
    def setUp(self):
        self._orig = page_09_purity.get_session
        page_09_purity.get_session = lambda: FakeSession()
        FakeGroup.page_09_purity = {}
        self.page = PurityCalculationPage(Mock(), 1, "G")
        self.messages = []
        self.page._show_msg = lambda *a, **k: self.messages.append(a)

    def tearDown(self):
        page_09_purity.get_session = self._orig

    def mark(self, row, text):
        self.page.table.item(row, self.page.COL_MARK).setText(text)

    def test_saved_ar_numbers(self):
        self.assertEqual(
            [r["ar_no"] for r in self.page._rows_from_page3()], ["1", "3", "4", "6"]
        )

    def test_skip_pair_counts_as_one_element(self):
        self.page.calc_combo.setCurrentText("Y")
        self.mark(0, "+")
        self.mark(1, "-")
        self.mark(2, "-")
        self.assertTrue(self.page._validate())

    def test_skip_pair_with_different_marks_is_refused(self):
        self.page.calc_combo.setCurrentText("Y")
        self.mark(0, "+")
        self.mark(1, "-")
        self.assertFalse(self.page._validate())

    def test_two_bases_are_refused(self):
        self.page.calc_combo.setCurrentText("Y")
        self.mark(0, "+")
        self.mark(3, "+")
        self.assertFalse(self.page._validate())

    def test_table_editable(self):
        self.assertTrue(
            self.page.table.editTriggers() & QAbstractItemView.EditTrigger.DoubleClicked
        )

    def test_engine_subtracts_a_skip_pair_once(self):
        engine = CorrectionEngine({"page_09_purity": {"calculation": "Y", "rows": [
            {"name": "FE", "mark": "+"},
            {"name": "MN", "mark": "-"},
            {"name": "MN", "mark": "-"},
            {"name": "C", "mark": "-"},
        ]}})
        result = engine.apply_purity({"FE": 0.0, "MN": 1.0, "C": 0.5})
        self.assertAlmostEqual(result["FE"], 98.5)


if __name__ == "__main__":
    unittest.main()
