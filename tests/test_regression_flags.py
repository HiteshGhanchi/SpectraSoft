import unittest

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from core.analysis.working_curve_service import (
    fit_polynomial,
    normalize_flag,
    used_in_curve,
    used_in_matrix,
)
from core.persistence.database import Base
from core.persistence.models import AnalyticalGroup
from core.persistence.working_curve_repository import load_point_flags, save_point_flag


class FlagRuleTests(unittest.TestCase):
    def test_manual_table_of_flag_marks(self):
        # manual 7.3 (5): mark -> (working curve, matrix correction)
        expected = {"": (True, True), "~": (True, True), "--": (False, True),
                    "/": (True, False), "*": (False, False)}
        for mark, (curve, matrix) in expected.items():
            self.assertEqual((used_in_curve(mark), used_in_matrix(mark)), (curve, matrix), mark)

    def test_unknown_mark_counts_as_blank(self):
        self.assertEqual(normalize_flag("x"), "")
        self.assertTrue(used_in_curve("x"))


class StandardDeviationTests(unittest.TestCase):
    def test_sd_divides_by_n_minus_1_like_the_manual(self):
        points = [{"intensity": i, "chemical": c}
                  for i, c in ((1, 1.0), (2, 2.5), (3, 2.5), (4, 4.0))]
        fit = fit_polynomial(points, 1)
        residual_sum = sum(r * r for r in fit["residuals"])
        self.assertAlmostEqual(fit["sd"], (residual_sum / 3) ** 0.5)
        self.assertGreater(fit["sd"], fit["rmse"])

    def test_exact_line_has_zero_sd(self):
        points = [{"intensity": i, "chemical": 0.5 * i + 2} for i in (100, 200, 300)]
        fit = fit_polynomial(points, 1)
        self.assertAlmostEqual(fit["coefficients"]["c"], 0.5)
        self.assertAlmostEqual(fit["sd"], 0.0, places=9)


class FlagStorageTests(unittest.TestCase):
    def setUp(self):
        engine = create_engine("sqlite://")
        Base.metadata.create_all(engine)
        self.Session = sessionmaker(bind=engine)
        with self.Session() as s:
            s.add(AnalyticalGroup(id=1, name="g", page_05_wc_measurements={"measurements": [{"sample": "S1"}]}))
            s.commit()

    def test_flags_are_saved_and_keep_the_measurements(self):
        with self.Session() as s:
            save_point_flag(s, 1, "TI", "s6", "--")
        with self.Session() as s:
            self.assertEqual(load_point_flags(s, 1), {"TI": {"S6": "--"}})
            data = s.get(AnalyticalGroup, 1).page_05_wc_measurements
            self.assertEqual(data["measurements"], [{"sample": "S1"}])

    def test_a_second_flag_does_not_replace_the_first(self):
        with self.Session() as s:
            save_point_flag(s, 1, "TI", "S6", "--")
            save_point_flag(s, 1, "TI", "S5", "*")
            save_point_flag(s, 1, "SI#2", "S6", "/")
        with self.Session() as s:
            self.assertEqual(
                load_point_flags(s, 1),
                {"TI": {"S6": "--", "S5": "*"}, "SI#2": {"S6": "/"}},
            )

    def test_blank_removes_the_flag(self):
        with self.Session() as s:
            save_point_flag(s, 1, "TI", "S6", "--")
            save_point_flag(s, 1, "TI", "S6", "")
        with self.Session() as s:
            self.assertEqual(load_point_flags(s, 1), {})


if __name__ == "__main__":
    unittest.main()
