"""Chemical Standards page (manual 7.1): layout, checks, saving, CSV."""

import os
import tempfile
import unittest
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtWidgets import QApplication, QFileDialog
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from core.persistence.database import Base
from core.persistence.models import AnalyticalGroup, WorkingCurveMeasurement
from core.persistence.working_curve_repository import (
    list_standards,
    load_point_flags,
    migrate_working_curve_json,
    save_point_flag,
    sync_standards,
    upsert_measurement,
)
from ui.regression.chemical_standards_page import ChemicalStandardsPage, content_text

_APP = QApplication.instance() or QApplication([])

CHANNELS = [
    {"ar_no": 1, "itg": "17", "ele": "TI", "name": "TI"},
    {"ar_no": 2, "itg": "12", "ele": "MO", "name": "Mo"},
    {"ar_no": 3, "itg": "6", "ele": "P", "name": "P"},
    {"ar_no": 4, "itg": "6", "ele": "P", "name": "P"},
]
NAME, TI, MO, P3, P4 = range(5)


class PageCase(unittest.TestCase):
    def setUp(self):
        engine = create_engine("sqlite://")
        Base.metadata.create_all(engine)
        self.addCleanup(engine.dispose)
        self.Session = sessionmaker(bind=engine)
        with self.Session() as s:
            group = AnalyticalGroup(name="g", page_03_channel=CHANNELS)
            s.add(group)
            s.commit()
            self.group_id = group.id
        patcher = patch("ui.regression.chemical_standards_page.get_session", self.Session)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.page = self.open()

    def open(self):
        page = ChemicalStandardsPage(Mock(), self.group_id, "g")
        self.messages, self.questions, self.answer = [], [], True
        page._show_msg = lambda title, text, icon=None: self.messages.append((title, text))
        page._show_question = lambda title, text: self.questions.append(title) or self.answer
        return page

    def put(self, row, col, text):
        self.page.table.item(row, col).setText(text)

    def column(self, col):
        return [self.page._cell_text(r, col) for r in range(self.page.table.rowCount())]

    def names(self):
        return self.column_names(self.page)

    @staticmethod
    def column_names(page):
        return [page._cell_text(NAME, c) for c in range(page.table.columnCount())]

    def register(self, *entries):
        """Type the standards into a new page, save and reopen it."""
        self.page.table.setColumnCount(0)
        for name, values in entries:
            self.page._add_standard(name)
            for row, text in values.items():
                self.put(row, self.page.table.columnCount() - 1, text)
        self.assertTrue(self.page._save(), self.messages)
        self.page = self.open()

    def stored(self):
        with self.Session() as s:
            return {
                std.sample_name: {v.element_key: v.known_value for v in std.values}
                for std in list_standards(s, self.group_id)
            }

    def measure(self, sample, value):
        """What Job 7 files: the JSON record and the measurement row."""
        with self.Session() as s:
            group = s.get(AnalyticalGroup, self.group_id)
            data = dict(group.page_05_wc_measurements or {})
            data["measurements"] = list(data.get("measurements", [])) + [
                {"sample": sample, "burns": 3, "intensities": {"TI": value}}
            ]
            group.page_05_wc_measurements = data
            s.commit()
            upsert_measurement(s, self.group_id, sample, {"TI": value}, 3)

    def intensities(self):
        with self.Session() as s:
            names = {std.id: std.sample_name for std in list_standards(s, self.group_id)}
            return {
                names.get(m.standard_id, "orphan"): m.corrected_intensity
                for m in s.query(WorkingCurveMeasurement)
            }

    def json_samples(self):
        with self.Session() as s:
            data = s.get(AnalyticalGroup, self.group_id).page_05_wc_measurements or {}
            return [e["sample"] for e in data.get("measurements", [])]


class LayoutTests(PageCase):
    def test_rows_are_channels_and_columns_are_standards(self):
        table = self.page.channel_table
        headers = [table.horizontalHeaderItem(c).text() for c in range(4)]
        self.assertEqual(headers, ["AR-No.", "ITG", "ELE", "NAME"])
        self.assertEqual([table.item(MO, c).text() for c in range(4)], ["2", "12", "MO", "Mo"])
        self.assertEqual(self.page.table.rowCount(), 5)

    def test_standards_keep_the_order_they_were_registered_in(self):
        self.register(("STD_B", {TI: "1"}), ("STD_A", {TI: "2"}))
        self.assertEqual(self.names(), ["STD_B", "STD_A"])

    def test_typing_one_content_fills_the_other_channel_of_that_name(self):
        self.put(P3, 0, "0.02")
        self.assertEqual(self.column(0)[P4], "0.02")
        self.put(P3, 0, "0.03")
        self.assertEqual(self.column(0)[P4], "0.03")
        self.put(P4, 0, "0.05")
        self.assertEqual(self.column(0)[P3:], ["0.03", "0.05"])
        self.put(P3, 0, "0.04")
        self.assertEqual(self.column(0)[P3:], ["0.04", "0.05"])
        self.assertEqual(self.column(0)[TI], "")


