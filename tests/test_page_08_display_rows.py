import os
import unittest
from unittest.mock import Mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtWidgets import QAbstractItemView, QApplication

from core.analysis.display_format import display_problems, format_result
from ui.anainf import page_08_display
from ui.anainf.page_08_display import DisplayOrderPage

_app = QApplication.instance() or QApplication([])


class FakeGroup:
    page_03_channel = [
        {"ar_no": 1, "itg": 1, "name": "FE", "ele": "FE"},
        {"ar_no": 3, "itg": 4, "name": "MN", "ele": "MN"},
        {"ar_no": 4, "itg": 4, "name": "MN", "ele": "MN"},
    ]
    page_08_display = {}


class FakeSession:
    def get(self, *_):
        return FakeGroup

    def close(self):
        pass


class ManualTableTests(unittest.TestCase):
    """Manual 5.11 example table, analytical value .12345."""

    def test_examples(self):
        v = 0.12345
        self.assertEqual(format_result(v, 3, 3, 0), "0.123")
        self.assertEqual(format_result(v, 4, 0, 2), "12")
        self.assertEqual(format_result(v, 4, 2, 2), "12.35")  # manual prints 12.34, see Q12
        self.assertEqual(format_result(v, 4, 2, 3), "****")

    def test_fig_zero_is_floating(self):
        self.assertEqual(format_result(0.12345, 0, 0, 0), "0.12345")

    def test_rules(self):
        rows = [
            {"ar_no": 1, "name": "A", "order": 1, "fig": 7, "deci": 0},
            {"ar_no": 2, "name": "B", "order": 1, "fig": 0, "deci": 2},
            {"ar_no": 3, "name": "C", "order": 1, "fig": 3, "deci": 4},
            {"ar_no": 4, "name": "M", "order": 1, "fig": 3, "deci": 1},
            {"ar_no": 5, "name": "M", "order": 2, "fig": 3, "deci": 1},
        ]
        problems = display_problems(rows)
        self.assertEqual(len(problems), 4)


class DisplayPageTests(unittest.TestCase):
    def setUp(self):
        self._orig = page_08_display.get_session
        page_08_display.get_session = lambda: FakeSession()
        FakeGroup.page_08_display = {}
        self.page = DisplayOrderPage(Mock(), 1, "G")

    def tearDown(self):
        page_08_display.get_session = self._orig

    def test_saved_ar_numbers(self):
        self.assertEqual(
            [r["ar_no"] for r in self.page._rows_from_page3()], ["1", "3", "4"]
        )

    def test_saved_values_follow_ar(self):
        rows = self.page._rows_from_page3()
        saved = [
            {"ar_no": "3", "name": "MN", "order": "2", "fig": "4"},
            {"ar_no": "4", "name": "MN", "order": "2", "fig": "5"},
        ]
        merged = self.page._merge_page3_with_saved(rows, saved)
        self.assertEqual([r["fig"] for r in merged[1:]], ["4", "5"])

    def test_invalid_page_is_not_saved(self):
        self.page.table.item(0, self.page.COL_FIG).setText("9")
        shown = []
        self.page._show_msg = lambda *a, **k: shown.append(a)
        self.page._on_ok()
        self.assertTrue(shown and shown[0][0] == "Invalid Display Format")

    def test_table_editable(self):
        self.assertTrue(
            self.page.table.editTriggers() & QAbstractItemView.EditTrigger.DoubleClicked
        )


if __name__ == "__main__":
    unittest.main()
