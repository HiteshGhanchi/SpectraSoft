import os
import unittest
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtWidgets import QApplication

from core.analysis.correction_engine import CorrectionEngine
from ui.analysis import analysis_run_job4, analysis_run_job5, analysis_run_job6

_app = QApplication.instance() or QApplication([])

CHANNELS = [
    {"ar_no": 1, "itg": 1, "name": "FE", "ele": "FE"},
    {"ar_no": 3, "itg": 4, "name": "MN", "ele": "MN"},
    {"ar_no": 4, "itg": 4, "name": "MN", "ele": "MN"},
]
PAGE7 = {"rows": [
    {"ar_no": "3", "name": "MN", "spl": "A", "target": "1.00000", "d1": "0.05", "d2": "0.50", "ac": "0.00000", "mc": "1.0000"},
    {"ar_no": "4", "name": "MN", "spl": "A", "target": "1.00000", "d1": "0.05", "d2": "0.50", "ac": "0.00000", "mc": "1.0000"},
    {"ar_no": "1", "name": "FE", "spl": "", "target": "0", "d1": "0", "d2": "0", "ac": "0", "mc": "1"},
]}
GROUP_DATA = {
    "page_03_channel": CHANNELS,
    "page_05_wc": {"coefficients": [
        {"ar_no": 1, "itg": 1, "name": "FE", "a": 0, "b": 0, "c": 0, "d": 0, "skip": ""},
        {"ar_no": 3, "itg": 4, "name": "MN", "a": 0, "b": 0, "c": 1, "d": 0, "skip": "+", "point": "1.0"},
        {"ar_no": 4, "itg": 4, "name": "MN", "a": 0, "b": 0, "c": 10, "d": 0, "skip": ""},
    ]},
    "page_04_drift": {"rows": [
        {"ar_no": 3, "itg": 4, "name": "MN", "alpha": 1, "beta": 0, "k_coeff": 2.0},
    ]},
}


class Group:
    page_03_channel = CHANNELS
    page_07_master = None


class FakeSession:
    def get(self, *_):
        return Group

    def commit(self):
        pass

    def close(self):
        pass


class Patched(unittest.TestCase):
    """Keep the fake database and correction data active for the whole test."""

    def setUp(self):
        Group.page_07_master = {"rows": [dict(r) for r in PAGE7["rows"]]}
        self.patchers = [
            patch.object(m, "get_session", lambda: FakeSession())
            for m in (analysis_run_job4, analysis_run_job5, analysis_run_job6)
        ] + [
            patch.object(c, "_load_group_data_for_correction", lambda self: GROUP_DATA, create=True)
            for c in (analysis_run_job4.Job4RunPage, analysis_run_job5.Job5RunPage,
                      analysis_run_job6.Job6RunPage)
        ] + [
            # A stand-in group, not a database row; real saving is covered in
            # test_job_filing_persists.py.
            patch("ui.analysis.analysis_run_job4.flag_modified"),
        ]
        for patcher in self.patchers:
            patcher.start()
            self.addCleanup(patcher.stop)


def make(module, cls_name, job_type):
    return getattr(module, cls_name)(Mock(), 1, "G", job_type)



class Job6Tests(Patched):
    def test_rows_by_ar_and_average_displays(self):
        page = make(analysis_run_job6, "Job6RunPage", "6")
        self.assertEqual(len(page.channel_rows), 3)  # one row per analytical row
        page.results.append(page._apply_drift_correction(
            {"channel_intensities": {"AR:1": 5.0, "AR:3": 2.0, "AR:4": 2.0}}
        ))
        page._update_table()
        headers = [page.table.horizontalHeaderItem(c).text() for c in range(page.table.columnCount())]
        self.assertEqual(headers, ["AR-No.", "ITG", "ELE", "NAME", "AVE", "N=1"])
        by_ar = {page.table.item(r, 0).text(): page.table.item(r, 4).text()
                 for r in range(page.table.rowCount())}
        self.assertEqual(by_ar["3"], "4.00000")   # k = 2
        self.assertEqual(by_ar["4"], "2.00000")   # AR 4 has no drift row


class Job5Tests(Patched):
    def test_burn_label(self):
        page = make(analysis_run_job5, "Job5RunPage", "5")
        self.assertTrue(page.st_counter.text().startswith("Burn"))


class Job4Tests(Patched):
    def make(self):
        return analysis_run_job4.Job4RunPage(Mock(), 1, "G")

    def test_one_row_per_name_and_merged_content(self):
        page = self.make()
        self.assertEqual(page.element_names, ["FE", "MN"])
        out = page._apply_pre_master_corrections(
            {"channel_intensities": {"AR:1": 5.0, "AR:3": 0.25, "AR:4": 0.25}}
        )
        self.assertEqual(out["MN"], 0.5)  # drift k=2 then low curve, content <= POINT

    def test_table_has_one_row_per_ar_and_a_skip_pair_shares_one_content(self):
        page = self.make()
        page.results = [{"FE": 3.0, "MN": 0.5}]
        page._update_table()

        t = page.table
        headers = [t.horizontalHeaderItem(c).text() for c in range(t.columnCount())]
        self.assertEqual(headers, ["AR-No.", "ITG", "ELE", "NAME", "AVE", "N=1"])
        self.assertEqual([t.item(r, 0).text() for r in range(t.rowCount())], ["1", "3", "4"])
        self.assertEqual([t.item(r, 4).text() for r in range(3)], ["3.00000", "0.50000", "0.50000"])

    def test_missing_content_stays_blank_not_zero(self):
        page = self.make()
        page.results = [{"MN": 0.5}]
        page._update_table()

        self.assertIsNone(page.table.item(0, 4))
        self.assertIsNone(page.table.item(0, 5))

    def file(self, c0):
        page = self.make()
        page._file_master_correction("A", {"MN": c0})
        return Group.page_07_master["rows"], page._range_over

    def test_inside_d1_no_correction(self):
        rows, over = self.file(1.02)
        self.assertEqual((rows[0]["ac"], rows[0]["mc"]), ("0.00000", "1.0000"))

    def test_between_d1_and_d2_files_both_on_both_rows(self):
        rows, over = self.file(0.8)
        for row in rows[:2]:
            self.assertEqual((row["ac"], row["mc"]), ("0.20000", "1.2500"))

    def test_beyond_d2_keeps_previous_values(self):
        rows, over = self.file(0.2)
        self.assertEqual((rows[0]["ac"], rows[0]["mc"]), ("0.00000", "1.0000"))
        self.assertEqual(over, ["MN", "MN"])

    def test_no_invented_mode_box(self):
        self.assertFalse(hasattr(self.make(), "mode_combo"))


class MasterRuleTests(unittest.TestCase):
    def rows(self):
        return {"page_07_master": {"rows": [
            {"name": "MN", "target": "1.0", "ac": "0.2", "mc": "1.25"}
        ]}}

    def test_above_target_adds_ac_below_multiplies_mc(self):
        engine = CorrectionEngine(self.rows())
        self.assertAlmostEqual(engine.apply_master({"MN": 1.2})["MN"], 1.4)
        self.assertAlmostEqual(engine.apply_master({"MN": 0.8})["MN"], 1.0)


if __name__ == "__main__":
    unittest.main()
