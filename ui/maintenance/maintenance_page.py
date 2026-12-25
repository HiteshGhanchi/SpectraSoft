"""Maintenance page: the burn counters and the maintenance journal (manual ch. 11).

The app has no commands for waste discharge, lamp test and the like yet, so they
are done on the instrument and recorded here. Backups are on the Backup page.
"""

from __future__ import annotations

from datetime import timezone

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QComboBox, QFormLayout, QFrame, QHBoxLayout, QHeaderView, QLabel, QLineEdit,
    QMessageBox, QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)
from sqlalchemy.exc import SQLAlchemyError

from core.maintenance.emission_counter import (
    ELECTRODE_LIFE_BURNS, clear_tan, read_counts, reset_an,
)
from ui.analysis.job_page_style import (
    INFO_STYLE, INPUT_STYLE, PRIMARY, SECONDARY_BUTTON, _filled_button, style_table,
)
from ui.theme import COLORS

HISTORY_ROWS = 100


class MaintenancePage(QWidget):
    """Burn counters, a form to record maintenance, and what was recorded."""

    def __init__(self, maintenance_service, parent=None):
        super().__init__(parent)
        self.service = maintenance_service
        self._build_ui()
        self._refresh()

    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        title = QLabel("Maintenance")
        title.setFixedHeight(40)
        title.setContentsMargins(14, 0, 0, 0)
        title.setStyleSheet(
            f"background:{COLORS['shell']};color:{COLORS['shell_text']};"
            "font-size:12pt;font-weight:700;"
        )
        root.addWidget(title)

        body = QFrame()
        body.setStyleSheet(f"background:{COLORS['canvas']};")
        layout = QVBoxLayout(body)
        layout.setContentsMargins(18, 14, 18, 14)
        layout.setSpacing(10)
        root.addWidget(body, stretch=1)

        cards = QHBoxLayout()
        cards.setSpacing(10)
        layout.addLayout(cards)

        counters, inner = self._card("Burn counters")
        self.an_label = QLabel()
        self.tan_label = QLabel()
        self.electrode_label = QLabel()
        self.electrode_label.setWordWrap(True)
        for label in (self.an_label, self.tan_label, self.electrode_label):
            inner.addWidget(label)
        self.clear_button = self._button("Clear TAN...", SECONDARY_BUTTON, self._on_clear_tan)
        inner.addWidget(self.clear_button, alignment=Qt.AlignmentFlag.AlignLeft)
        inner.addStretch()
        cards.addWidget(counters, stretch=1)

        record, inner = self._card("Record maintenance done on the instrument")
        form = QFormLayout()
        self.operation_combo = QComboBox()
        for operation in self.service.OPERATIONS:
            if operation != "tan_clear":  # done with its own button
                self.operation_combo.addItem(self.service.LABELS[operation], operation)
        self.operator_edit = QLineEdit()
        self.notes_edit = QLineEdit()
        for text, widget in (("Operation", self.operation_combo),
                             ("Operator", self.operator_edit), ("Notes", self.notes_edit)):
            widget.setFixedHeight(30)
            form.addRow(text, widget)
        inner.addLayout(form)
        self.record_button = self._button("Record", _filled_button(*PRIMARY), self._on_record)
        inner.addWidget(self.record_button, alignment=Qt.AlignmentFlag.AlignLeft)
        cards.addWidget(record, stretch=2)

        self.status_label = QLabel("Recording a waste discharge sets AN back to 0.")
        self.status_label.setWordWrap(True)
        self.status_label.setStyleSheet(INFO_STYLE)
        layout.addWidget(self.status_label)

        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["Date", "Operation", "Operator", "Notes"])
        style_table(self.table)
        header = self.table.horizontalHeader()
        for column in range(3):
            header.setSectionResizeMode(column, QHeaderView.ResizeMode.Interactive)
            self.table.setColumnWidth(column, 190)
        layout.addWidget(self.table, stretch=1)

    @staticmethod
    def _card(title):
        card = QFrame()
        card.setObjectName("card")
        card.setStyleSheet(
            f"#card{{background:{COLORS['surface']};border:1px solid {COLORS['border']};"
            f"border-radius:8px;}}QLabel{{background:transparent;color:{COLORS['text']};"
            "font-size:10pt;}" + INPUT_STYLE
        )
        inner = QVBoxLayout(card)
        inner.setContentsMargins(16, 12, 16, 12)
        inner.setSpacing(8)
        heading = QLabel(title)
        heading.setStyleSheet("font-size:11pt;font-weight:700;")
        inner.addWidget(heading)
        return card, inner

    @staticmethod
    def _button(text, style, slot):
        button = QPushButton(text)
        button.setProperty("keepStyle", True)
        button.setStyleSheet(style)
        button.setFixedHeight(32)
        button.setMinimumWidth(110)
        button.clicked.connect(slot)
        return button

    def _refresh(self):
        counts = read_counts()
        self.an_label.setText(f"AN, burns since the last waste discharge: <b>{counts.an}</b>")
        self.tan_label.setText(f"TAN, burns since the last TAN clear: <b>{counts.tan}</b>")
        due = counts.tan >= ELECTRODE_LIFE_BURNS
        self.electrode_label.setText(
            f"Clean or replace the counter electrode now ({ELECTRODE_LIFE_BURNS} burns), "
            "then clear TAN."
            if due else
            f"The counter electrode is due in {ELECTRODE_LIFE_BURNS - counts.tan} burns."
        )
        self.electrode_label.setStyleSheet(
            f"color:{COLORS['red' if due else 'muted']};"
        )
        entries = self.service.recent_entries(HISTORY_ROWS)
        self.table.setRowCount(len(entries))
        for row, entry in enumerate(entries):
            when = entry.performed_at
            if when.tzinfo is None:  # SQLite keeps UTC without saying so
                when = when.replace(tzinfo=timezone.utc)
            for column, text in enumerate((
                when.astimezone().strftime("%Y-%m-%d %H:%M"),
                self.service.LABELS.get(entry.operation, entry.operation),
                entry.operator, entry.notes,
            )):
                self.table.setItem(row, column, QTableWidgetItem(text))

    def _record(self, operation, change=None, notes="") -> bool:
        operator = self.operator_edit.text().strip()
        if not operator:
            self.status_label.setText("Enter the operator's name first.")
            self.operator_edit.setFocus()
            return False
        try:
            self.service.record_manual_completion(operation, operator=operator, notes=notes)
            if change is not None:
                change()
        except SQLAlchemyError as error:
            self.status_label.setText(f"Not recorded: {error}")
            return False
        self._refresh()
        return True

    def _on_record(self):
        operation = self.operation_combo.currentData()
        discharge = operation == "waste_discharge"
        if self._record(
            operation, reset_an if discharge else None, self.notes_edit.text().strip()
        ):
            self.notes_edit.clear()
            self.status_label.setText(
                f"{self.service.LABELS[operation]} recorded."
                + (" AN is 0 again." if discharge else "")
            )

    def _on_clear_tan(self):
        tan = read_counts().tan
        if QMessageBox.question(
            self, "Clear TAN", f"Set the total burn count from {tan} back to 0?"
        ) != QMessageBox.StandardButton.Yes:
            return
        if self._record("tan_clear", clear_tan, f"TAN was {tan}"):
            self.status_label.setText(f"TAN cleared (it was {tan}).")
