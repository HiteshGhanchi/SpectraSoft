import os
import unittest
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtWidgets import QApplication, QLabel, QTableWidget

from ui.analysis.analysis_run_job2 import Job2RecalPage

_APP = QApplication.instance() or QApplication([])


def page4_rows():
    base = {"h_sample": "", "l_sample": "", "k_target": "12.00000",
            "alpha": "2.0000", "beta": "-1.00000", "k_coeff": "1.0000"}
    return [
        {**base, "ar_no": "1", "name": "FE", "k_sample": "*"},
        {**base, "ar_no": "2", "name": "MN", "k_sample": "K1"},
        {**base, "ar_no": "3", "name": "MN", "k_sample": "K1"},
        {**base, "ar_no": "4", "name": "C", "k_sample": "K2"},
    ]


def make_page(sample="K1", n=1):
    page = Job2RecalPage.__new__(Job2RecalPage)
    page.group_id = 1
    page.channels = [
        {"ar_no": 1, "itg": 1, "ele": "FE", "name": "FE", "label": "FE"},
        {"ar_no": 2, "itg": 4, "ele": "MN1", "name": "MN", "label": "MN"},
        {"ar_no": 3, "itg": 5, "ele": "MN2", "name": "MN", "label": "MN"},
        {"ar_no": 4, "itg": 7, "ele": "C", "name": "C", "label": "C"},
    ]
    page.results = []
    page.sample_results = {}
    page.required_samples = ["K1", "K2"]
    page.table = QTableWidget()
    page.result_table = QTableWidget()
    page.status_label = QLabel()
    page.st_counter = QLabel()
    page.an_label = QLabel()
    page.tan_label = QLabel()
    page.summary_label = QLabel()
    page.progress_bar = Mock()
    page.sample_name = Mock()
    page.index_edit = Mock()
    page.an_count = 0
    page.tan_count = 0
    page.n_spin = Mock()
    page.n_spin.value.return_value = n
    page._current_sample_name = lambda: sample
    page._get_page4_rows = lambda: page4_rows()
    return page


class Job2PageTests(unittest.TestCase):
    def setUp(self):
        # These tests use a stand-in group, not a database row; the real saving is
        # covered in test_job_filing_persists.py.
        patcher = patch("ui.analysis.analysis_run_job2.flag_modified")
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_sample_is_stored_automatically_after_the_nth_burn(self):
        page = make_page("K1", n=2)

        page._on_result({"channel_intensities": {"AR:2": 4.0, "AR:3": 2.0}})
        self.assertEqual(page.sample_results, {})
        self.assertIn("1 of 2", page.status_label.text())

        page._on_result({"channel_intensities": {"AR:2": 6.0, "AR:3": 4.0}})

        self.assertEqual(page.sample_results["K1"], {2: 5.0, 3: 3.0})
        self.assertIn("Set next Sample", page.status_label.text())
        self.assertIn("K2", page.status_label.text())

    def test_only_elements_using_the_selected_k_sample_are_shown(self):
        page = make_page("K2")

        page._update_table()

        self.assertEqual(page.table.rowCount(), 1)
        self.assertEqual(page.table.item(0, 0).text(), "4")

    def test_cal_files_k_by_ar_for_all_stored_samples_and_shows_it(self):
        page = make_page()
        page.sample_results = {"K1": {2: 4.0, 3: 2.0}}
        rows = page4_rows()
        session = Mock()
        session.get.return_value = Mock(page_04_drift={"rows": rows})

        with patch("ui.analysis.analysis_run_job2.get_session", return_value=session), \
                patch("ui.analysis.analysis_run_job2.QMessageBox") as box:
            page._on_cal_file()

        self.assertEqual(rows[1]["k_coeff"], f"{12 / 7:.4f}")   # 12 / (2*4 - 1)
        self.assertEqual(rows[2]["k_coeff"], f"{12 / 3:.4f}")   # same NAME, own value
        self.assertEqual(rows[3]["k_coeff"], "1.0000")          # K2 not measured
        self.assertEqual(rows[1]["alpha"], "2.0000")            # alpha/beta untouched
        session.commit.assert_called_once_with()

        shown = [page.result_table.item(r, 3).text() for r in range(page.result_table.rowCount())]
        self.assertEqual(shown, ["MN", "MN", "C"])
        self.assertEqual(page.result_table.item(0, 6).text(), "2.0000")  # alpha shown
        message = box.information.call_args.args[2]
        self.assertIn("Rows updated: 2", message)
        self.assertIn("K sample not measured yet", message)

    def test_cal_explains_when_k_target_was_never_filed(self):
        page = make_page()
        page.sample_results = {"K1": {2: 4.0}}
        rows = page4_rows()
        for row in rows:
            row["k_target"] = "0.00000"
        session = Mock()
        session.get.return_value = Mock(page_04_drift={"rows": rows})

        with patch("ui.analysis.analysis_run_job2.get_session", return_value=session), \
                patch("ui.analysis.analysis_run_job2.QMessageBox") as box:
            page._on_cal_file()

        self.assertIn("run Job 8 first", box.warning.call_args.args[2])


if __name__ == "__main__":
    unittest.main()
