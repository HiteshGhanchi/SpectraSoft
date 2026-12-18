import os
import unittest
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtWidgets import QApplication, QLabel, QTableWidget

from ui.analysis.analysis_run_job8 import Job8RunPage

_APP = QApplication.instance() or QApplication([])

BASE = {"h_sample": "", "l_sample": "", "k_sample": "",
        "h_target": "0.00000", "l_target": "0.00000", "k_target": "0.00000"}


def page4_rows():
    return [
        {**BASE, "ar_no": "1", "name": "FE", "h_sample": "*", "l_sample": "*", "k_sample": "*"},
        {**BASE, "ar_no": "2", "name": "MN", "h_sample": "A"},
        {**BASE, "ar_no": "3", "name": "MN", "h_sample": "A"},
        {**BASE, "ar_no": "4", "name": "C", "h_sample": "B"},
    ]


def make_page(sample="A", rows=None, n=1):
    page = Job8RunPage.__new__(Job8RunPage)
    page.channels = [
        {"ar_no": 1, "itg": 1, "ele": "FE", "name": "FE", "label": "FE"},
        {"ar_no": 2, "itg": 4, "ele": "MN1", "name": "MN", "label": "MN"},
        {"ar_no": 3, "itg": 5, "ele": "MN2", "name": "MN", "label": "MN"},
        {"ar_no": 4, "itg": 7, "ele": "C", "name": "C", "label": "C"},
    ]
    page.results = []
    page.table = QTableWidget()
    page.status_label = QLabel()
    page.st_counter = QLabel()
    page.an_label = QLabel()
    page.tan_label = QLabel()
    page.progress_bar = Mock()
    page.an_count = 0
    page.tan_count = 0
    page._filed = False
    page.n_spin = Mock()
    page.n_spin.value.return_value = n
    page._current_sample_name = lambda: sample
    page._page4_rows = lambda: rows if rows is not None else page4_rows()
    return page


class Job8PageTests(unittest.TestCase):
    def test_only_elements_of_the_selected_sample_are_shown(self):
        page = make_page("A")

        page._update_table()

        self.assertEqual(page.table.rowCount(), 2)
        self.assertEqual([page.table.item(r, 0).text() for r in range(2)], ["2", "3"])
        self.assertEqual(page.table.item(0, 1).text(), "4")
        self.assertEqual(page.table.item(0, 2).text(), "MN1")
        self.assertEqual(page.table.item(0, 3).text(), "MN")

    def test_burn_is_read_by_ar_number_so_shared_names_stay_apart(self):
        page = make_page("A")

        burn = page._burn_from_result({
            "channel_intensities": {"AR:1": 5.0, "AR:2": 10.0, "AR:3": 20.0, "AR:4": 7.0},
            "intensities": {"FE": 5.0, "MN": 20.0, "C": 7.0},
        })
        page.results = [burn]
        page._update_table()

        self.assertEqual(burn, {1: 5.0, 2: 10.0, 3: 20.0, 4: 7.0})
        self.assertEqual(page.table.item(0, 4).text(), "10.00000")
        self.assertEqual(page.table.item(1, 4).text(), "20.00000")

    def test_burn_falls_back_to_names_without_channel_results(self):
        page = make_page("A")

        burn = page._burn_from_result({"intensities": {"FE": 5.0, "C": 7.0}})

        self.assertEqual(burn, {1: 5.0, 4: 7.0})

    def test_targets_are_filed_automatically_after_the_nth_burn(self):
        page = make_page("A", n=2)
        page._file_to_page4 = Mock()

        page._on_result({"channel_intensities": {"AR:2": 1.0, "AR:3": 2.0}})
        page._file_to_page4.assert_not_called()
        self.assertIn("1 of 2", page.status_label.text())

        page._on_result({"channel_intensities": {"AR:2": 3.0, "AR:3": 4.0}})
        page._file_to_page4.assert_called_once_with()

    def test_filing_updates_page_4_by_ar_and_reports_file_completed(self):
        page = make_page("A")
        page.results = [{2: 10.0, 3: 20.0}]
        page.sample_name = Mock()
        page.index_edit = Mock()
        page.n_spin = Mock()
        saved = page4_rows()
        page._file_targets_to_page4 = Mock(
            side_effect=lambda sample, averages: __import__(
                "core.analysis.drift_service", fromlist=["x"]
            ).file_target_values_by_ar(saved, sample, averages)
        )

        with patch("ui.analysis.analysis_run_job8.QMessageBox") as box:
            page._file_to_page4()

        self.assertEqual(saved[1]["h_target"], "10.00000")
        self.assertEqual(saved[2]["h_target"], "20.00000")
        self.assertTrue(page._filed)
        self.assertIn("File Completed", page.status_label.text())
        self.assertEqual(box.information.call_args.args[1], "File Completed")

    def test_name_turns_blue_when_h_and_l_are_filed_and_red_with_k(self):
        rows = page4_rows()
        rows[1].update(l_sample="A", h_target="1.00000", l_target="2.00000")
        page = make_page("A", rows=rows)
        page._update_table()
        self.assertEqual(page.table.item(0, 0).foreground().color().name(), "#1a5fb4")

        rows[1].update(k_sample="A", k_target="3.00000")
        page._update_table()
        self.assertEqual(page.table.item(0, 0).foreground().color().name(), "#c01c28")

    def test_measuring_again_after_filing_replaces_the_old_burns(self):
        page = make_page("A")
        page.results = [{2: 10.0}]
        page._filed = True
        page.worker = None
        page.channels = page.channels
        for name in ("btn_start", "btn_stop", "sample_name", "index_edit"):
            setattr(page, name, Mock())
        page.group_id = 1
        page.progress_bar = Mock()

        with patch("ui.analysis.analysis_run_job8.AnalysisWorker") as worker:
            page._on_start()

        self.assertEqual(page.results, [])
        self.assertFalse(page._filed)
        worker.return_value.start.assert_called_once_with()

    def test_print_and_csv_cover_every_channel_not_just_the_sample(self):
        page = make_page("A")
        page.results = [{1: 5.0, 2: 10.0, 3: 20.0, 4: 7.0}]

        headers, rows = page._table_data(page.channels)

        self.assertEqual(headers, ["AR-No.", "ITG", "ELE", "NAME", "AVE", "N=1"])
        self.assertEqual([r[0] for r in rows], ["1", "2", "3", "4"])
        self.assertEqual([r[4] for r in rows], ["5.00000", "10.00000", "20.00000", "7.00000"])


class Page4ButtonsTests(unittest.TestCase):
    def test_all_three_drift_buttons_share_the_same_green(self):
        from PyQt6.QtWidgets import QPushButton
        from ui.theme import harmonize_widget_tree
        from ui.anainf.page_04_drift import DriftCorrectionPage

        with patch.object(DriftCorrectionPage, "_load", lambda self: None):
            page = DriftCorrectionPage(Mock(), 1, "TEST")
        harmonize_widget_tree(page)

        buttons = [b for b in page.findChildren(QPushButton) if b.text().startswith("Job ")]
        self.assertEqual(len(buttons), 3)
        self.assertEqual(len({b.styleSheet() for b in buttons}), 1)
        from ui.theme import COLORS
        self.assertIn(COLORS["teal"], buttons[0].styleSheet())


if __name__ == "__main__":
    unittest.main()
