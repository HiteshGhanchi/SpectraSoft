import os
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import Mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtWidgets import QApplication

from ui.settings.backup_page import BackupTransferPage, backups_folder, data_summary

_app = QApplication.instance() or QApplication([])


def make_database(path, groups):
    with closing(sqlite3.connect(path)) as connection:
        connection.execute("CREATE TABLE analytical_groups (id INTEGER PRIMARY KEY, name TEXT)")
        connection.execute("CREATE TABLE analysis_results (id INTEGER PRIMARY KEY, value REAL)")
        for name in groups:
            connection.execute("INSERT INTO analytical_groups (name) VALUES (?)", (name,))
        connection.commit()


def names(path):
    with closing(sqlite3.connect(path)) as connection:
        return [r[0] for r in connection.execute("SELECT name FROM analytical_groups ORDER BY id")]


class BackupPageTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.db = root / "laptop-a" / "data.db"
        self.db.parent.mkdir()
        make_database(self.db, ["STEEL", "ALLOY"])
        self.package = root / "transfer.ssdata"
        self.messages = []

    def page(self, db=None):
        page = BackupTransferPage(Mock(), db or self.db, dispose_callback=lambda: None)
        page._inform = lambda title, text, warning=False: self.messages.append((title, warning))
        page._confirm = lambda title, text: True
        return page

    def test_summary_counts_what_is_saved(self):
        self.assertEqual(data_summary(self.db), [("Analytical groups", 2), ("Filed results", 0)])

    def test_export_then_import_on_another_laptop(self):
        page = self.page()
        page._choose_save_path = lambda: str(self.package)
        page._on_export()
        self.assertTrue(self.package.is_file())

        other = Path(self.tmp.name) / "laptop-b" / "data.db"
        other.parent.mkdir()
        make_database(other, ["OLD"])
        page_b = self.page(other)
        page_b._choose_open_path = lambda: str(self.package)
        refreshed = []
        page_b.after_import = lambda: refreshed.append(True)
        page_b._on_import()

        self.assertEqual(names(other), ["STEEL", "ALLOY"])
        self.assertTrue(refreshed)
        copies = list(backups_folder(other).glob("before-load-*.db"))
        self.assertEqual(len(copies), 1)
        self.assertEqual(names(copies[0]), ["OLD"])  # old data kept

    def test_a_safety_copy_can_be_loaded_again(self):
        copy = Path(self.tmp.name) / "before-load.db"
        make_database(copy, ["EARLIER"])
        page = self.page()
        page._choose_open_path = lambda: str(copy)
        page._on_import()
        self.assertEqual(names(self.db), ["EARLIER"])
        self.assertFalse(self.messages[-1][1])

    def test_a_file_from_before_a_table_was_added_still_loads(self):
        with closing(sqlite3.connect(self.db)) as connection:
            connection.execute("CREATE TABLE burn_counters (id INTEGER PRIMARY KEY)")
        old = Path(self.tmp.name) / "old.db"
        make_database(old, ["OLD"])
        page = self.page()
        page._choose_open_path = lambda: str(old)
        page._on_import()
        self.assertEqual(names(self.db), ["OLD"])

    def test_declining_the_warning_changes_nothing(self):
        page = self.page()
        page._choose_save_path = lambda: str(self.package)
        page._on_export()
        other = Path(self.tmp.name) / "b.db"
        make_database(other, ["OLD"])
        page_b = self.page(other)
        page_b._choose_open_path = lambda: str(self.package)
        page_b._confirm = lambda title, text: False
        page_b._on_import()
        self.assertEqual(names(other), ["OLD"])

    def test_a_wrong_file_is_refused_and_data_kept(self):
        bad = Path(self.tmp.name) / "notes.ssdata"
        bad.write_text("not a backup")
        page = self.page()
        page._choose_open_path = lambda: str(bad)
        page._on_import()
        self.assertEqual(names(self.db), ["STEEL", "ALLOY"])
        self.assertTrue(self.messages and self.messages[-1][1])  # a warning was shown

    def test_extension_is_added(self):
        page = self.page()
        page._choose_save_path = lambda: str(Path(self.tmp.name) / "plain")
        page._on_export()
        self.assertTrue((Path(self.tmp.name) / "plain.ssdata").is_file())


if __name__ == "__main__":
    unittest.main()
