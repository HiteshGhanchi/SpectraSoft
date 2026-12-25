"""Page 10: product limits (manual 5.14) and R control values (manual 5.15).

Jobs X and Y use both: H, L or Tr is written after an average that breaks the
limits of the chosen product, and R when the burns differ too much.
"""

import math

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QFrame,
    QTabWidget, QTableWidget, QTableWidgetItem, QComboBox,
    QMessageBox, QAbstractItemView,
)
from sqlalchemy.exc import SQLAlchemyError

from core.analysis.channel_identity import channel_labels
from core.persistence.database import get_session
from core.persistence.models import (
    AnalyticalGroup,
    ProductSpecification,
    RControlSetting,
)
from ui.analysis.job_page_style import INFO_STYLE, SECONDARY_BUTTON, style_table
from ui.theme import COLORS

MAX_PRODUCT_NAME = 10

EDIT_TRIGGERS = (
    QAbstractItemView.EditTrigger.DoubleClicked
    | QAbstractItemView.EditTrigger.SelectedClicked
    | QAbstractItemView.EditTrigger.AnyKeyPressed
    | QAbstractItemView.EditTrigger.EditKeyPressed
)


def _text_of(value) -> str:
    """A stored number as typed; blank when there is none."""
    return "" if value is None else f"{float(value):.10g}"


def _parse(text: str):
    """The number in a cell, or None for a blank one."""
    text = text.strip()
    if not text:
        return None
    number = float(text)
    if not math.isfinite(number):
        raise ValueError(text)
    return number


