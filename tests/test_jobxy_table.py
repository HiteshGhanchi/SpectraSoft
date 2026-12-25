import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtWidgets import QApplication, QLabel, QTableWidget

from core.analysis.job_channels import display_channels
from ui.analysis.analysis_run_jobx import JobXRunPage
from ui.analysis.analysis_run_joby import JobYRunPage

_APP = QApplication.instance() or QApplication([])

CHANNELS = [
    {"ar_no": 1, "itg": 1, "ele": "FE", "name": "FE", "label": "FE"},
    {"ar_no": 2, "itg": 4, "ele": "MN1", "name": "MN", "label": "MN"},
    {"ar_no": 3, "itg": 5, "ele": "MN2", "name": "MN", "label": "MN"},
    {"ar_no": 4, "itg": 7, "ele": "C", "name": "C", "label": "C"},
]


def text_rows(table):
    return [[table.item(r, c).text() if table.item(r, c) else "" for c in range(table.columnCount())]
            for r in range(table.rowCount())]


def make(cls, order):
    page = cls.__new__(cls)
    page.channel_rows = CHANNELS
    page.element_names = ["FE", "MN", "C"]
    page.results = [{"FE": 1.5, "MN": 0.25}, {"FE": 2.5, "MN": 0.75, "C": 0.1}]
    page.table = QTableWidget()
    page.status_label = QLabel()
    page._display_element_names = lambda: order
    page._result_flags = lambda averages: {}
    page._format_value_for_element = lambda name, value: f"{float(value):.2f}"
    return page


class DisplayChannelsTests(unittest.TestCase):
    def test_follows_the_display_order_and_keeps_a_skip_pair_together(self):
        shown = display_channels(CHANNELS, ["C", "MN", "FE"])
        self.assertEqual([c["ar_no"] for c in shown], [4, 2, 3, 1])

    def test_hides_channels_that_are_not_in_the_display_list(self):
        shown = display_channels(CHANNELS, ["fe", "c"])
        self.assertEqual([c["ar_no"] for c in shown], [1, 4])


class JobXYTableTests(unittest.TestCase):
    def check(self, cls, averages_name):
        page = make(cls, ["FE", "MN", "C"])
        setattr(page, averages_name, lambda: {"FE": 2.0, "MN": 0.5, "C": 0.1})
        page._update_table()

        t = page.table
        headers = [t.horizontalHeaderItem(c).text() for c in range(t.columnCount())]
        self.assertEqual(headers, ["AR-No.", "ITG", "ELE", "NAME", "AVE", "N=1", "N=2"])
        rows = text_rows(t)
        self.assertEqual([r[0] for r in rows], ["1", "2", "3", "4"])
        # both rows of the channel skip show the one merged content
        self.assertEqual(rows[1][4:], ["0.50", "0.25", "0.75"])
        self.assertEqual(rows[2][4:], ["0.50", "0.25", "0.75"])
        # C has no content in burn 1: blank, not 0
        self.assertEqual(rows[3][4:], ["0.10", "", "0.10"])

    def test_job_x_table(self):
        self.check(JobXRunPage, "_calculate_averages")

    def test_job_y_table(self):
        self.check(JobYRunPage, "_calculate_special_averages")

    def test_page_8_order_decides_the_rows(self):
        page = make(JobXRunPage, ["C", "FE"])
        page._calculate_averages = lambda: {}
        page._update_table()
        self.assertEqual([r[0] for r in text_rows(page.table)], ["4", "1"])


if __name__ == "__main__":
    unittest.main()
