import os
import unittest
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QApplication
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from core.persistence.database import Base
from core.persistence.matrix_correction_repository import (
    activate_matrix_correction,
    create_matrix_candidate,
)
from core.persistence.models import (
    AnalyticalGroup,
    MatrixCorrection,
    WorkingCurve,
    WorkingCurveCoefficient,
    WorkingCurveMeasurement,
    WorkingStandard,
    WorkingStandardValue,
)
from core.persistence.working_curve_repository import save_point_flag
from ui.regression.matrix_calculation_page import MatrixCalculationPage

_APP = QApplication.instance() or QApplication([])

CHANNELS = [
    {"name": "Fe", "ele": "FE", "itg": "1"},
    {"name": "Cu", "ele": "CU", "itg": "2"},
    {"name": "Mo", "ele": "MO", "itg": "3"},
]
# C0, Cu, Mo of six standards; Cu and Mo rise together. true Fe = C0 + 0.5 Cu + 0.3 Mo
ROWS = [(1.0, 0.5, 0.20), (2.0, 1.1, 0.35), (3.0, 1.4, 0.60),
        (4.0, 2.1, 0.75), (5.0, 2.4, 1.05), (6.0, 3.1, 1.15)]


class MatrixPageMultiTests(unittest.TestCase):
    def setUp(self):
        engine = create_engine("sqlite://")
        Base.metadata.create_all(engine)
        self.Session = sessionmaker(bind=engine)
        with self.Session() as s:
            group = AnalyticalGroup(name="g", page_03_channel=CHANNELS)
            s.add(group)
            s.flush()
            curve = WorkingCurve(analytical_group_id=group.id, element_key="FE",
                                 name="Fe linear", curve_type="linear", status="active")
            curve.coefficients.append(WorkingCurveCoefficient(c=1.0))
            s.add(curve)
            for index, (c0, cu, mo) in enumerate(ROWS):
                standard = WorkingStandard(analytical_group_id=group.id, sample_name=f"S{index + 1}")
                standard.values.extend([
                    WorkingStandardValue(element_key="FE", known_value=c0 + 0.5 * cu + 0.3 * mo),
                    WorkingStandardValue(element_key="CU", known_value=cu),
                    WorkingStandardValue(element_key="MO", known_value=mo),
                ])
                s.add(standard)
                s.flush()
                s.add(WorkingCurveMeasurement(analytical_group_id=group.id, standard_id=standard.id,
                                              element_key="FE", corrected_intensity=c0, burn_count=3))
            s.commit()
            self.group_id = group.id
        patcher = patch("ui.regression.matrix_calculation_page.get_session", self.Session)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.page = MatrixCalculationPage(Mock(), self.group_id, "g")
        self.messages = []
        self.page._show_msg = lambda title, text, icon=None: self.messages.append((title, text))

    def tick(self, name, kind="L"):
        table = self.page.elem_table
        for row in range(table.rowCount()):
            if table.item(row, self.page.COL_NAME).text() == name:
                table.item(row, self.page.COL_USE).setCheckState(Qt.CheckState.Checked)
                table.cellWidget(row, self.page.COL_TYPE).setCurrentText(kind)
                return
        self.fail(f"{name} not listed")

    def coefficients(self):
        t = self.page.coeff_table
        return {t.item(r, 3).text(): float(t.item(r, 5).text()) for r in range(t.rowCount())}

    def test_target_lists_ar_itg_ele_name_and_every_other_element_as_a_candidate(self):
        self.assertEqual(self.page.target_combo.count(), 3)
        t = self.page.elem_table
        self.assertEqual(t.rowCount(), 2)
        self.assertEqual([t.item(r, 3).text() for r in range(2)], ["CU", "MO"])
        self.assertEqual(self.page.elem_table.horizontalHeaderItem(1).text(), "AR-No.")

    def test_both_matrix_elements_are_fitted_together_and_recovered_exactly(self):
        self.tick("Cu")
        self.tick("Mo")
        self.page._on_calculate()

        found = self.coefficients()
        self.assertAlmostEqual(found["Cu"], 0.5, places=6)
        self.assertAlmostEqual(found["Mo"], 0.3, places=6)
        self.assertIn("S.D. = 0.000000", self.page.result_label.text())

    def test_samples_table_shows_cal_cont_and_r_value(self):
        self.tick("Cu")
        self.tick("Mo")
        self.page._on_calculate()

        t = self.page.table
        headers = [t.horizontalHeaderItem(c).text() for c in range(t.columnCount())]
        self.assertEqual(headers, ["Sample", "FLAG", "C0", "CONT.", "CU", "MO", "CAL. CONT.", "R. VALUE"])
        first = [t.item(0, c).text() for c in range(t.columnCount())]
        self.assertEqual(first[0], "S1")
        self.assertEqual(float(first[6]), float(first[3]))           # CAL. CONT. = CONT.
        self.assertAlmostEqual(float(first[7]), 0.0, places=6)       # R. VALUE
        self.assertFalse(first[7].startswith("-"))

    def test_flagged_standards_are_left_out_and_named(self):
        with self.Session() as s:
            save_point_flag(s, self.group_id, "FE", "S6", "*")
            save_point_flag(s, self.group_id, "FE", "S5", "--")      # stays in the matrix
        self.tick("Cu")

        self.assertEqual(self.page.table.rowCount(), 5)
        self.assertIn("S6 (flagged *)", self.page.points_label.text())

    def test_a_tiny_residual_never_shows_as_minus_zero(self):
        self.assertEqual(MatrixCalculationPage._number(-1e-12), "0.000000")
        self.assertEqual(MatrixCalculationPage._number(-0.5), "-0.500000")

    def test_nothing_is_calculated_without_a_matrix_element(self):
        self.page._on_calculate()
        self.assertEqual(self.messages[-1][0], "Missing Selection")

    def test_filing_makes_one_inactive_candidate_per_matrix_element(self):
        self.tick("Cu")
        self.tick("Mo", "D")
        self.page._on_file_to_page6()

        with self.Session() as s:
            rows = s.query(MatrixCorrection).all()
            self.assertEqual(
                sorted((r.interfering_element_key, r.correction_type, r.status) for r in rows),
                [("CU", "L", "inactive"), ("MO", "D", "inactive")],
            )
        self.assertIn("2 matrix coefficient", self.messages[-1][1])

    def test_registered_elements_are_pre_selected_for_the_target(self):
        with self.Session() as s:
            row = create_matrix_candidate(s, self.group_id, "FE", "MO", "D", 0.01)
            activate_matrix_correction(s, row.id)

        again = MatrixCalculationPage(Mock(), self.group_id, "g")
        terms = again._selected_terms()
        self.assertEqual(terms, [{"element": "Mo", "type": "D"}])


if __name__ == "__main__":
    unittest.main()
