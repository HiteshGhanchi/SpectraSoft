import unittest

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from core.adjustment.service import (
    AdjustmentHistory,
    AttenuatorAdjustmentRunner,
    classify_intensity,
    group_integration_ms,
    is_in_target,
    save_group_att,
    update_group_att_rows,
    validate_adjustment_channel,
)
from core.persistence.database import Base
from core.persistence.models import AnalyticalGroup
from import_data.constants import ADC_MAX_VALUE


class FakeController:
    def __init__(self, readings=None, fail_at=None):
        self.calls = []
        self.readings = readings or {"C": 2048}
        self.fail_at = fail_at

    def _ok(self, name, *args):
        self.calls.append((name, *args))
        return self.fail_at != name

    def reset(self):
        return self._ok("reset")

    def argon_purge(self, purge_sec):
        return self._ok("argon_purge", purge_sec)

    def prespark(self, source_code, preburn_ms):
        return self._ok("prespark", source_code, preburn_ms)

    def integrate(self, integ_ms, elements):
        self.calls.append(("integrate", integ_ms, elements))
        if self.fail_at == "integrate":
            return {}
        return self.readings

    def set_attenuator(self, itg_no, att_value):
        return self._ok("set_attenuator", itg_no, att_value)

    def shutdown(self):
        return self._ok("shutdown")


class AttenuatorAdjustmentServiceTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite:///:memory:")
        Base.metadata.create_all(self.engine, tables=[AnalyticalGroup.__table__])
        self.session = sessionmaker(bind=self.engine)()
        self.group = AnalyticalGroup(
            name="TEST",
            page_02_attenuator={
                "rows": [
                    {"itg_no": 4, "element": "SI", "wavelength": "212.4", "att_value": 9}
                ]
            },
        )
        self.session.add(self.group)
        self.session.commit()
        self.session.refresh(self.group)

    def tearDown(self):
        self.session.close()
        self.engine.dispose()

    def test_measure_once_reports_each_phase_in_order(self):
        from core.adjustment.service import plan_phases

        condition = {"purge_seq1": "30", "source_seq1": "9: Normal Spark",
                     "preburn_seq1": "30", "integ_seq1": "40"}
        channel = {"itg": 3, "ele": "C", "seq": "1"}
        phases = []

        AttenuatorAdjustmentRunner(FakeController()).measure_once(
            condition, channel, 10, on_phase=phases.append
        )

        self.assertEqual(
            phases,
            ["Setting ATT", "Reset", "Argon purge", "Pre-burn", "Integrating", "Reading"],
        )
        planned = plan_phases(condition, channel)
        self.assertEqual([name for name, _ms in planned], phases)
        self.assertEqual(planned[2][1], 3000)  # purge 30 x0.1 s
        self.assertEqual(planned[4][1], 4000 + 1000)  # integration 4 s + pulse

    def test_channel_validation_requires_itg_element_and_sequence(self):
        self.assertEqual(
            validate_adjustment_channel({"itg": "3", "ele": "C", "seq": "1"}),
            (True, ""),
        )
        valid, message = validate_adjustment_channel({"itg": "", "ele": "C", "seq": "1"})
        self.assertFalse(valid)
        self.assertIn("ITG", message)

    def test_att_rows_replace_only_the_selected_itg(self):
        page_data = {
            "rows": [
                {"itg_no": 3, "element": "C", "wavelength": "193.0", "att_value": 7},
                {"itg_no": 4, "element": "SI", "wavelength": "212.4", "att_value": 9},
            ]
        }

        updated = update_group_att_rows(
            page_data,
            {"itg": 3, "ele": "C", "wavelength": "193.0"},
            22,
        )

        self.assertEqual(updated["rows"][0]["att_value"], 22)
        self.assertEqual(updated["rows"][1]["att_value"], 9)

    def test_save_group_att_persists_only_the_accepted_channel_value(self):
        save_group_att(
            self.session,
            self.group.id,
            {"itg": 3, "ele": "C", "wavelength": "193.0"},
            22,
        )

        saved = self.session.get(AnalyticalGroup, self.group.id)
        self.assertEqual(saved.page_02_attenuator["rows"][0]["att_value"], 9)
        self.assertEqual(saved.page_02_attenuator["rows"][1]["att_value"], 22)

    def test_history_records_att_change_markers(self):
        history = AdjustmentHistory()
        history.add(1.0, 10, 0.40)
        history.add(2.0, 10, 0.52)
        history.add(3.0, 12, 0.58)

        self.assertEqual(len(history.readings), 3)
        self.assertEqual(history.att_markers, [(1.0, 10), (3.0, 12)])

    def test_runner_uses_semantic_controller_and_normalizes_adc(self):
        controller = FakeController()
        runner = AttenuatorAdjustmentRunner(controller)

        reading = runner.measure_once(
            {
                "purge_seq1": "1",
                "source_seq1": "B: Normal Spark",
                "preburn_seq1": "25",
                "integ_seq1": "150",
            },
            {"itg": 3, "ele": "C", "seq": "1"},
            22,
        )

        self.assertEqual(reading.itg_no, 3)
        self.assertEqual(reading.att_value, 22)
        self.assertAlmostEqual(reading.intensity, 2048 / ADC_MAX_VALUE)
        self.assertEqual(controller.calls[0], ("set_attenuator", 3, 22))
        self.assertIn(("prespark", 0xB, 2500), controller.calls)
        # Integration time comes from the group's Page 1, not a unit preset.
        self.assertIn(("integrate", 15000, [{"itg": 3, "ele": "C"}]), controller.calls)

    def test_runner_failure_shuts_down_and_does_not_return_reading(self):
        controller = FakeController(fail_at="integrate")
        runner = AttenuatorAdjustmentRunner(controller)

        with self.assertRaises(RuntimeError):
            runner.measure_once(
                {"purge_seq1": "1", "source_seq1": "1: Normal", "preburn_seq1": "25", "integ_seq1": "40"},
                {"itg": 3, "ele": "C", "seq": "1"},
                22,
            )

        self.assertIn(("shutdown",), controller.calls)

    def test_runner_refuses_sequence_without_page1_integration_time(self):
        controller = FakeController()
        runner = AttenuatorAdjustmentRunner(controller)

        with self.assertRaisesRegex(ValueError, "Page 1 has no integration time for SEQ 2"):
            runner.measure_once(
                {"purge_seq1": "1", "integ_seq1": "40", "integ_seq2": "0"},
                {"itg": 3, "ele": "C", "seq": "2"},
                22,
            )

        self.assertEqual(controller.calls, [])

    def test_classify_intensity_uses_manual_target_and_overflow(self):
        self.assertEqual(classify_intensity(0.30)[0], "low")
        self.assertEqual(classify_intensity(0.50)[0], "target")
        self.assertEqual(classify_intensity(0.60)[0], "target")
        self.assertEqual(classify_intensity(0.70)[0], "high")
        self.assertEqual(classify_intensity(0.80)[0], "overflow")
        self.assertEqual(classify_intensity(1.00)[0], "overflow")

    def test_group_integration_ms_reads_page1_sequence(self):
        self.assertEqual(group_integration_ms({"integ_seq3": "150"}, "3"), 15000)

    def test_target_band_is_manual_0_5_to_0_6(self):
        self.assertTrue(is_in_target(0.5))
        self.assertTrue(is_in_target(0.6))
        self.assertFalse(is_in_target(0.49))
        self.assertFalse(is_in_target(0.61))


if __name__ == "__main__":
    unittest.main()
