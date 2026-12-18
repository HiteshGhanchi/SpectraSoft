import os
import unittest
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtWidgets import QApplication, QLabel, QTableWidget

from ui.analysis.analysis_run_job3 import Job3RecalPage

_APP = QApplication.instance() or QApplication([])


def page4_rows():
    base = {"h_target": "10.00000", "l_target": "2.00000", "k_sample": "",
            "alpha": "1.0000", "beta": "0.00000", "k_coeff": "1.5000"}
    return [
        {**base, "ar_no": "1", "name": "FE", "h_sample": "*", "l_sample": "*"},
        {**base, "ar_no": "2", "name": "MN", "h_sample": "A", "l_sample": "B"},
        {**base, "ar_no": "3", "name": "MN", "h_sample": "A", "l_sample": "B"},
        {**base, "ar_no": "4", "name": "C", "h_sample": "A", "l_sample": "X"},
    ]


def make_page(sample="A", n=1):
    page = Job3RecalPage.__new__(Job3RecalPage)
    page.group_id = 1
    page.channels = [
        {"ar_no": 1, "itg": 1, "ele": "FE", "name": "FE", "label": "FE"},
        {"ar_no": 2, "itg": 4, "ele": "MN1", "name": "MN", "label": "MN"},
        {"ar_no": 3, "itg": 5, "ele": "MN2", "name": "MN", "label": "MN"},
        {"ar_no": 4, "itg": 7, "ele": "C", "name": "C", "label": "C"},
    ]
    page.results = []
    page.sample_results = {}
    page.required_samples = ["A", "B", "X"]
    page.table = QTableWidget()
    page.result_table = QTableWidget()
    page.status_label = QLabel()
    page.st_counter = QLabel()
    page.an_label = QLabel()
    page.tan_label = QLabel()
    page.recal_summary_label = QLabel()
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


class Job3PageTests(unittest.TestCase):
    def setUp(self):
        # These tests use a stand-in group, not a database row; the real saving is
        # covered in test_job_filing_persists.py.
        patcher = patch("ui.analysis.analysis_run_job3.flag_modified")
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_sample_is_stored_automatically_after_the_nth_burn(self):
        page = make_page("A", n=2)

        page._on_result({"channel_intensities": {"AR:2": 8.0, "AR:3": 6.0}})
        self.assertEqual(page.sample_results, {})
        self.assertIn("1 of 2", page.status_label.text())

        page._on_result({"channel_intensities": {"AR:2": 10.0, "AR:3": 8.0}})

        self.assertEqual(page.sample_results["A"], {2: 9.0, 3: 7.0})
        self.assertIn("Set next Sample", page.status_label.text())
        self.assertIn("B", page.status_label.text())

    def test_measuring_a_sample_again_replaces_its_stored_average(self):
        page = make_page("A")
        page.sample_results = {"A": {2: 1.0}}

        page._on_result({"channel_intensities": {"AR:2": 5.0}})

        self.assertEqual(page.sample_results["A"], {2: 5.0})

    def test_only_elements_using_the_selected_h_or_l_sample_are_shown(self):
        page = make_page("X")

        page._update_table()

        self.assertEqual(page.table.rowCount(), 1)
        self.assertEqual(page.table.item(0, 0).text(), "4")

    def test_cal_files_alpha_beta_by_ar_sets_k_and_shows_the_result(self):
        page = make_page("A")
        page.sample_results = {"A": {2: 8.0, 3: 6.0}, "B": {2: 4.0, 3: 2.0}}
        rows = page4_rows()
        group = Mock(page_04_drift={"rows": rows})
        session = Mock()
        session.get.return_value = group

        with patch("ui.analysis.analysis_run_job3.get_session", return_value=session), \
                patch("ui.analysis.analysis_run_job3.QMessageBox") as box:
            page._on_cal_file()

        self.assertEqual(rows[1]["alpha"], "2.0000")
        self.assertEqual(rows[1]["beta"], "-6.00000")
        self.assertEqual(rows[2]["beta"], "-2.00000")  # same NAME, own intensity
        self.assertEqual(rows[1]["k_coeff"], "1.0000")
        self.assertEqual(rows[3]["alpha"], "1.0000")  # X never measured: unchanged
        self.assertEqual(rows[3]["k_coeff"], "1.5000")
        session.commit.assert_called_once_with()

        shown = [page.result_table.item(r, 3).text() for r in range(page.result_table.rowCount())]
        self.assertEqual(shown, ["MN", "MN", "C"])  # internal standard row not listed
        self.assertEqual(page.result_table.item(0, 8).text(), "2.0000")
        message = box.information.call_args.args[2]
        self.assertIn("Rows updated: 2", message)
        self.assertIn("H or L sample not measured yet", message)

    def test_cal_explains_when_targets_were_never_filed(self):
        page = make_page("A")
        page.sample_results = {"A": {2: 8.0}, "B": {2: 4.0}}
        rows = page4_rows()
        for row in rows:
            row["h_target"] = "0.00000"
        group = Mock(page_04_drift={"rows": rows})
        session = Mock()
        session.get.return_value = group

        with patch("ui.analysis.analysis_run_job3.get_session", return_value=session), \
                patch("ui.analysis.analysis_run_job3.QMessageBox") as box:
            page._on_cal_file()

        self.assertIn("run Job 8 first", box.warning.call_args.args[2])


if __name__ == "__main__":
    unittest.main()
