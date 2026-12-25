import os
import unittest
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtWidgets import QApplication, QMessageBox
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from core.maintenance.emission_counter import BurnCounts, count_burn, read_counts
from core.maintenance.models import MaintenanceJournalEntry
from core.maintenance.service import MaintenanceService
from core.persistence.database import Base
from ui.maintenance.maintenance_page import MaintenancePage

_app = QApplication.instance() or QApplication([])
ASK = "ui.maintenance.maintenance_page.QMessageBox.question"


class MaintenancePageTests(unittest.TestCase):
    def setUp(self):
        engine = create_engine("sqlite://")
        Base.metadata.create_all(engine, tables=[MaintenanceJournalEntry.__table__])
        self.addCleanup(engine.dispose)
        self.service = MaintenanceService(sessionmaker(bind=engine))
        for _ in range(3):
            count_burn()

    def page(self, operator="Asha"):
        page = MaintenancePage(self.service)
        page.operator_edit.setText(operator)
        return page

    def test_waste_discharge_resets_an_and_not_tan(self):
        page = self.page()
        page.operation_combo.setCurrentText("Waste Discharge")
        page.notes_edit.setText("5 burns")
        page.record_button.click()
        self.assertEqual(read_counts(), BurnCounts(0, 3))
        self.assertEqual([page.table.item(0, c).text() for c in (1, 2, 3)],
                         ["Waste Discharge", "Asha", "5 burns"])
        entry = self.service.recent_entries()[0]
        self.assertFalse(entry.hardware_performed)

    def test_other_maintenance_leaves_the_counters(self):
        page = self.page()
        page.operation_combo.setCurrentText("Lamp Test")
        page.record_button.click()
        self.assertEqual(read_counts(), BurnCounts(3, 3))

    def test_tan_clear_asks_and_resets_tan_only(self):
        page = self.page()
        with patch(ASK, return_value=QMessageBox.StandardButton.No):
            page.clear_button.click()
        self.assertEqual(read_counts(), BurnCounts(3, 3))
        with patch(ASK, return_value=QMessageBox.StandardButton.Yes):
            page.clear_button.click()
        self.assertEqual(read_counts(), BurnCounts(3, 0))
        self.assertEqual(page.table.item(0, 3).text(), "TAN was 3")

    def test_operator_is_required(self):
        page = self.page(operator=" ")
        page.record_button.click()
        self.assertEqual(page.table.rowCount(), 0)
        self.assertIn("operator", page.status_label.text())

    def test_electrode_is_due_after_300_burns(self):
        page = self.page()
        self.assertIn("due in 297", page.electrode_label.text())
        for _ in range(297):
            count_burn()
        page = self.page()
        self.assertIn("now", page.electrode_label.text())


class WorkerCountsBurnsTests(unittest.TestCase):
    def run_worker(self, sequence):
        from core.analysis import analysis_worker as module

        worker = module.AnalysisWorker(1, {}, controller_factory=Mock())
        worker._load_group_data = lambda: {"page_03_channel": []}
        with patch.object(module, "SequenceEngine", return_value=Mock(
            execute_full_sequence=sequence)), patch.object(
                module, "run_blocked_reason", return_value=None):
            worker.run()

    def test_each_finished_burn_counts_once_and_a_failed_one_does_not(self):
        self.run_worker(Mock(return_value={}))
        self.assertEqual(read_counts(), BurnCounts(1, 1))
        self.run_worker(Mock(side_effect=RuntimeError("no answer")))
        self.assertEqual(read_counts(), BurnCounts(1, 1))


if __name__ == "__main__":
    unittest.main()
