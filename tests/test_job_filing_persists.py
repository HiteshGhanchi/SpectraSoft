"""Values a job files into the group must really reach the database.

The Page 4 / Page 5 data is a JSON column that the jobs change in place;
without flag_modified the commit silently saves nothing.
"""

import os
import unittest
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtWidgets import QApplication
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from core.persistence.database import Base
from core.persistence.models import AnalyticalGroup

_APP = QApplication.instance() or QApplication([])

ROWS = [
    {"ar_no": "1", "name": "FE", "h_sample": "A", "l_sample": "B", "k_sample": "",
     "h_target": "", "l_target": "", "k_target": "", "alpha": "", "beta": "", "k_coeff": ""},
]


class FilingPersistsTests(unittest.TestCase):
    def setUp(self):
        engine = create_engine("sqlite://")
        Base.metadata.create_all(engine)
        self.Session = sessionmaker(bind=engine)
        with self.Session() as s:
            s.add(AnalyticalGroup(id=1, name="g", page_04_drift={"rows": [dict(r) for r in ROWS]}))
            s.commit()

    def _page4_row(self):
        with self.Session() as s:
            return s.get(AnalyticalGroup, 1).page_04_drift["rows"][0]

    def test_job8_filing_is_saved(self):
        from ui.analysis.analysis_run_job8 import Job8RunPage

        page = Job8RunPage.__new__(Job8RunPage)
        page.group_id = 1
        with patch("ui.analysis.analysis_run_job8.get_session", self.Session):
            updated = page._file_targets_to_page4("A", {1: 12.5})

        self.assertEqual(updated, 1)
        self.assertEqual(self._page4_row()["h_target"], "12.50000")

    def test_job8_filing_a_second_sample_keeps_the_first(self):
        from ui.analysis.analysis_run_job8 import Job8RunPage

        page = Job8RunPage.__new__(Job8RunPage)
        page.group_id = 1
        with patch("ui.analysis.analysis_run_job8.get_session", self.Session):
            page._file_targets_to_page4("A", {1: 12.5})
            page._file_targets_to_page4("B", {1: 3.0})

        row = self._page4_row()
        self.assertEqual((row["h_target"], row["l_target"]), ("12.50000", "3.00000"))


class Job7FilingPersistsTests(unittest.TestCase):
    def test_job7_keeps_every_standard_filed_one_after_another(self):
        from core.persistence.working_curve_repository import upsert_standard
        from ui.analysis.analysis_run_job7 import Job7RunPage

        engine = create_engine("sqlite://")
        Base.metadata.create_all(engine)
        Session = sessionmaker(bind=engine)
        with Session() as s:
            s.add(AnalyticalGroup(id=1, name="g"))
            s.commit()
            upsert_standard(s, 1, "S1", {})
            upsert_standard(s, 1, "S2", {})

        page = Job7RunPage.__new__(Job7RunPage)
        page.group_id = 1
        page._keys = {1: "FE"}
        page.index_edit = Mock()
        page.index_edit.text.return_value = ""
        with patch("ui.analysis.analysis_run_job7.get_session", Session):
            page._save_standard_measurement("S1", {1: 5.0}, 2)
            page._save_standard_measurement("S2", {1: 7.0}, 2)

        with Session() as s:
            measurements = s.get(AnalyticalGroup, 1).page_05_wc_measurements["measurements"]
        self.assertEqual([m["sample"] for m in measurements], ["S1", "S2"])
        self.assertEqual(measurements[1]["channel_intensities"], {"AR:1": 7.0})


class Job4FilingPersistsTests(unittest.TestCase):
    def test_job4_master_correction_is_saved(self):
        from ui.analysis.analysis_run_job4 import Job4RunPage

        engine = create_engine("sqlite://")
        Base.metadata.create_all(engine)
        Session = sessionmaker(bind=engine)
        row = {"ar_no": "4", "name": "MN", "spl": "M1", "target": "0.5",
               "d1": "0.01", "d2": "0.2", "ac": "0.00000", "mc": "1.0000"}
        with Session() as s:
            s.add(AnalyticalGroup(id=1, name="g", page_07_master={"rows": [row]}))
            s.commit()

        page = Job4RunPage.__new__(Job4RunPage)
        page.group_id = 1
        with patch("ui.analysis.analysis_run_job4.get_session", Session):
            updated, _ = page._file_master_correction("M1", {"MN": 0.6})

        with Session() as s:
            saved = s.get(AnalyticalGroup, 1).page_07_master["rows"][0]
        self.assertEqual(updated, 1)
        self.assertEqual((saved["ac"], saved["mc"]), ("-0.10000", "0.8333"))


if __name__ == "__main__":
    unittest.main()
