import os
import unittest
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtWidgets import QApplication
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from core.persistence.database import Base
from core.persistence.models import AnalyticalGroup, MasterElement


class AttenuatorAdjustmentUITests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.engine = create_engine("sqlite:///:memory:")
        Base.metadata.create_all(
            self.engine,
            tables=[AnalyticalGroup.__table__, MasterElement.__table__],
        )
        self.session = sessionmaker(bind=self.engine)()
        group = AnalyticalGroup(
            name="LOW_ALLOY_STEEL",
            page_01_source={
                "purge_seq1": "1",
                "source_seq1": "B: Normal Spark",
                "preburn_seq1": "25",
                "integ_seq1": "30",
            },
            page_03_channel=[{"itg": "3", "ele": "C", "seq": "1", "ise_ref": 0}],
            page_02_attenuator={"rows": [{"itg_no": 3, "element": "C", "wavelength": "193.0", "att_value": 7}]},
        )
        self.session.add(group)
        self.session.add(MasterElement(itg_no=3, ele_name="C", wavelength="193.0"))
        self.session.commit()
        self.group_id = group.id

    def tearDown(self):
        self.session.close()
        self.engine.dispose()

    def test_context_loads_only_selected_group_channels(self):
        from ui.adjustment.attenuator_adjustment_page import load_adjustment_context

        context = load_adjustment_context(self.session, self.group_id)

        self.assertEqual([channel["itg"] for channel in context["channels"]], [3])
        self.assertEqual(context["channels"][0]["att_value"], 7)
        self.assertEqual(context["channels"][0]["group_integration_ms"], 3000)
        self.assertEqual(context["channels"][0]["source"], "B: Normal Spark")
        self.assertNotIn("preset", context)

    def test_adjustment_page_shows_manual_guide_without_unit_setting(self):
        from ui.adjustment.attenuator_adjustment_page import AttenuatorAdjustmentPage

        with patch(
            "ui.adjustment.attenuator_adjustment_page.get_session",
            return_value=self.session,
        ):
            page = AttenuatorAdjustmentPage(Mock(), self.group_id, "LOW_ALLOY_STEEL")

        guide = page._guidance_label.text()
        self.assertIn("HPSG-300", guide)
        self.assertIn("HVS", guide)
        self.assertIn("Page 1", guide)
        self.assertFalse(hasattr(page, "change_unit_button"))

    def _page(self):
        from ui.adjustment.attenuator_adjustment_page import AttenuatorAdjustmentPage

        with patch(
            "ui.adjustment.attenuator_adjustment_page.get_session",
            return_value=self.session,
        ):
            return AttenuatorAdjustmentPage(Mock(), self.group_id, "LOW_ALLOY_STEEL")

    def test_controls_are_start_stop_clear_accept_and_no_apply_button(self):
        page = self._page()

        self.assertEqual(
            [page.start_button.text(), page.stop_button.text(),
             page.clear_button.text(), page.accept_button.text()],
            ["Start", "Stop", "Clear", "Accept ATT"],
        )
        self.assertFalse(hasattr(page, "apply_button"))
        self.assertIn("Integration 3 s", page._sequence_label.text())

    def test_changing_att_while_running_is_applied_at_once(self):
        page = self._page()
        page._worker = Mock()

        page.att_spin.setValue(12)

        page._worker.update_att.assert_called_once_with(12)

    def test_changing_channel_clears_readings_and_accept_is_off(self):
        from core.adjustment.service import AdjustmentReading

        page = self._page()
        if page.channel_combo.count() < 2:
            page.channel_combo.addItem("9: XX", {"itg": 9, "ele": "XX", "seq": "1"})
        page._measured_channel = page._selected_channel()
        page._on_reading(AdjustmentReading(1.0, 3, 10, 0.55))

        page.channel_combo.setCurrentIndex(page.channel_combo.count() - 1)

        self.assertEqual(page.readings_table.rowCount(), 0)
        self.assertFalse(page.accept_button.isEnabled())
        self.assertIsNone(page._measured_channel)

    def test_progress_bar_follows_the_phases_of_a_reading(self):
        page = self._page()
        self.assertEqual(page._progress.format(), "Idle")
        page._cycle_total_ms = 10000

        page._on_phase("Setting ATT")
        page._on_phase("Argon purge")

        self.assertIn("Argon purge", page._progress.format())
        self.assertLess(page._progress.value(), 99)

        from core.adjustment.service import AdjustmentReading
        page._on_reading(AdjustmentReading(1.0, 3, 10, 0.4))
        self.assertEqual(page._progress.value(), 100)

        page._on_worker_finished()
        self.assertEqual(page._progress.format(), "Idle")
        self.assertEqual(page._progress.value(), 0)

    def test_buttons_show_what_can_and_cannot_be_used(self):
        from ui.theme import harmonize_widget_tree

        page = self._page()
        harmonize_widget_tree(page)  # the app theme must leave these alone

        self.assertTrue(page.start_button.isEnabled())
        self.assertFalse(page.stop_button.isEnabled())
        self.assertIn("#c0392b", page.stop_button.styleSheet())
        self.assertIn(":disabled", page.stop_button.styleSheet())

        page.stop_button.setEnabled(True)
        page._worker = Mock()
        page._on_stop()

        self.assertFalse(page.stop_button.isEnabled())
        self.assertEqual(page.stop_button.text(), "Stopping...")

        page._worker = None
        page._thread = None
        page._on_worker_finished()
        self.assertEqual(page.stop_button.text(), "Stop")
        self.assertTrue(page.start_button.isEnabled())

    def test_changing_att_while_stopped_sends_nothing(self):
        page = self._page()
        page.att_spin.setValue(12)

        self.assertIsNone(page._worker)

    def test_reading_updates_the_readout_and_clear_erases_it(self):
        from core.adjustment.service import AdjustmentReading

        page = self._page()
        page._on_reading(AdjustmentReading(1.0, 3, 10, 0.55))

        self.assertEqual(page._current_intensity.text(), "0.550")
        self.assertEqual(page._state_label.text(), "In target")
        self.assertEqual(page.readings_table.rowCount(), 1)
        self.assertTrue(page.accept_button.isEnabled())

        page._on_clear()

        self.assertEqual(page.readings_table.rowCount(), 0)
        self.assertEqual(page.graph.history, [])
        self.assertFalse(page.accept_button.isEnabled())

    def test_full_display_stops_the_measurement(self):
        from core.adjustment.service import AdjustmentReading
        from import_data.constants import ATT_ADJUSTMENT_MAX_READINGS

        page = self._page()
        page._worker = Mock()

        for index in range(ATT_ADJUSTMENT_MAX_READINGS):
            page._on_reading(AdjustmentReading(float(index), 3, 10, 0.4))

        page._worker.stop.assert_called_once_with()
        self.assertIn("Display full", page._status.text())

    def test_graph_draws_the_overflow_level_from_the_manual(self):
        from ui.adjustment.adjustment_graph import AdjustmentGraphWidget

        self.assertEqual(AdjustmentGraphWidget().overflow_level, 0.8)

    def test_graph_stores_target_band_and_history_for_rendering(self):
        from ui.adjustment.adjustment_graph import (
            AdjustmentGraphWidget,
            normalized_time_positions,
        )

        graph = AdjustmentGraphWidget()
        graph.set_target_band(0.5, 0.6)
        graph.set_history([(1.0, 0.4), (2.0, 0.55)])

        self.assertEqual(graph.target_band, (0.5, 0.6))
        self.assertEqual(graph.history, [(1.0, 0.4), (2.0, 0.55)])
        self.assertEqual(normalized_time_positions([(1.0, 0.4), (3.0, 0.55)]), [0.0, 1.0])

    def test_adjustment_worker_rejects_out_of_range_att(self):
        from ui.adjustment.attenuator_adjustment_page import AdjustmentWorker

        worker = AdjustmentWorker({}, {"itg": 3, "ele": "C", "seq": "1"}, 10)

        with self.assertRaises(ValueError):
            worker.update_att(64)

    def test_att_changed_during_a_run_is_used_by_the_next_reading(self):
        from core.adjustment.service import AdjustmentReading
        from ui.adjustment.attenuator_adjustment_page import AdjustmentWorker

        worker = AdjustmentWorker({}, {"itg": 3, "ele": "C", "seq": "1"}, 10)
        used = []

        class FakeRunner:
            def __init__(self, controller):
                pass

            def measure_once(self, condition, channel, att_value, on_phase=None):
                used.append(att_value)
                if len(used) == 1:
                    worker.update_att(25)  # operator changes ATT mid-run
                else:
                    worker.stop()
                return AdjustmentReading(1.0, 3, att_value, 0.4)

            def shutdown(self):
                pass

        controller = Mock()
        with patch(
            "ui.adjustment.attenuator_adjustment_page.create_spectrometer_controller",
            return_value=controller,
        ), patch(
            "ui.adjustment.attenuator_adjustment_page.AttenuatorAdjustmentRunner",
            FakeRunner,
        ):
            worker.run()

        self.assertEqual(used, [10, 25])

    def test_adjustment_worker_cleans_up_when_connection_fails(self):
        from ui.adjustment.attenuator_adjustment_page import AdjustmentWorker

        controller = Mock()
        controller.connect.return_value = False
        worker = AdjustmentWorker({}, {"itg": 3, "ele": "C", "seq": "1"}, 10)

        with patch(
            "ui.adjustment.attenuator_adjustment_page.create_spectrometer_controller",
            return_value=controller,
        ):
            worker.run()

        controller.shutdown.assert_called_once_with()
        controller.close.assert_called_once_with()

    def test_navigation_shutdown_waits_for_adjustment_worker(self):
        from ui.adjustment.attenuator_adjustment_page import AttenuatorAdjustmentPage

        page = Mock()
        page._worker = Mock()
        page._thread = Mock()

        AttenuatorAdjustmentPage.shutdown_for_navigation(page)

        page._worker.stop.assert_called_once_with()
        page._thread.quit.assert_called_once_with()
        page._thread.wait.assert_called_once_with(2000)

    def test_main_window_requires_group_for_adjustment(self):
        from ui.main_window import MainWindow

        main_window = MainWindow.__new__(MainWindow)
        main_window.action_attenuator_adjustment = Mock()
        main_window._set_active_menu = Mock()
        main_window._get_current_group = Mock(return_value=(None, None))
        main_window._warn_no_group = Mock()

        MainWindow._open_attenuator_adjustment(main_window)

        main_window._warn_no_group.assert_called_once_with()


if __name__ == "__main__":
    unittest.main()
