"""
SpectraSoft — Master Elements Settings Page

Fixed table of the 45 master-element/integrator-line definitions.
User can edit Element Name and Wavelength for each ITG definition.
ITG No. is read-only and serves as the primary key.

Columns:
- ITG No.: Master-element/integrator-line number (fixed, read-only)
- Element Name: Element symbol/name (editable, may be empty)
- Wavelength: Wavelength in nm (editable)

Rules:
- The configured number of rows is fixed; ITG No. cannot be changed
- Element Name may be empty for unused channels
- Element Names must be unique (manual 5.18: "Do not enter the same name").
  Compared ignoring case and surrounding spaces, because later pages match
  element keys case-insensitively.

Two lines of one element get two names, e.g. MN1 (293.3 nm) and MN2
(290.0 nm). Reporting both lines under one name ("channel skip") is done on
Page 3's NAME column, which does allow repeats (manual 5.6).
"""

import json

from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel,
    QPushButton, QFrame, QTableWidget, QTableWidgetItem,
    QHeaderView, QAbstractItemView, QMessageBox, QFileDialog, QSizePolicy
)
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor

from import_data.constants import ELEMENT_CHANNEL_COUNT
from core.persistence.database import get_session
from core.persistence.models import MasterElement


def find_duplicate_element_names(rows) -> dict[str, list[int]]:
    """Return {name: [itg, ...]} for every non-blank name used on 2+ ITGs.

    Names are compared ignoring case and surrounding spaces. The returned key
    is the name as first written.
    """
    first_spelling: dict[str, str] = {}
    itgs_by_key: dict[str, list[int]] = {}

    for row in rows:
        name = str(row.get("ele_name") or "").strip()
        if not name:
            continue
        key = name.upper()
        first_spelling.setdefault(key, name)
        itgs_by_key.setdefault(key, []).append(row.get("itg_no"))

    return {
        first_spelling[key]: itgs
        for key, itgs in itgs_by_key.items()
        if len(itgs) > 1
    }


