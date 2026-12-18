import unittest

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from core.analysis.matrix_correction_service import (
    build_matrix_samples,
    calculate_matrix_coefficient,
    calculate_matrix_fit,
    predict_matrix_multi,
)
from core.persistence.database import Base
from core.persistence.models import (
    AnalyticalGroup,
    WorkingCurve,
    WorkingCurveCoefficient,
    WorkingCurveMeasurement,
    WorkingStandard,
    WorkingStandardValue,
)
from core.persistence.working_curve_repository import save_point_flag

# C0, C1, C2 of six standards; C1 and C2 rise together
ROWS = [(1.0, 0.5, 0.20), (2.0, 1.1, 0.35), (3.0, 1.4, 0.60),
        (4.0, 2.1, 0.75), (5.0, 2.4, 1.05), (6.0, 3.1, 1.15)]
L1, L2, D1 = 0.5, 0.3, 0.02


def samples(model):
    result = []
    for index, (c0, c1, c2) in enumerate(ROWS):
        sample = {"sample": f"S{index + 1}", "c0": c0, "contents": {"C1": c1, "C2": c2}}
        sample["true"] = model(c0, c1, c2)
        result.append(sample)
    return result


class JointFitTests(unittest.TestCase):
    def test_two_overlap_elements_are_recovered_exactly(self):
        fit = calculate_matrix_fit(
            samples(lambda c0, c1, c2: c0 + L1 * c1 + L2 * c2),
            [{"element": "C1", "type": "L"}, {"element": "C2", "type": "L"}],
        )
        by_element = {c["element"]: c["coefficient"] for c in fit["coefficients"]}
        self.assertAlmostEqual(by_element["C1"], L1)
        self.assertAlmostEqual(by_element["C2"], L2)
        self.assertAlmostEqual(fit["sd"], 0.0, places=9)

    def test_one_at_a_time_fits_are_wrong_when_elements_move_together(self):
        data = samples(lambda c0, c1, c2: c0 + L1 * c1 + L2 * c2)
        singles = []
        for key in ("C1", "C2"):
            pairs = [{"sample": s["sample"], "c0": s["c0"], "true": s["true"],
                      "interfering": s["contents"][key]} for s in data]
            singles.append(calculate_matrix_coefficient(pairs, "L")["coefficient"])
        self.assertGreater(abs(singles[0] - L1), 0.05)
        self.assertGreater(abs(singles[1] - L2), 0.5)

    def test_l_and_d_terms_are_solved_together(self):
        data = samples(lambda c0, c1, c2: c0 * (1 + D1 * c2) + L1 * c1)
        terms = [{"element": "C1", "type": "L"}, {"element": "C2", "type": "D"}]
        fit = calculate_matrix_fit(data, terms)
        values = {(c["element"], c["type"]): c["coefficient"] for c in fit["coefficients"]}
        self.assertAlmostEqual(values[("C1", "L")], L1)
        self.assertAlmostEqual(values[("C2", "D")], D1)
        # the corrected content follows C = C0 (1 + sum d Cj) + sum l Cj
        point = fit["points"][2]
        self.assertAlmostEqual(
            predict_matrix_multi(data[2], terms, [L1, D1]), point["true"]
        )

    def test_sd_uses_n_minus_1_like_the_manual(self):
        data = samples(lambda c0, c1, c2: c0 + L1 * c1 + (0.1 if c0 > 3 else -0.1))
        fit = calculate_matrix_fit(data, [{"element": "C1", "type": "L"}])
        ss = sum(p["residual"] ** 2 for p in fit["points"])
        self.assertAlmostEqual(fit["sd"], (ss / 5) ** 0.5)

    def test_few_standards_for_many_coefficients_warn(self):
        fit = calculate_matrix_fit(
            samples(lambda c0, c1, c2: c0 + L1 * c1 + L2 * c2),
            [{"element": "C1", "type": "L"}, {"element": "C2", "type": "L"}],
        )
        self.assertIn("6 to 10 times", fit["warnings"][0])

    def test_rejects_bad_input(self):
        data = samples(lambda c0, c1, c2: c0 + L1 * c1)
        with self.assertRaisesRegex(ValueError, "at least one"):
            calculate_matrix_fit(data, [])
        with self.assertRaisesRegex(ValueError, "L or D"):
            calculate_matrix_fit(data, [{"element": "C1", "type": "X"}])
        with self.assertRaisesRegex(ValueError, "once"):
            calculate_matrix_fit(data, [{"element": "C1", "type": "L"}, {"element": "C1", "type": "L"}])
        with self.assertRaisesRegex(ValueError, "more than 1"):
            calculate_matrix_fit(data[:1], [{"element": "C1", "type": "L"}])

    def test_elements_that_cannot_be_separated_are_reported(self):
        data = samples(lambda c0, c1, c2: c0 + L1 * c1)
        for sample in data:
            sample["contents"]["C2"] = 2 * sample["contents"]["C1"]   # exactly proportional
        with self.assertRaisesRegex(ValueError, "cannot be separated"):
            calculate_matrix_fit(
                data, [{"element": "C1", "type": "L"}, {"element": "C2", "type": "L"}]
            )


