import os
import unittest
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtWidgets import QApplication, QLabel, QLineEdit, QTableWidget

from ui.analysis.analysis_run_job7 import Job7RunPage

_APP = QApplication.instance() or QApplication([])

GROUP_DATA = {
    "page_03_channel": [
        {"ar_no": 1, "itg": "1", "ele": "FE", "name": "Fe"},
        {"ar_no": 2, "itg": "5", "ele": "MN1", "name": "Mn"},
        {"ar_no": 3, "itg": "6", "ele": "MN2", "name": "Mn"},
        {"ar_no": 4, "itg": "7", "ele": "C", "name": "C"},
    ],
    "page_04_drift": {"rows": [
        {"ar_no": "2", "itg": "5", "name": "Mn", "alpha": "2", "beta": "0", "k_coeff": "1"},
        {"ar_no": "3", "itg": "6", "name": "Mn", "alpha": "3", "beta": "0", "k_coeff": "1"},
    ]},
}


def make_page(sample="STD1", n=1):
    page = Job7RunPage.__new__(Job7RunPage)
    page.group_id = 1
    page.channels = [
        {"ar_no": 1, "itg": 1, "ele": "Fe", "name": "Fe", "label": "Fe"},
        {"ar_no": 2, "itg": 4, "ele": "Mn1", "name": "Mn", "label": "Mn"},
        {"ar_no": 3, "itg": 5, "ele": "Mn2", "name": "Mn", "label": "Mn"},
        {"ar_no": 4, "itg": 7, "ele": "C", "name": "C", "label": "C"},
    ]
    page.results = []
    page._filed = False
    page.table = QTableWidget()
    page.status_label = QLabel()
    page.st_counter = QLabel()
    page.an_label = QLabel()
    page.tan_label = QLabel()
    page.progress_bar = Mock()
    page.sample_name = Mock()
    page.n_spin = Mock()
    page.n_spin.value.return_value = n
    page.index_edit = QLineEdit("run-1")
    page._current_sample_name = lambda: sample
    page._load_group_data_for_correction = lambda: GROUP_DATA
    return page


class Job7PageTests(unittest.TestCase):
    def setUp(self):
        # These tests use a stand-in group, not a database row; the real saving is
        # covered in test_job_filing_persists.py.
        patcher = patch("ui.analysis.analysis_run_job7.flag_modified")
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_drift_is_applied_per_ar_so_same_name_channels_stay_apart(self):
        page = make_page()

        burn = page._apply_drift_correction(
            {"channel_intensities": {"AR:1": 5.0, "AR:2": 4.0, "AR:3": 4.0}}
        )

        self.assertEqual(burn, {1: 5.0, 2: 8.0, 3: 12.0})

    def test_next_standard_starts_with_an_empty_table(self):
        page = make_page()
        page.worker = None
        page.results = [{1: 5.0, 2: 8.0}]
        page._update_table()
        self.assertEqual(page.table.item(0, 4).text(), "5.00000")

        page._on_sample_changed(1)

        self.assertIsNone(page.table.item(0, 4))
        self.assertEqual(page.table.item(0, 3).text(), "Fe")

    def test_standard_is_filed_automatically_after_the_nth_burn(self):
        page = make_page(n=2)
        page._save_standard_measurement = Mock(return_value=True)

        page._on_result({"channel_intensities": {"AR:2": 4.0, "AR:3": 4.0}})
        page._save_standard_measurement.assert_not_called()
        self.assertIn("1 of 2", page.status_label.text())

        page._on_result({"channel_intensities": {"AR:2": 6.0, "AR:3": 5.0}})

        sample, averages, burns = page._save_standard_measurement.call_args.args
        self.assertEqual(sample, "STD1")
        # AR 2 (alpha 2): 8 and 12 -> 10.  AR 3 (alpha 3): 12 and 15 -> 13.5.
        self.assertEqual(averages, {2: 10.0, 3: 13.5})
        self.assertEqual(burns, 2)
        self.assertIn("File Completed", page.status_label.text())
        self.assertTrue(page._filed)

    def test_table_lists_every_channel_by_ar(self):
        page = make_page()
        page.results = [{2: 8.0, 3: 12.0}]

        page._update_table()

        self.assertEqual(page.table.rowCount(), 4)
        self.assertEqual(page.table.item(1, 4).text(), "8.00000")
        self.assertEqual(page.table.item(2, 4).text(), "12.00000")
        self.assertIsNone(page.table.item(0, 4))

    def test_record_keeps_every_ar_and_a_unique_key_for_each_channel(self):
        page = make_page()
        page._keys = {1: "Fe", 2: "Mn#2", 3: "Mn#3", 4: "C"}
        group = Mock(page_05_wc_measurements={"measurements": [
            {"sample": "STD1", "burns": 9, "intensities": {"OLD": 1.0}},
            {"sample": "STD2", "burns": 1, "intensities": {}},
        ]})
        session = Mock()
        session.get.return_value = group

        with patch("ui.analysis.analysis_run_job7.get_session", return_value=session), \
                patch("ui.analysis.analysis_run_job7.upsert_measurement") as upsert:
            ok = page._save_standard_measurement("STD1", {1: 1.0, 2: 8.0, 3: 12.0, 4: 3.0}, 2)

        self.assertTrue(ok)
        records = {r["sample"]: r for r in group.page_05_wc_measurements["measurements"]}
        self.assertEqual(len(records), 2)
        self.assertEqual(records["STD1"]["burns"], 2)
        self.assertEqual(records["STD1"]["index"], "run-1")
        self.assertEqual(
            records["STD1"]["channel_intensities"],
            {"AR:1": 1.0, "AR:2": 8.0, "AR:3": 12.0, "AR:4": 3.0},
        )
        expected = {"Fe": 1.0, "Mn#2": 8.0, "Mn#3": 12.0, "C": 3.0}
        self.assertEqual(records["STD1"]["intensities"], expected)
        self.assertEqual(upsert.call_args.args[3], expected)

    def test_measuring_a_filed_standard_again_starts_a_new_set(self):
        page = make_page()
        page.results = [{2: 1.0}]
        page._filed = True
        page.worker = None
        page.btn_start = Mock()
        page.btn_stop = Mock()

        with patch("ui.analysis.analysis_run_job7.AnalysisWorker") as worker:
            page._on_start()

        self.assertEqual(page.results, [])
        self.assertFalse(page._filed)
        worker.return_value.start.assert_called_once_with()


if __name__ == "__main__":
    unittest.main()
