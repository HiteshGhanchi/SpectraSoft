"""Settings page: back up all data and move it to another laptop.

One file holds everything (analytical groups, attenuator values, drift and
working-curve coefficients, standards, regression, results, maintenance
journal). Export it here, copy it to another laptop, and import it there.
Importing replaces the data of the laptop it is done on, so the page first
keeps a safety copy of the current data in a ``backups`` folder.
"""

from __future__ import annotations

import os
import sqlite3
import subprocess
import sys
from contextlib import closing
from datetime import datetime
from pathlib import Path

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from core.persistence.backup_service import BackupError
from core.persistence.portable_package import (
    PortablePackageError,
    PortablePackageService,
)
from ui.analysis.job_page_style import (
    INFO_STYLE,
    PRIMARY,
    SECONDARY_BUTTON,
    _filled_button,
)
from ui.theme import COLORS

FILE_EXTENSION = ".ssdata"
FILE_FILTER = f"SpectraSoft data file (*{FILE_EXTENSION})"
OPEN_FILTER = f"SpectraSoft data or safety copy (*{FILE_EXTENSION} *.db)"

# Counted for the "what is saved on this laptop" card: (label, table).
SUMMARY_TABLES = (
    ("Analytical groups", "analytical_groups"),
    ("Master elements", "master_elements"),
    ("Source codes", "source_codes"),
    ("Filed results", "analysis_results"),
    ("Working curves", "working_curves"),
    ("Chemical standards", "working_standards"),
)

CARD_STYLE = (
    f"#card{{background:{COLORS['surface']};border:1px solid {COLORS['border']};"
    "border-radius:10px;}}"
)


def data_summary(database_path) -> list[tuple[str, int]]:
    """How many records of each kind the database holds (read only)."""
    path = Path(database_path)
    rows: list[tuple[str, int]] = []
    if not path.is_file():
        return rows
    try:
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as connection:
            existing = {
                name
                for (name,) in connection.execute(
                    "SELECT name FROM sqlite_master WHERE type = 'table'"
                )
            }
            for label, table in SUMMARY_TABLES:
                if table in existing:
                    count = connection.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0]
                    rows.append((label, int(count)))
    except sqlite3.DatabaseError:
        return []
    return rows


def backups_folder(database_path) -> Path:
    """Where safety copies are kept: a ``backups`` folder next to the database."""
    folder = Path(database_path).resolve().parent / "backups"
    folder.mkdir(parents=True, exist_ok=True)
    return folder


