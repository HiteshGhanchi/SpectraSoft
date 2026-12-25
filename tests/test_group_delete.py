"""Deleting an analytical group removes everything it owns."""

import os
import unittest
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtWidgets import QApplication, QMessageBox
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import sessionmaker

import core.maintenance.models  # noqa: F401  (registers its table)
from core.persistence.database import Base
from core.persistence.group_repository import create_group, delete_group
from core.persistence.models import (
    AnalysisResult,
    AnalyticalGroup,
    MasterElement,
    MatrixCorrection,
    ProductSpecification,
    RControlSetting,
    ResultCalculationSetting,
)
from core.persistence.working_curve_repository import (
    create_curve_version,
    upsert_measurement,
    upsert_standard,
)
from ui.anainf.group_panel import GroupPanel

_APP = QApplication.instance() or QApplication([])


class GroupDeleteTests(unittest.TestCase):
    def setUp(self):
        engine = create_engine("sqlite://")
        Base.metadata.create_all(engine)
        self.addCleanup(engine.dispose)
        self.Session = sessionmaker(bind=engine)
        self.s = self.Session()
        self.addCleanup(self.s.close)
        self.s.add(MasterElement(itg_no=1, ele_name="FE"))
        self.s.commit()

    def fill(self, name):
        gid = create_group(self.s, name).id
        upsert_standard(self.s, gid, "S1", {"TI": 1.0, "MO": 2.0})
        upsert_measurement(self.s, gid, "S1", {"TI": 100.0}, 3)
        curve = create_curve_version(self.s, gid, "TI", "linear", {"c": 2}, {}, 3)
        self.s.add_all([
            MatrixCorrection(analytical_group_id=gid, target_element_key="TI",
                             interfering_element_key="MO", correction_type="L",
                             version_name="v", source_working_curve_id=curve.id),
            AnalysisResult(analytical_group_id=gid, job="X", sample_name="A"),
            ProductSpecification(analytical_group_id=gid, product_name="P", element_key="TI"),
            RControlSetting(analytical_group_id=gid, element_key="TI"),
            ResultCalculationSetting(analytical_group_id=gid),
        ])
        self.s.commit()
        return gid

    def counts(self):
        return {
            t.name: self.s.scalar(select(func.count()).select_from(t))
            for t in Base.metadata.sorted_tables
        }

    def test_only_the_rows_of_the_deleted_group_go(self):
        self.fill("KEEP")
        before = self.counts()
        gone = self.fill("GONE")
        # Every group table is really filled, so a forgotten one shows up here.
        empty = {t for t, n in self.counts().items() if n == 0}
        self.assertEqual(empty - {"source_codes", "maintenance_journal", "burn_counters"}, set())
        delete_group(self.s, gone)
        self.assertEqual(self.counts(), before)

    def test_a_new_group_starts_empty_over_the_leftovers_of_an_old_version(self):
        old = self.fill("OLD")
        self.s.delete(self.s.get(AnalyticalGroup, old))   # what the app did before
        self.s.commit()
        new = create_group(self.s, "NEW")
        self.assertEqual(new.id, old)
        filled = {t for t, n in self.counts().items() if n}
        self.assertEqual(filled, {"analytical_groups", "master_elements"})

    def test_the_panel_warns_about_results_and_deletes_everything(self):
        self.fill("GONE")
        with patch("ui.anainf.group_panel.get_session", self.Session):
            panel = GroupPanel(Mock())
            panel._list.setCurrentRow(0)
            with patch.object(QMessageBox, "question",
                              return_value=QMessageBox.StandardButton.No) as ask:
                panel._on_delete()
            self.assertIn("1 saved analysis result", ask.call_args.args[2])
            self.assertEqual(self.counts()["analytical_groups"], 1)
            with patch.object(QMessageBox, "question",
                              return_value=QMessageBox.StandardButton.Yes):
                panel._on_delete()
        filled = {t for t, n in self.counts().items() if n}
        self.assertEqual(filled, {"master_elements"})
        self.assertEqual(panel._list.count(), 0)


if __name__ == "__main__":
    unittest.main()
