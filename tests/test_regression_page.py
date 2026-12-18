import os
import unittest
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtWidgets import QApplication
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from core.persistence.database import Base
from core.persistence.models import AnalyticalGroup, WorkingCurve
from core.persistence.working_curve_repository import (
    load_point_flags,
    upsert_measurement,
    upsert_standard,
)
from ui.regression.regression_calculation_page import RegressionCalculationPage

_APP = QApplication.instance() or QApplication([])

CHANNELS = [
    {"ar_no": 1, "itg": 17, "ele": "TI", "name": "TI"},
    {"ar_no": 2, "itg": 3, "ele": "SI", "name": "SI"},
    {"ar_no": 3, "itg": 3, "ele": "SI", "name": "SI"},
]
# five points on C = 0.5 I + 2, and S6 which is wrong
POINTS = [("S1", 100, 52), ("S2", 200, 102), ("S3", 300, 152),
          ("S4", 400, 202), ("S5", 500, 252), ("S6", 600, 100)]


class RegressionPageTests(unittest.TestCase):
    def setUp(self):
        engine = create_engine("sqlite://")
        Base.metadata.create_all(engine)
        self.Session = sessionmaker(bind=engine)
        with self.Session() as s:
            s.add(AnalyticalGroup(id=1, name="g", page_03_channel=CHANNELS))
            s.commit()
            for name, intensity, content in POINTS:
                upsert_standard(s, 1, name, {"TI": content})
                upsert_measurement(s, 1, name, {"TI": intensity}, 3)
        patcher = patch("ui.regression.regression_calculation_page.get_session", self.Session)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.page = RegressionCalculationPage(Mock(), 1, "g")
        self.messages = []
        self.page._show_msg = lambda title, text, icon=None: self.messages.append((title, text))

    def curve_row(self, degree):
        t = self.page.curve_table
        return [t.item(degree - 1, c).text() for c in range(t.columnCount())]

    def test_elements_show_ar_itg_ele_and_name_in_page_3_order(self):
        combo = self.page.element_combo
        self.assertEqual(combo.itemText(0), "AR-No. 1  |  ITG 17  |  ELE TI  |  NAME TI")
        self.assertEqual(combo.count(), 3)
        self.page._step_element(1)
        self.assertIn("AR-No. 2", combo.currentText())

    def test_all_three_curves_are_shown_with_sd(self):
        self.assertEqual(self.curve_row(1)[0], "Linear")
        self.assertEqual(self.curve_row(2)[0], "Quadratic")
        self.assertEqual(self.curve_row(3)[0], "Cubic")
        self.assertEqual(self.curve_row(1)[5], "62.33855")   # S.D. with the bad point
        self.assertEqual(self.curve_row(1)[6], "6")

    def test_flagging_the_bad_point_gives_the_exact_curve_and_is_saved(self):
        table = self.page.table
        row = [table.item(r, 0).text() for r in range(table.rowCount())].index("S6")
        combo = table.cellWidget(row, self.page.COL_FLAG)
        combo.setCurrentIndex(combo.findData("--"))

        self.assertEqual(self.curve_row(1)[3:6], ["0.5000000000", "2.0000000000", "0.00000"])
        self.assertEqual(self.curve_row(1)[6], "5")
        self.assertIn("5 of 6", self.page.points_label.text())
        with self.Session() as s:
            self.assertEqual(load_point_flags(s, 1), {"TI": {"S6": "--"}})

    def test_slash_keeps_the_point_in_the_curve(self):
        table = self.page.table
        row = [table.item(r, 0).text() for r in range(table.rowCount())].index("S6")
        combo = table.cellWidget(row, self.page.COL_FLAG)
        combo.setCurrentIndex(combo.findData("/"))
        self.assertEqual(self.curve_row(1)[6], "6")

    def test_flags_come_back_when_the_page_is_opened_again(self):
        table = self.page.table
        row = [table.item(r, 0).text() for r in range(table.rowCount())].index("S6")
        combo = table.cellWidget(row, self.page.COL_FLAG)
        combo.setCurrentIndex(combo.findData("*"))

        again = RegressionCalculationPage(Mock(), 1, "g")
        self.assertEqual(again.curve_table.item(0, 6).text(), "5")

    def test_a_tiny_negative_coefficient_never_shows_as_minus_zero(self):
        text = RegressionCalculationPage._coefficient_text
        self.assertEqual(text(-1e-14), "0.0000000000")
        self.assertEqual(text(-0.25), "-0.2500000000")

    def test_clicking_a_curve_row_selects_that_degree(self):
        self.page.curve_table.selectRow(2)
        self.assertEqual(self.page.degree_combo.currentText(), "3")
        self.assertIn("Cubic", self.page.coeff_label.text())

    def test_filing_uses_the_flags_and_the_selected_curve_and_stays_inactive(self):
        table = self.page.table
        row = [table.item(r, 0).text() for r in range(table.rowCount())].index("S6")
        combo = table.cellWidget(row, self.page.COL_FLAG)
        combo.setCurrentIndex(combo.findData("--"))

        self.page._on_file_current()

        with self.Session() as s:
            curve = s.query(WorkingCurve).filter_by(element_key="TI").one()
            c = curve.coefficients[0]
            self.assertEqual((curve.status, curve.point_count), ("inactive", 5))
            self.assertAlmostEqual(c.c, 0.5)
            self.assertAlmostEqual(c.d, 2.0)
        self.assertEqual(self.curve_row(1)[0], "Linear  F")
        self.assertIn("inactive", self.messages[-1][1])

    def test_too_few_unflagged_points_says_so_and_files_nothing(self):
        for sample in ("S2", "S3", "S4", "S5", "S6"):
            table = self.page.table
            row = [table.item(r, 0).text() for r in range(table.rowCount())].index(sample)
            combo = table.cellWidget(row, self.page.COL_FLAG)
            combo.setCurrentIndex(combo.findData("*"))

        self.page._on_file_current()

        with self.Session() as s:
            self.assertEqual(s.query(WorkingCurve).filter_by(element_key="TI").count(), 0)
        self.assertEqual(self.messages[-1][0], "Regression Failed")
        self.assertIn("flagged", self.messages[-1][1])


if __name__ == "__main__":
    unittest.main()