class MasterElementsPage(QWidget):

    def __init__(self, main_window):
        super().__init__()
        self.main_window = main_window
        self.setObjectName("pageSurface")

        self.setAutoFillBackground(True)
        p = self.palette()
        p.setColor(self.backgroundRole(), Qt.GlobalColor.lightGray)
        self.setPalette(p)

        self._build_ui()
        self._load()

    # =========================================================================
    # UI Construction
    # =========================================================================

    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # ── Title Bar ──────────────────────────────────────────────────────
        bar = QLabel("Master Elements")
        bar.setObjectName("pageHeader")
        bar.setMinimumHeight(36)
        bar.setMaximumHeight(44)
        bar.setContentsMargins(12, 0, 0, 0)
        bar.setAlignment(Qt.AlignmentFlag.AlignVCenter)
        bar.setStyleSheet(
            "background:#5c9bd5;"
            "color:white;"
            "font:bold 10pt Arial;"
        )
        root.addWidget(bar)

        # ── Outer Frame ──────────────────────────────────────────────────
        outer = QFrame()
        outer.setFrameShape(QFrame.Shape.Box)
        outer.setFrameShadow(QFrame.Shadow.Sunken)
        outer.setLineWidth(2)
        outer.setStyleSheet("background:white;")
        root.addWidget(outer, stretch=1)

        ol = QVBoxLayout(outer)
        ol.setContentsMargins(0, 0, 0, 0)

        inner = QWidget()
        inner.setAutoFillBackground(True)
        ip = inner.palette()
        ip.setColor(inner.backgroundRole(), Qt.GlobalColor.lightGray)
        inner.setPalette(ip)

        ml = QVBoxLayout(inner)
        self.content_layout = ml
        ml.setContentsMargins(20, 16, 20, 12)
        ml.setSpacing(8)

        # ── Table Frame ──────────────────────────────────────────────────
        table_frame = QFrame()
        self.table_frame = table_frame
        table_frame.setObjectName("contentCard")
        table_frame.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Expanding,
        )

        self.table = QTableWidget(ELEMENT_CHANNEL_COUNT, 3)
        self.table.setHorizontalHeaderLabels(
            ["ITG No.", "Element Name", "Wavelength"]
        )

        self.table.setStyleSheet(
            "QTableWidget{"
            "background:white;"
            "color:black;"
            "border:none;"
            "gridline-color:#888888;"
            "font:9pt Arial;"
            "}"
            "QTableWidget::item{"
            "border:1px solid #888888;"
            "padding:0px 4px;"
            "color:black;"
            "}"
            "QHeaderView::section{"
            "background:#0078d7;"
            "color:white;"
            "font:bold 9pt Arial;"
            "border:1px solid #888888;"
            "padding:2px 4px;"
            "}"
            "QTableWidget::item:selected{"
            "background:#cce5ff;"
            "color:black;"
            "}"
            "QTableWidget::item:!selected{"
            "color:black;"
            "}"
            "QLineEdit{"
            "background:white;"
            "color:black;"
            "}"
        )

        # Column widths
        self.table.setColumnWidth(0, 80)
        self.table.setColumnWidth(1, 220)
        self.table.setColumnWidth(2, 180)
        self.table.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Expanding,
        )

        # Keep the channel identifier compact while editable fields use the
        # available laptop width.
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)

        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(
            QAbstractItemView.SelectionBehavior.SelectRows
        )
        self.table.setEditTriggers(
            QAbstractItemView.EditTrigger.DoubleClicked |
            QAbstractItemView.EditTrigger.SelectedClicked |
            QAbstractItemView.EditTrigger.EditKeyPressed
        )

        self.table.verticalHeader().setDefaultSectionSize(27)
        self.table.setVerticalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAsNeeded
        )

        # ── Fill rows with fixed ITG numbers ─────────────────────────────
        for row in range(ELEMENT_CHANNEL_COUNT):
            itg_no = row + 1

            # ITG No. column: read-only
            itg_item = QTableWidgetItem(str(itg_no))
            itg_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            itg_item.setFlags(
                Qt.ItemFlag.ItemIsSelectable |
                Qt.ItemFlag.ItemIsEnabled
            )
            itg_item.setBackground(QColor("#e8e8e8"))
            itg_item.setForeground(QColor("black"))
            self.table.setItem(row, 0, itg_item)

            # Element Name column: editable
            name_item = QTableWidgetItem("")
            name_item.setTextAlignment(
                Qt.AlignmentFlag.AlignLeft |
                Qt.AlignmentFlag.AlignVCenter
            )
            name_item.setForeground(QColor("black"))
            self.table.setItem(row, 1, name_item)

            # Wavelength column: editable
            wl_item = QTableWidgetItem("")
            wl_item.setTextAlignment(
                Qt.AlignmentFlag.AlignLeft |
                Qt.AlignmentFlag.AlignVCenter
            )
            wl_item.setForeground(QColor("black"))
            self.table.setItem(row, 2, wl_item)

        table_layout = QVBoxLayout(table_frame)
        table_layout.setContentsMargins(0, 0, 0, 0)
        table_layout.setSpacing(0)
        table_layout.addWidget(self.table)

        ml.addWidget(table_frame, stretch=1)

        # ── Buttons ──────────────────────────────────────────────────────
        btn_row = QHBoxLayout()
        self.button_row = btn_row
        btn_row.setSpacing(6)

        btn_style = (
            "QPushButton{"
            "background:#d4d0c8;"
            "color:black;"
            "border:2px outset #aaaaaa;"
            "font:9pt Arial;"
            "padding:4px 12px;"
            "min-width:60px;"
            "}"
            "QPushButton:pressed{"
            "border:2px inset #888888;"
            "}"
        )

        for label, slot in [
            ("Save", self._on_save),
            ("Export", self._on_export),
            ("Import", self._on_import),
        ]:
            b = QPushButton(label)
            b.setObjectName("primaryButton" if label == "Save" else "secondaryButton")
            b.setStyleSheet(btn_style)
            b.clicked.connect(slot)
            btn_row.addWidget(b)

        btn_row.addStretch()
        ml.addLayout(btn_row)

        ol.addWidget(inner)

    # =========================================================================
    # Data
    # =========================================================================

    def _load(self):
        """Load element names and wavelengths from DB into the table."""
        session = get_session()
        try:
            rows = session.query(MasterElement).order_by(
                MasterElement.itg_no
            ).all()

            # Clear existing editable cells
            for row in range(ELEMENT_CHANNEL_COUNT):
                self.table.item(row, 1).setText("")
                self.table.item(row, 2).setText("")

            # Fill from DB
            for r in rows:
                if 1 <= r.itg_no <= ELEMENT_CHANNEL_COUNT:
                    row = r.itg_no - 1
                    self.table.item(row, 1).setText(r.ele_name or "")
                    self.table.item(row, 2).setText(r.wavelength or "")

        finally:
            session.close()

    def _collect(self) -> list:
        """Collect data from table into a list of dictionaries."""
        rows = []

        for row in range(ELEMENT_CHANNEL_COUNT):
            name_item = self.table.item(row, 1)
            wl_item = self.table.item(row, 2)

            name = name_item.text().strip() if name_item else ""
            wavelength = wl_item.text().strip() if wl_item else ""

            rows.append({
                "itg_no": row + 1,
                "ele_name": name,
                "wavelength": wavelength,
            })

        return rows

    def _validate_rows(self, rows) -> bool:
        """
        Validate master element rows.

        Empty element names are allowed. ITG numbers must be in range and
        unique, and non-blank element names must be unique.
        """
        seen_itg = set()

        for r in rows:
            itg = r.get("itg_no")

            if not isinstance(itg, int):
                QMessageBox.warning(
                    self,
                    "Invalid ITG",
                    "Invalid ITG number found."
                )
                return False

            if itg < 1 or itg > ELEMENT_CHANNEL_COUNT:
                QMessageBox.warning(
                    self,
                    "Invalid ITG",
                    f"ITG number {itg} must be between 1 and {ELEMENT_CHANNEL_COUNT}."
                )
                return False

            if itg in seen_itg:
                QMessageBox.warning(
                    self,
                    "Duplicate ITG",
                    f"Duplicate ITG number {itg} found."
                )
                return False

            seen_itg.add(itg)

        duplicates = find_duplicate_element_names(rows)
        if duplicates:
            lines = "\n".join(
                f"  {name}: ITG {', '.join(str(i) for i in itgs)}"
                for name, itgs in duplicates.items()
            )
            QMessageBox.warning(
                self,
                "Duplicate Element Name",
                "Each element name can be used on only one ITG "
                "(manual 5.18).\n\n"
                f"{lines}\n\n"
                "Rename all but one of them, then save again. Nothing was saved.",
            )
            return False

        return True

    # =========================================================================
    # Actions
    # =========================================================================

    def _on_save(self):
        rows = self._collect()

        if not self._validate_rows(rows):
            return

        session = get_session()
        try:
            # Clear all existing entries
            session.query(MasterElement).delete()

            # Insert the configured number of channel rows.
            for r in rows:
                session.add(MasterElement(
                    itg_no=r["itg_no"],
                    ele_name=r["ele_name"],
                    wavelength=r["wavelength"],
                ))

            session.commit()

            QMessageBox.information(
                self,
                "Saved",
                f"Master elements saved successfully.\n"
                f"{len(rows)} channels configured."
            )

        except Exception as e:
            session.rollback()
            QMessageBox.critical(self, "Save Failed", str(e))

        finally:
            session.close()

    def _on_export(self):
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Export Master Elements",
            "master_elements.json",
            "JSON Files (*.json)"
        )

        if not path:
            return

        try:
            with open(path, "w") as f:
                json.dump(
                    {"master_elements": self._collect()},
                    f,
                    indent=2
                )

            QMessageBox.information(
                self,
                "Exported",
                f"Master elements exported to:\n{path}"
            )

        except Exception as e:
            QMessageBox.critical(self, "Export Failed", str(e))

    def _on_import(self):
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Import Master Elements",
            "",
            "JSON Files (*.json)"
        )

        if not path:
            return

        try:
            with open(path, "r") as f:
                data = json.load(f)

            rows = data.get("master_elements", [])

            if not rows:
                QMessageBox.warning(
                    self,
                    "Import Failed",
                    "No master_elements found in file."
                )
                return

            itg_map = {}

            for r in rows:
                try:
                    itg = int(r.get("itg_no", 0))
                except (ValueError, TypeError):
                    itg = 0

                if itg < 1 or itg > ELEMENT_CHANNEL_COUNT:
                    QMessageBox.warning(
                        self,
                        "Import Failed",
                    f"Invalid ITG No. '{itg}' – must be between 1 and {ELEMENT_CHANNEL_COUNT}."
                    )
                    return

                if itg in itg_map:
                    QMessageBox.warning(
                        self,
                        "Import Failed",
                        f"Duplicate ITG No. '{itg}' found in import file."
                    )
                    return

                name = r.get("ele_name", "")
                wavelength = r.get("wavelength", "")

                if name is None:
                    name = ""
                if wavelength is None:
                    wavelength = ""

                name = str(name).strip()
                wavelength = str(wavelength).strip()

                # Empty names are allowed. Duplicate names are loaded into
                # the table so they can be fixed; Save refuses them.
                itg_map[itg] = (name, wavelength)

            # Clear all editable cells first
            for row in range(ELEMENT_CHANNEL_COUNT):
                self.table.item(row, 1).setText("")
                self.table.item(row, 2).setText("")

            # Apply imported rows
            for itg, (name, wavelength) in itg_map.items():
                row = itg - 1
                self.table.item(row, 1).setText(name)
                self.table.item(row, 2).setText(wavelength)

            QMessageBox.information(
                self,
                "Imported",
                f"Imported {len(itg_map)} element entries.\n\n"
                "Click Save to store them in the database."
            )

        except Exception as e:
            QMessageBox.critical(self, "Import Failed", str(e))

    # =========================================================================
    # Fullscreen mode
    # =========================================================================

    def wants_fullscreen(self) -> bool:
        return True