class BuildSamplesTests(unittest.TestCase):
    def setUp(self):
        engine = create_engine("sqlite://")
        Base.metadata.create_all(engine)
        self.Session = sessionmaker(bind=engine)
        with self.Session() as s:
            group = AnalyticalGroup(name="g", page_03_channel=[])
            s.add(group)
            s.flush()
            curve = WorkingCurve(analytical_group_id=group.id, element_key="FE",
                                 name="Fe linear", curve_type="linear", status="active")
            curve.coefficients.append(WorkingCurveCoefficient(c=2.0))
            s.add(curve)
            for name, intensity, fe, cu, mo in [
                ("STD1", 4.0, 8.0, 1.0, 0.5), ("STD2", 9.0, 18.0, 2.0, 0.4),
                ("STD3", 6.0, 12.0, 3.0, None), ("STD4", 7.0, 14.0, 1.5, 0.2),
            ]:
                standard = WorkingStandard(analytical_group_id=group.id, sample_name=name)
                values = [WorkingStandardValue(element_key="FE", known_value=fe),
                          WorkingStandardValue(element_key="CU", known_value=cu)]
                if mo is not None:
                    values.append(WorkingStandardValue(element_key="MO", known_value=mo))
                standard.values.extend(values)
                s.add(standard)
                s.flush()
                s.add(WorkingCurveMeasurement(analytical_group_id=group.id, standard_id=standard.id,
                                              element_key="FE", corrected_intensity=intensity, burn_count=3))
            s.commit()
            self.group_id = group.id

    def build(self, interfering=("Cu", "Mo")):
        with self.Session() as s:
            return build_matrix_samples(s, self.group_id, "Fe", list(interfering))

    def test_c0_comes_from_the_active_curve_and_every_matrix_content_is_carried(self):
        result = self.build(("Cu",))
        first = result["samples"][0]
        self.assertEqual((first["sample"], first["c0"]), ("STD1", 8.0))
        self.assertEqual(first["contents"], {"CU": 1.0})
        self.assertEqual(len(result["samples"]), 4)

    def test_a_standard_missing_a_matrix_content_is_skipped_and_named(self):
        result = self.build()
        self.assertEqual([s["sample"] for s in result["samples"]], ["STD1", "STD2", "STD4"])
        self.assertEqual(result["skipped"], [{"sample": "STD3", "reason": "missing content"}])

    def test_flags_star_and_slash_leave_the_matrix_but_dash_dash_and_tilde_stay(self):
        with self.Session() as s:
            save_point_flag(s, self.group_id, "FE", "STD1", "*")
            save_point_flag(s, self.group_id, "FE", "STD2", "/")
            save_point_flag(s, self.group_id, "FE", "STD3", "--")
            save_point_flag(s, self.group_id, "FE", "STD4", "~")
        result = self.build(("Cu",))
        self.assertEqual([s["sample"] for s in result["samples"]], ["STD3", "STD4"])
        self.assertEqual(
            [(e["sample"], e["flag"]) for e in result["skipped"]],
            [("STD1", "*"), ("STD2", "/")],
        )


if __name__ == "__main__":
    unittest.main()