class SavingTests(PageCase):
    def test_a_mixed_case_name_keeps_its_content(self):
        self.register(("S1", {MO: "0.5"}))
        self.assertEqual(self.column(0)[MO], "0.50000")
        self.assertTrue(self.page._save())
        self.assertEqual(self.stored(), {"S1": {"MO": 0.5}})

    def test_opening_and_saving_does_not_round(self):
        self.register(("S1", {TI: "0.1234567", MO: "0.0000001"}))
        self.assertEqual(self.column(0)[TI], "0.1234567")
        self.page._save()
        self.assertEqual(self.stored()["S1"], {"TI": 0.1234567, "MO": 1e-07})
        self.assertEqual(content_text(1e-07), "0.0000001")

    def test_renaming_keeps_intensities_and_flags(self):
        self.register(("OLD", {TI: "1"}))
        self.measure("OLD", 111.0)
        with self.Session() as s:
            save_point_flag(s, self.group_id, "TI", "OLD", "*")
        self.page = self.open()
        self.put(NAME, 0, "new")
        self.assertTrue(self.page._save())
        self.assertEqual(self.intensities(), {"NEW": 111.0})
        self.assertEqual(self.json_samples(), ["NEW"])
        with self.Session() as s:
            self.assertEqual(load_point_flags(s, self.group_id), {"TI": {"NEW": "*"}})

    def test_two_standards_can_swap_names(self):
        self.register(("A", {TI: "1"}), ("B", {TI: "2"}))
        self.measure("A", 10.0)
        self.measure("B", 20.0)
        self.put(NAME, 0, "B")
        self.put(NAME, 1, "A")
        self.assertTrue(self.page._save(), self.messages)
        self.assertEqual(self.stored(), {"B": {"TI": 1.0}, "A": {"TI": 2.0}})
        self.assertEqual(self.intensities(), {"B": 10.0, "A": 20.0})

    def test_the_old_name_of_a_renamed_standard_starts_empty(self):
        self.register(("A", {TI: "1"}))
        self.measure("A", 10.0)
        self.put(NAME, 0, "C")
        self.page._add_standard("A")
        self.assertTrue(self.page._save())
        self.assertEqual(self.intensities(), {"C": 10.0})

    def test_a_new_standard_never_takes_over_deleted_intensities(self):
        self.register(("OLD", {TI: "1"}))
        self.measure("OLD", 777.0)
        self.page.table.setCurrentCell(TI, 0)
        self.page._on_delete_selected()
        self.assertTrue(self.page._save())
        self.assertEqual(self.intensities(), {})
        self.put(NAME, 0, "NEXT")
        self.put(TI, 0, "4")
        self.assertTrue(self.page._save())
        self.assertEqual(self.intensities(), {})

    def test_a_deleted_standard_does_not_come_back_at_the_next_start(self):
        self.register(("OLD", {TI: "1"}), ("KEEP", {TI: "2"}))
        self.measure("OLD", 777.0)
        self.page.table.setCurrentCell(TI, 0)
        self.page._on_delete_selected()
        self.page._save()
        with self.Session() as s:
            migrate_working_curve_json(s)
        self.assertEqual(list(self.stored()), ["KEEP"])

    def test_contents_of_a_channel_removed_on_page_3_are_kept(self):
        with self.Session() as s:
            sync_standards(s, self.group_id, [{"sample": "S1", "values": {"TI": 1, "ZN": 7}}])
        self.page = self.open()
        self.assertTrue(self.page._save())
        self.assertEqual(self.stored()["S1"], {"TI": 1.0, "ZN": 7.0})

    def test_a_failed_save_changes_nothing(self):
        self.register(("S1", {TI: "1"}))
        with self.Session() as s, self.assertRaises(Exception):
            sync_standards(s, self.group_id, [
                {"sample": "S2", "values": {"TI": 2}},
                {"sample": "S3", "values": {"TI": float("nan")}},
            ])
        self.assertEqual(self.stored(), {"S1": {"TI": 1.0}})


