import os
import unittest
from unittest.mock import Mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtWidgets import QApplication

from ui.anainf import page_06_matrix
from ui.anainf.page_06_matrix import CorrectionPage

_app = QApplication.instance() or QApplication([])


class FakeGroup:
    page_03_channel = [
        {"ar_no": 1, "itg": 1, "name": "FE", "ele": "FE"},
        {"ar_no": 3, "itg": 4, "name": "MN", "ele": "MN"},
        {"ar_no": 4, "itg": 4, "name": "MN", "ele": "MN"},
        {"ar_no": 5, "itg": 6, "name": "C", "ele": "C"},
    ]
    page_06_matrix = {}


class FakeSession:
    def get(self, *_):
        return FakeGroup

    def close(self):
        pass


class MatrixPageRowTests(unittest.TestCase):
    def setUp(self):
        self._orig = page_06_matrix.get_session
        page_06_matrix.get_session = lambda: FakeSession()
        self._orig_list = page_06_matrix.list_matrix_corrections
        page_06_matrix.list_matrix_corrections = lambda *a, **k: []
        self.page = CorrectionPage(Mock(), 1, "G")

    def tearDown(self):
        page_06_matrix.get_session = self._orig
        page_06_matrix.list_matrix_corrections = self._orig_list

    def test_lookup_uses_saved_ar_and_unique_channel_keys(self):
        lookup = self.page._ar_lookup
        self.assertEqual(sorted(lookup), ["1", "3", "4", "5"])
        self.assertEqual(lookup["3"]["element"], "MN#3")
        self.assertEqual(lookup["4"]["element"], "MN#4")
        self.assertEqual(lookup["5"]["element"], "C")

    def test_collect_files_channel_keys(self):
        self.page._updating_table = True
        self.page.table.setRowCount(0)
        self.page._add_row({"target_ar_no": "4", "type": "L", "interfering_ar_no": "5", "coeff": "0.5"})
        self.page._updating_table = False
        row = self.page._collect()["corrections"][0]
        self.assertEqual(row["target_element"], "MN#4")
        self.assertEqual(row["interfering_element"], "C")

    def test_unknown_ar_is_refused(self):
        self.page._add_row({"target_ar_no": "2", "type": "L", "interfering_ar_no": "5", "coeff": "0.5"})
        with self.assertRaises(ValueError):
            self.page._collect()

    def test_table_stays_editable_after_restyle(self):
        from PyQt6.QtWidgets import QAbstractItemView
        self.assertTrue(
            self.page.table.editTriggers() & QAbstractItemView.EditTrigger.DoubleClicked
        )


if __name__ == "__main__":
    unittest.main()