class ResultSettingsPage(QWidget):
    """Stores the product limits and the R control values of one group."""

    COL_PRODUCT, COL_ELEMENT, COL_LOWER, COL_UPPER, COL_TRACE = range(5)

    def __init__(self, main_window, group_id: int, group_name: str):
        super().__init__()
        self.main_window = main_window
        self.group_id = group_id
        self.group_name = group_name
        self.elements = self._load_elements()
        self._build_ui()
        self._load()

    # =========================================================================
    # UI
    # =========================================================================

    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        title = QLabel(f"Product Limits and R Control - {self.group_name}")
        title.setFixedHeight(40)
        title.setContentsMargins(14, 0, 0, 0)
        title.setStyleSheet(
            f"background:{COLORS['shell']};color:{COLORS['shell_text']};"
            "font-size:12pt;font-weight:700;"
        )
        root.addWidget(title)

        outer = QFrame()
        outer.setStyleSheet(f"background:{COLORS['canvas']};")
        layout = QVBoxLayout(outer)
        layout.setContentsMargins(18, 14, 18, 10)
        layout.setSpacing(10)
        root.addWidget(outer, stretch=1)

        self.tabs = QTabWidget()
        layout.addWidget(self.tabs)

        product = QWidget()
        product_layout = QVBoxLayout(product)
        product_layout.addWidget(self._note(
            "One row per product and element. Above UPPER the average is marked H, "
            "below LOWER it is marked L, and at or below TRACE it is written as Tr. "
            "Leave a limit blank if there is none."
        ))
        self.product_table = QTableWidget(0, 5)
        self.product_table.setHorizontalHeaderLabels(
            ["Product", "Element", "Lower", "Upper", "Trace"]
        )
        style_table(self.product_table)
        self.product_table.setEditTriggers(EDIT_TRIGGERS)
        self.product_table.setSelectionBehavior(
            QAbstractItemView.SelectionBehavior.SelectItems
        )
        product_layout.addWidget(self.product_table)
        row = QHBoxLayout()
        for text, slot in (
            ("Add Limit", self._on_add_product),
            ("Delete Selected", self._on_delete_product),
        ):
            button = QPushButton(text)
            button.setProperty("keepStyle", True)
            button.setStyleSheet(SECONDARY_BUTTON)
            button.setFixedHeight(32)
            button.clicked.connect(slot)
            row.addWidget(button)
        row.addStretch()
        product_layout.addLayout(row)
        self.tabs.addTab(product, "Product Limits")

        r_control = QWidget()
        r_layout = QVBoxLayout(r_control)
        r_layout.addWidget(self._note(
            "R = A x C0\u00b2 + B x C0 + C, where C0 is the average content. A result is "
            "marked R when its highest and lowest burn differ by more than R. An "
            "element with A, B and C all 0 is not checked."
        ))
        self.r_table = QTableWidget(0, 4)
        self.r_table.setHorizontalHeaderLabels(["Element", "A", "B", "C"])
        style_table(self.r_table)
        self.r_table.setEditTriggers(EDIT_TRIGGERS)
        self.r_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectItems)
        r_layout.addWidget(self.r_table)
        self.tabs.addTab(r_control, "R Control")

        bar = QWidget()
        nav = QHBoxLayout(bar)
        nav.setContentsMargins(12, 4, 12, 8)
        nav.setSpacing(4)
        for text, slot in (("OK", self._on_ok), ("Pre.", self._on_previous)):
            button = QPushButton(text)
            button.clicked.connect(slot)
            nav.addWidget(button)
        nav.addStretch()
        cancel = QPushButton("Cancel")
        cancel.clicked.connect(self._on_cancel)
        nav.addWidget(cancel)
        root.addWidget(bar)

    @staticmethod
    def _note(text: str) -> QLabel:
        note = QLabel(text)
        note.setWordWrap(True)
        note.setStyleSheet(INFO_STYLE)
        return note

    # =========================================================================
    # Data
    # =========================================================================

    def _load_elements(self) -> list[str]:
        """The element names of Page 3; a channel skip counts once."""
        session = get_session()
        try:
            group = session.get(AnalyticalGroup, self.group_id)
            page3 = group.page_03_channel if group else None
            names = {}
            for channel in channel_labels(page3 if isinstance(page3, list) else []):
                names.setdefault(channel["label"].strip().upper(), channel["label"].strip())
            return list(names.values())
        finally:
            session.close()

    def _load(self):
        session = get_session()
        try:
            products = session.query(ProductSpecification).filter_by(
                analytical_group_id=self.group_id
            ).order_by(ProductSpecification.product_name, ProductSpecification.id).all()
            self.product_table.setRowCount(0)
            for record in products:
                self._add_product_row(
                    record.product_name, record.element_key,
                    record.lower_limit, record.upper_limit, record.trace_limit,
                )

            saved = {
                record.element_key.upper(): record
                for record in session.query(RControlSetting).filter_by(
                    analytical_group_id=self.group_id
                )
            }
            # One row per element, then the ones Page 3 no longer has (kept).
            known = {name.upper() for name in self.elements}
            names = self.elements + [key for key in saved if key not in known]
            self.r_table.setRowCount(len(names))
            for row, name in enumerate(names):
                item = QTableWidgetItem(name)
                item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
                self.r_table.setItem(row, 0, item)
                record = saved.get(name.upper())
                for col, field in enumerate(("a", "b", "c"), start=1):
                    value = getattr(record, field) if record else 0.0
                    self.r_table.setItem(row, col, QTableWidgetItem(_text_of(value)))
        finally:
            session.close()

    def _add_product_row(self, product="", element="", lower=None, upper=None, trace=None):
        row = self.product_table.rowCount()
        self.product_table.insertRow(row)
        self.product_table.setItem(row, self.COL_PRODUCT, QTableWidgetItem(product))

        combo = QComboBox()
        for name in self.elements:
            combo.addItem(name, name.upper())
        index = combo.findData(str(element).upper())
        if index < 0 and element:
            combo.addItem(f"{element} (not on Page 3)", str(element).upper())
            index = combo.count() - 1
        combo.setCurrentIndex(max(index, 0) if element else -1)
        self.product_table.setCellWidget(row, self.COL_ELEMENT, combo)

        for col, value in (
            (self.COL_LOWER, lower), (self.COL_UPPER, upper), (self.COL_TRACE, trace)
        ):
            self.product_table.setItem(row, col, QTableWidgetItem(_text_of(value)))

    def _text(self, table, row, column) -> str:
        item = table.item(row, column)
        return item.text().strip() if item else ""

    def _numbers(self, table, row, columns, where) -> list:
        numbers = []
        for col in columns:
            text = self._text(table, row, col)
            try:
                numbers.append(_parse(text))
            except ValueError:
                name = table.horizontalHeaderItem(col).text()
                raise ValueError(f"{where}: {name} '{text}' is not a number.") from None
        return numbers

    def _collect_products(self) -> list[dict]:
        records, seen = [], set()
        for row in range(self.product_table.rowCount()):
            product = self._text(self.product_table, row, self.COL_PRODUCT)
            element = self.product_table.cellWidget(row, self.COL_ELEMENT).currentData()
            columns = (self.COL_LOWER, self.COL_UPPER, self.COL_TRACE)
            typed = any(self._text(self.product_table, row, col) for col in columns)
            if not product and not element and not typed:
                continue

            where = f"Product limits, row {row + 1}"
            if not product:
                raise ValueError(f"{where}: enter the product name.")
            if len(product) > MAX_PRODUCT_NAME:
                raise ValueError(
                    f"{where}: '{product}' is longer than {MAX_PRODUCT_NAME} characters."
                )
            if not element:
                raise ValueError(f"{where}: choose the element.")
            if (product.upper(), element) in seen:
                raise ValueError(f"{where}: {product} already has limits for {element}.")
            seen.add((product.upper(), element))

            lower, upper, trace = self._numbers(self.product_table, row, columns, where)
            if lower is None and upper is None and trace is None:
                raise ValueError(f"{where}: enter at least one limit, or delete the row.")
            if lower is not None and upper is not None and lower >= upper:
                raise ValueError(f"{where}: Lower must be below Upper.")
            records.append({
                "product_name": product, "element_key": element,
                "lower_limit": lower, "upper_limit": upper, "trace_limit": trace,
            })
        return records

    def _collect_r_control(self) -> list[dict]:
        records = []
        for row in range(self.r_table.rowCount()):
            element = self._text(self.r_table, row, 0)
            a, b, c = (
                number or 0.0
                for number in self._numbers(self.r_table, row, (1, 2, 3), f"R control, {element}")
            )
            if a or b or c:
                records.append({"element_key": element.upper(), "a": a, "b": b, "c": c})
        return records

    def _save(self) -> bool:
        """Save both tables; False (after a message) when something is wrong."""
        try:
            products, r_control = self._collect_products(), self._collect_r_control()
        except ValueError as error:
            self._show_msg("Invalid Settings", str(error), QMessageBox.Icon.Warning)
            return False

        session = get_session()
        try:
            for model, records in (
                (ProductSpecification, products), (RControlSetting, r_control)
            ):
                session.query(model).filter_by(
                    analytical_group_id=self.group_id
                ).delete(synchronize_session=False)
                for record in records:
                    session.add(model(analytical_group_id=self.group_id, **record))
            session.commit()
        except SQLAlchemyError as error:
            session.rollback()
            self._show_msg("Not Saved", str(error), QMessageBox.Icon.Critical)
            return False
        finally:
            session.close()
        return True

    # =========================================================================
    # Buttons
    # =========================================================================

    def _on_add_product(self):
        """A new row for the same product as the row above."""
        last = self.product_table.rowCount() - 1
        self._add_product_row(self._text(self.product_table, last, 0) if last >= 0 else "")
        self.product_table.setCurrentCell(last + 1, 0)

    def _on_delete_product(self):
        row = self.product_table.currentRow()
        if row < 0:
            self._show_msg("Delete", "Select a row first.", QMessageBox.Icon.Warning)
            return
        self.product_table.removeRow(row)

    def _on_ok(self):
        if self._save():
            self._show_msg("Saved", "Product limits and R control values saved.")

    def _on_previous(self):
        if not self._save():
            return
        from ui.anainf.page_09_purity import PurityCalculationPage

        self.main_window.set_right_widget(
            PurityCalculationPage(self.main_window, self.group_id, self.group_name)
        )

    def _on_cancel(self):
        if self._show_question("Cancel", "Discard changes?"):
            self.main_window._show_home_content()

    def _show_msg(self, title, text, icon=QMessageBox.Icon.Information):
        QMessageBox(icon, title, text, QMessageBox.StandardButton.Ok, self).exec()

    def _show_question(self, title, text) -> bool:
        return QMessageBox.question(self, title, text) == QMessageBox.StandardButton.Yes