class BackupTransferPage(QWidget):
    """Export all data to one file, or import such a file from another laptop."""

    def __init__(self, main_window, database_path, dispose_callback=None, after_import=None):
        super().__init__()
        self.main_window = main_window
        self.database_path = Path(database_path).resolve()
        self.dispose_callback = dispose_callback
        self.after_import = after_import
        self.service = PortablePackageService(
            self.database_path, dispose_callback=dispose_callback
        )
        self._build_ui()
        self.refresh_summary()

    # ------------------------------------------------------------------ UI

    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        bar = QLabel("Backup and Transfer")
        bar.setFixedHeight(40)
        bar.setContentsMargins(14, 0, 0, 0)
        bar.setStyleSheet(
            f"background:{COLORS['shell']};color:{COLORS['shell_text']};"
            "font-size:12pt;font-weight:700;"
        )
        root.addWidget(bar)

        body = QWidget()
        body.setStyleSheet(f"background:{COLORS['canvas']};")
        layout = QVBoxLayout(body)
        layout.setContentsMargins(24, 18, 24, 18)
        layout.setSpacing(14)
        root.addWidget(body, stretch=1)

        intro = QLabel(
            "All SpectraSoft data lives in one file. Save it here to keep a copy or to "
            "move to another laptop, then open this page on the other laptop and load "
            "the file. Nothing has to be set up again."
        )
        intro.setWordWrap(True)
        intro.setStyleSheet(INFO_STYLE)
        layout.addWidget(intro)

        self.summary_label = QLabel()
        self.summary_label.setTextFormat(Qt.TextFormat.RichText)
        self.location_label = QLabel()
        self.location_label.setWordWrap(True)
        self.location_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(
            self._card(
                "Data on this laptop",
                "What is saved here right now.",
                [self.summary_label, self.location_label],
            )
        )

        self.export_button = QPushButton("Save all data to a file...")
        self.export_button.clicked.connect(self._on_export)
        layout.addWidget(
            self._card(
                "1. Save all data",
                "Creates one file with everything. Copy it to a USB drive or send it "
                "to the other laptop.",
                [self._button_row(self.export_button, primary=True)],
            )
        )

        self.import_button = QPushButton("Load data from a file...")
        self.import_button.clicked.connect(self._on_import)
        self.folder_button = QPushButton("Open safety copy folder")
        self.folder_button.clicked.connect(self._on_open_folder)
        layout.addWidget(
            self._card(
                "2. Load data",
                "Opens a file from another laptop, or an earlier safety copy, and replaces "
                "all data on this laptop with it. The current "
                "data is first kept as a safety copy, so nothing is lost by mistake.",
                [self._button_row(self.import_button, self.folder_button)],
            )
        )

        self.status_label = QLabel("Ready.")
        self.status_label.setWordWrap(True)
        self.status_label.setStyleSheet(
            f"color:{COLORS['muted']};font-size:10pt;background:transparent;"
        )
        layout.addWidget(self.status_label)
        layout.addStretch()

    def _card(self, title, hint, widgets):
        card = QFrame()
        card.setObjectName("card")
        card.setStyleSheet(CARD_STYLE)
        inner = QVBoxLayout(card)
        inner.setContentsMargins(18, 14, 18, 14)
        inner.setSpacing(8)
        heading = QLabel(title)
        heading.setStyleSheet(
            f"color:{COLORS['shell']};font-size:11pt;font-weight:700;background:transparent;border:none;"
        )
        inner.addWidget(heading)
        note = QLabel(hint)
        note.setWordWrap(True)
        note.setStyleSheet(
            f"color:{COLORS['muted']};font-size:10pt;background:transparent;border:none;"
        )
        inner.addWidget(note)
        for widget in widgets:
            if isinstance(widget, QLabel):
                widget.setStyleSheet(
                    f"color:{COLORS['text']};font-size:10pt;background:transparent;border:none;"
                )
            inner.addWidget(widget)
        return card

    def _button_row(self, *buttons, primary=False):
        row = QWidget()
        row.setStyleSheet("background:transparent;")
        layout = QHBoxLayout(row)
        layout.setContentsMargins(0, 4, 0, 0)
        layout.setSpacing(8)
        for button in buttons:
            button.setFixedHeight(34)
            button.setMinimumWidth(190)
            button.setProperty("keepStyle", True)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setStyleSheet(
                _filled_button(*PRIMARY) if primary else SECONDARY_BUTTON
            )
            layout.addWidget(button)
        layout.addStretch()
        return row

    # ------------------------------------------------------------ summary

    def refresh_summary(self):
        rows = data_summary(self.database_path)
        if rows:
            self.summary_label.setText(
                " &nbsp;&bull;&nbsp; ".join(f"<b>{count}</b> {label.lower()}" for label, count in rows)
            )
        else:
            self.summary_label.setText("No data saved yet.")
        self.location_label.setText(f"Data file: {self.database_path}")

    # ------------------------------------------------- overridable dialogs

    def _default_export_name(self) -> str:
        return f"SpectraSoft-data-{datetime.now():%Y-%m-%d}{FILE_EXTENSION}"

    def _choose_save_path(self) -> str:
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Save all data",
            str(Path.home() / self._default_export_name()),
            FILE_FILTER,
        )
        return path

    def _choose_open_path(self) -> str:
        path, _ = QFileDialog.getOpenFileName(
            self, "Load data from a file", str(Path.home()), OPEN_FILTER
        )
        return path

    def _confirm(self, title: str, text: str) -> bool:
        answer = QMessageBox.question(
            self,
            title,
            text,
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        return answer == QMessageBox.StandardButton.Yes

    def _inform(self, title: str, text: str, warning: bool = False):
        box = QMessageBox.warning if warning else QMessageBox.information
        box(self, title, text)

    # ------------------------------------------------------------- actions

    def _on_export(self):
        path = self._choose_save_path()
        if not path:
            return
        if not path.lower().endswith(FILE_EXTENSION):
            path += FILE_EXTENSION
        try:
            result = self.service.export_package(path)
        except (PortablePackageError, BackupError, OSError, ValueError) as error:
            self.status_label.setText(f"Could not save the data: {error}")
            self._inform("Save failed", f"The data was not saved.\n\n{error}", warning=True)
            return
        self.status_label.setText(f"Saved all data to {result.path}")
        self._inform(
            "Data saved",
            f"All data was saved to:\n{result.path}\n\n"
            "Copy this file to the other laptop and use 'Load data from a file' there.",
        )

    def _load_file(self, path, safety=None, dry_run=False):
        """Check or load a data file, or a safety copy (.db) of this laptop."""
        if Path(path).suffix.lower() == ".db":
            return self.service.backup_service.restore(
                path, confirmed=not dry_run, dry_run=dry_run, pre_restore_backup=safety
            )
        return self.service.import_package(
            path, confirmed=not dry_run, dry_run=dry_run, pre_import_backup=safety
        )

    def _on_import(self):
        path = self._choose_open_path()
        if not path:
            return
        try:
            self._load_file(path, dry_run=True)
        except (PortablePackageError, BackupError, OSError, ValueError) as error:
            self.status_label.setText(f"This file cannot be loaded: {error}")
            self._inform(
                "Cannot load this file",
                f"The file is not a valid, matching SpectraSoft data file.\n\n{error}",
                warning=True,
            )
            return

        saved = datetime.fromtimestamp(Path(path).stat().st_mtime)
        if not self._confirm(
            "Replace all data?",
            f"This file was saved on {saved:%Y-%m-%d at %H:%M}.\n\n"
            "Loading it REPLACES all data on this laptop. The current data is kept first "
            "as a safety copy in the backups folder.\n\nContinue?",
        ):
            self.status_label.setText("Nothing was changed.")
            return

        safety = backups_folder(self.database_path) / (
            f"before-load-{datetime.now():%Y%m%d-%H%M%S}.db"
        )
        try:
            self._load_file(path, safety)
        except (PortablePackageError, BackupError, OSError, ValueError) as error:
            self.status_label.setText(f"Loading failed, current data kept: {error}")
            self._inform(
                "Loading failed",
                f"The data on this laptop was not changed.\n\n{error}",
                warning=True,
            )
            return

        self.refresh_summary()
        self.status_label.setText(f"Data loaded. Safety copy of the old data: {safety}")
        if callable(self.after_import):
            self.after_import()
        self._inform(
            "Data loaded",
            "All data from the file is now on this laptop.\n\n"
            f"The previous data was kept at:\n{safety}",
        )

    def _on_open_folder(self):
        folder = backups_folder(self.database_path)
        try:
            if sys.platform.startswith("win"):
                os.startfile(str(folder))  # noqa: S606 - opens a folder in Explorer
            elif sys.platform == "darwin":
                subprocess.Popen(["open", str(folder)])
            else:
                subprocess.Popen(["xdg-open", str(folder)])
        except OSError as error:
            self.status_label.setText(f"Could not open {folder}: {error}")