class CheckTests(PageCase):
    def refused(self, title):
        self.messages.clear()
        self.assertFalse(self.page._save())
        self.assertEqual([m[0] for m in self.messages], [title])
        self.assertEqual(self.stored(), {})

    def test_values_that_are_not_contents_are_refused(self):
        self.put(NAME, 0, "S1")
        for text in ("nan", "inf", "-5", "1,5", "abc"):
            with self.subTest(text):
                self.put(TI, 0, text)
                self.refused("Invalid Value")

    def test_contents_without_a_name_are_refused(self):
        self.put(TI, 0, "1")
        self.refused("Sample Name Missing")

    def test_long_and_duplicate_names_are_refused(self):
        self.put(NAME, 0, "ABCDEFGHIJK")
        self.refused("Sample Name Too Long")
        self.put(NAME, 0, "S1")
        self.page._add_standard("s1")
        self.refused("Duplicate Sample")

    def test_clearing_a_registered_name_is_not_a_delete(self):
        self.register(("S1", {TI: "1"}))
        self.put(NAME, 0, "")
        self.assertFalse(self.page._save())
        self.assertEqual(list(self.stored()), ["S1"])

    def test_above_100_is_saved_only_after_a_yes(self):
        self.put(NAME, 0, "S1")
        self.put(TI, 0, "150")
        self.answer = False
        self.assertFalse(self.page._save())
        self.assertEqual(self.stored(), {})
        self.answer = True
        self.assertTrue(self.page._save())
        self.assertEqual(self.stored(), {"S1": {"TI": 150.0}})

    def test_ok_says_saved_only_when_it_was(self):
        self.put(TI, 0, "1")
        self.page._on_ok()
        self.assertNotIn("Saved", [m[0] for m in self.messages])


class CsvTests(PageCase):
    def run_csv(self, text):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "in.csv")
            with open(path, "w", encoding="utf-8") as f:
                f.write(text)
            with patch.object(QFileDialog, "getOpenFileName", return_value=(path, "")):
                self.page._on_import_csv()

    def test_a_bad_file_leaves_the_table_alone(self):
        self.register(("S1", {TI: "1"}))
        for text in ("Sample,TI\nX1,0.1\nX2,abc\n", "TI\n1\n", "", "Sample,TI\nA,1\nA,2\n",
                     "Sample,TI\n,1\n", "Sample,ZZ\nA,1\n"):
            with self.subTest(text):
                self.messages.clear()
                self.run_csv(text)
                self.assertEqual(self.messages[0][0], "Import Failed")
                self.assertEqual(self.names(), ["S1"])

    def test_a_plain_name_fills_both_channels_and_unknown_columns_are_named(self):
        self.run_csv("sample,ti,P,MO,ZZ\nx1,0.1,0.02,0.3,9\n")
        self.assertEqual(self.column(0), ["X1", "0.10000", "0.30000", "0.02000", "0.02000"])
        self.assertIn("ZZ", self.messages[0][1])

    def test_import_updates_and_adds_but_never_removes(self):
        self.register(("S1", {TI: "1"}), ("S2", {TI: "2"}))
        self.run_csv("Sample,TI\nS2,5\nS3,3\n")
        self.assertEqual(self.names(), ["S1", "S2", "S3"])
        self.assertEqual(self.column(1)[TI], "5.00000")

    def test_export_can_be_imported_again(self):
        self.register(("S1", {TI: "0.1234567", P3: "0.02"}))
        self.put(P4, 0, "0.05")
        before = self.column(0)
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "out.csv")
            with patch.object(QFileDialog, "getSaveFileName", return_value=(path, "")):
                self.page._on_export_csv()
            with open(path, encoding="utf-8") as f:
                text = f.read()
        self.page.table.setColumnCount(0)
        self.run_csv(text)
        self.assertEqual([float(t) for t in self.column(0)[1:] if t],
                         [float(t) for t in before[1:] if t])

    def test_job7_samples_are_added_once(self):
        self.register(("S1", {TI: "1"}))
        self.measure("S1", 10.0)
        self.measure("S2", 20.0)
        self.page._on_import_job7_samples()
        self.page._on_import_job7_samples()
        self.assertEqual(self.names(), ["S1", "S2"])


if __name__ == "__main__":
    unittest.main()
