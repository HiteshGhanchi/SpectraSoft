import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtWidgets import QApplication


class DriftJobTableTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_job8_table_displays_element_average(self):
        from ui.analysis.analysis_run_job8 import Job8RunPage

        from PyQt6.QtWidgets import QLabel, QTableWidget

        page = Job8RunPage.__new__(Job8RunPage)
        page.channels = [{"ar_no": 1, "itg": 17, "ele": "Fe", "name": "Fe", "label": "Fe"}]
        page.results = [{1: 0.75}]
        page.table = QTableWidget()
        page.status_label = QLabel()
        page._current_sample_name = lambda: "A"
        page._page4_rows = lambda: [{"ar_no": "1", "name": "Fe", "h_sample": "A"}]

        page._update_table()

        self.assertEqual(page.table.item(0, 2).text(), "Fe")
        self.assertEqual(page.table.item(0, 4).text(), "0.75000")

    def test_job3_table_displays_element_average(self):
        from ui.analysis.analysis_run_job3 import Job3RecalPage

        from PyQt6.QtWidgets import QLabel, QTableWidget

        page = Job3RecalPage.__new__(Job3RecalPage)
        page.channels = [{"ar_no": 1, "itg": 17, "ele": "Fe", "name": "Fe", "label": "Fe"}]
        page.results = [{1: 0.75}]
        page.table = QTableWidget()
        page.status_label = QLabel()
        page._current_sample_name = lambda: "A"
        page._get_page4_rows = lambda: [{"ar_no": "1", "name": "Fe", "h_sample": "A"}]

        page._update_table()

        self.assertEqual(page.table.item(0, 4).text(), "0.75000")

    def test_job2_table_displays_element_average(self):
        from ui.analysis.analysis_run_job2 import Job2RecalPage

        from PyQt6.QtWidgets import QLabel, QTableWidget

        page = Job2RecalPage.__new__(Job2RecalPage)
        page.channels = [{"ar_no": 1, "itg": 17, "ele": "Fe", "name": "Fe", "label": "Fe"}]
        page.results = [{1: 0.75}]
        page.table = QTableWidget()
        page.status_label = QLabel()
        page._current_sample_name = lambda: "K1"
        page._get_page4_rows = lambda: [{"ar_no": "1", "name": "Fe", "k_sample": "K1"}]

        page._update_table()

        self.assertEqual(page.table.item(0, 4).text(), "0.75000")


if __name__ == "__main__":
    unittest.main()
