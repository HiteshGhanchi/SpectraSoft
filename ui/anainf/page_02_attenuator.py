"""
SpectraSoft — Page 2: Attenuator Settings

This page sets the sensitivity (ATT) for each element channel.
ATT values range from 0 to 63 and control the gain of each PMT detector.

Columns:
- Element: Element name (read-only, from master table)
- ITG: Integrator number (read-only, from master table)
- W.L.: Wavelength (read-only, from master table)
- ATT: Attenuator value (0-63, editable)

Rules:
- ATT values must be between 0 and 63
- Values are saved per element per group, keyed by ITG No.
- Each element can have only one ATT value

Saved JSON example:
{
    "rows": [
        {"itg_no": 1, "element": "FE", "wavelength": "271.4", "att_value": 45},
        {"itg_no": 2, "element": "C", "wavelength": "193.0", "att_value": 12},
        {"itg_no": 3, "element": "SI", "wavelength": "212.4", "att_value": 30},
        ...
    ]
}
"""

from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, 
    QPushButton, QFrame, QTableWidget,
    QTableWidgetItem, QAbstractItemView,
    QMessageBox, QScrollArea, QSizePolicy
)
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor

from core.persistence.database import get_session
from core.persistence.models import AnalyticalGroup, MasterElement
from ui.anainf.page_03_channel import selected_itg_numbers


INPUT_GUIDE = (
    "What to enter (manual 5.5): ATT is the detector sensitivity for each "
    "channel, a whole number from 0 to 63. It is filled in automatically by "
    "Attenuator Adjustment, and can also be typed here."
)


def ordered_selected_elements(channel_data: list[dict], master_elements: list) -> list:
    """Resolve selected ITGs to master elements in analytical order."""
    by_itg = {}
    for element in master_elements or []:
        raw_itg = element.itg_no if hasattr(element, "itg_no") else element.get("itg_no")
        try:
            itg = int(raw_itg)
        except (TypeError, ValueError):
            continue
        by_itg[itg] = element

    resolved = []
    seen = set()
    for itg in selected_itg_numbers(channel_data):
        if itg in seen or itg not in by_itg:
            continue
        seen.add(itg)
        resolved.append(by_itg[itg])
    return resolved


def merge_att_rows(saved_rows: list, shown_rows: list) -> dict:
    """Rows for the channels on screen, plus saved rows for all other channels.

    The manual keeps an ATT for every integrator (5.5), so taking a channel off
    the analytical list must not erase the sensitivity that was adjusted for it.
    """
    shown = {int(row["itg_no"]) for row in shown_rows}
    kept = []
    for row in saved_rows or []:
        try:
            itg = int(row.get("itg_no"))
        except (AttributeError, TypeError, ValueError):
            continue
        if itg not in shown:
            kept.append(dict(row))
    return {"rows": shown_rows + kept}


class AttenuatorPage(QWidget):

    def __init__(self, main_window, group_id: int, group_name: str):
        super().__init__()
        self.main_window = main_window
        self.group_id = group_id
        self.group_name = group_name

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
        bar = QLabel(f"Attenuator Settings - {self.group_name}")
        bar.setFixedHeight(24)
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

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setStyleSheet("border:none;")
        ol.addWidget(scroll)

        inner = QWidget()
        inner.setAutoFillBackground(True)
        ip = inner.palette()
        ip.setColor(inner.backgroundRole(), Qt.GlobalColor.lightGray)
        inner.setPalette(ip)
        scroll.setWidget(inner)

        ml = QVBoxLayout(inner)
        ml.setContentsMargins(20, 16, 20, 12)
        ml.setSpacing(8)

        # ── Table Title ──────────────────────────────────────────────────
        title = QLabel("ATTENUATOR SETTINGS")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title.setStyleSheet(
            "QLabel{"
            "background:#d4d0c8;"
            "color:black;"
            "font:bold 10pt Arial;"
            "border:1px solid #888888;"
            "padding:3px 0px;"
            "}"
        )
        ml.addWidget(title)

        self._selection_hint = QLabel()
        self._selection_hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._selection_hint.setStyleSheet(
            "QLabel{color:#666666;font:9pt Arial;background:#d4d0c8;padding:3px;}"
        )
        ml.addWidget(self._selection_hint)

        guide = QLabel(INPUT_GUIDE)
        guide.setWordWrap(True)
        guide.setStyleSheet(
            "QLabel{color:#666666;font:9pt Arial;background:#d4d0c8;padding:3px;}"
        )
        ml.addWidget(guide)

        # ── Tables Container ─────────────────────────────────────────────
        tables_container = QHBoxLayout()
        tables_container.setSpacing(20)
        tables_container.setAlignment(Qt.AlignmentFlag.AlignCenter)

        
        # Tables are created empty first.
        # Actual element loading happens in self._load()
        self._left_table = self._create_table(1)
        self._right_table = self._create_table(1)

        tables_container.addWidget(self._left_table)
        tables_container.addWidget(self._right_table)

        # Wrap in a container with stretch for centering
        wrapper = QHBoxLayout()
        wrapper.addStretch()
        wrapper.addLayout(tables_container)
        wrapper.addStretch()

        ml.addLayout(wrapper)
        ml.addStretch()

        # ── Bottom Nav ──────────────────────────────────────────────────
        btn_bar = QWidget()
        btn_bar.setAutoFillBackground(True)
        bbp = btn_bar.palette()
        bbp.setColor(btn_bar.backgroundRole(), Qt.GlobalColor.lightGray)
        btn_bar.setPalette(bbp)

        bbl = QHBoxLayout(btn_bar)
        bbl.setContentsMargins(12, 4, 12, 8)
        bbl.setSpacing(4)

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

        for txt, slot in [
            ("OK", self._on_ok),
            ("Next", self._on_next),
            ("Pre.", self._on_pre),
            ("Print", self._on_print),
        ]:
            b = QPushButton(txt)
            b.setStyleSheet(btn_style)
            b.clicked.connect(slot)
            bbl.addWidget(b)

        bbl.addStretch()

        canc = QPushButton("Cancel")
        canc.setStyleSheet(btn_style)
        canc.clicked.connect(self._on_cancel)
        bbl.addWidget(canc)

        root.addWidget(btn_bar)

    # =========================================================================
    # Table Creation
    # =========================================================================

    def _create_table(self, row_count: int) -> QTableWidget:
        """Create a single Excel-style table with 4 columns."""
        table = QTableWidget()
        table.setColumnCount(4)
        table.setHorizontalHeaderLabels(["Element", "ITG", "W.L.", "ATT"])

        # Excel-style table styling
        table.setStyleSheet(
            "QTableWidget{"
            "background:white;"
            "color:black;"
            "border:1px solid #888888;"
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
        table.setColumnWidth(0, 70)   # Element
        table.setColumnWidth(1, 50)   # ITG
        table.setColumnWidth(2, 80)   # Wavelength
        table.setColumnWidth(3, 70)   # ATT

        # Turn off scrollbars to avoid layout shifting
        table.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        table.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        table.verticalHeader().setVisible(False)
        table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectItems)
        table.setEditTriggers(
            QAbstractItemView.EditTrigger.DoubleClicked |
            QAbstractItemView.EditTrigger.SelectedClicked |
            QAbstractItemView.EditTrigger.EditKeyPressed
        )

        # Row height - 27px consistent
        table.verticalHeader().setDefaultSectionSize(27)

        # Set row count
        table.setRowCount(row_count)

        # Preserve a readable minimum while allowing each table to use the
        # available laptop width.
        table.setMinimumWidth(274)
        table.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Fixed,
        )

        # Height: rows × 27 + header (27) + borders
        table_height = (row_count * 27) + 27 + 3
        table.setFixedHeight(table_height)

        return table

    # =========================================================================
    # Table Population
    # =========================================================================

    def _populate_table(self, table, elements):
        """Populate a table with element data."""
        session = get_session()
        try:
            saved_values = {}
            g = session.get(AnalyticalGroup, self.group_id)
            if g and g.page_02_attenuator and g.page_02_attenuator.get("rows"):
                for r in g.page_02_attenuator["rows"]:
                    # Use itg_no as the key if present, else fallback to (element, wavelength)
                    itg = r.get("itg_no")
                    if itg is not None:
                        saved_values[itg] = r.get("att_value", 0)
                    else:
                        # old format: fallback to (element, wavelength)
                        saved_values[(r["element"], r["wavelength"])] = r.get("att_value", 0)
        finally:
            session.close()

        for row, me in enumerate(elements):
            if me is None:
                # Empty row (padding)
                for col in range(4):
                    item = QTableWidgetItem("")
                    item.setFlags(Qt.ItemFlag.NoItemFlags)
                    if col < 3:
                        item.setBackground(QColor("#e8e8e8"))
                    else:
                        item.setBackground(QColor("white"))
                    table.setItem(row, col, item)
                continue

            # Handle both model objects and dicts
            if hasattr(me, 'ele_name'):
                ele = me.ele_name or ""
                itg = me.itg_no
                wl = me.wavelength or ""
            else:
                ele = me.get("ele_name", "")
                itg = me.get("itg_no", 0)
                wl = me.get("wavelength", "")

            # Element (read-only, grayish)
            ele_item = QTableWidgetItem(ele)
            ele_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            ele_item.setFlags(Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsEnabled)
            ele_item.setBackground(QColor("#e8e8e8"))
            ele_item.setForeground(QColor("black"))
            table.setItem(row, 0, ele_item)

            # ITG (read-only, grayish)
            itg_item = QTableWidgetItem(str(itg))
            itg_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            itg_item.setFlags(Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsEnabled)
            itg_item.setBackground(QColor("#e8e8e8"))
            itg_item.setForeground(QColor("black"))
            table.setItem(row, 1, itg_item)

            # Wavelength (read-only, grayish)
            wl_item = QTableWidgetItem(wl)
            wl_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            wl_item.setFlags(Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsEnabled)
            wl_item.setBackground(QColor("#e8e8e8"))
            wl_item.setForeground(QColor("black"))
            table.setItem(row, 2, wl_item)

            # ATT value (editable, white)
            # Try to get saved value using itg_no first, then fallback
            att = 0
            if itg in saved_values:
                att = saved_values[itg]
            else:
                # fallback to old key format
                att = saved_values.get((ele, wl), 0)
            att_item = QTableWidgetItem(str(att))
            att_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            att_item.setForeground(QColor("black"))
            table.setItem(row, 3, att_item)

    # =========================================================================
    # Data Operations
    # =========================================================================

    def _collect(self) -> dict:
        """Collect data from both tables into a single dict."""
        rows = []

        for table in [self._left_table, self._right_table]:
            for row in range(table.rowCount()):
                ele_item = table.item(row, 0)
                itg_item = table.item(row, 1)
                wl_item = table.item(row, 2)
                att_item = table.item(row, 3)

                if ele_item and itg_item and wl_item and att_item:
                    ele = ele_item.text().strip()
                    itg_str = itg_item.text().strip()
                    wl = wl_item.text().strip()
                    att_text = att_item.text().strip()

                    # Skip blank padding rows
                    if not ele or not itg_str:
                        continue

                    itg_no = int(itg_str)
                    att_val = int(att_text)

                    rows.append({
                        "itg_no": itg_no,
                        "element": ele,
                        "wavelength": wl,
                        "att_value": att_val,
                    })

        return {"rows": rows}

    def _save(self):
        """Save data to database."""
        session = get_session()
        try:
            g = session.get(AnalyticalGroup, self.group_id)
            if g:
                g.page_02_attenuator = merge_att_rows(
                    (g.page_02_attenuator or {}).get("rows", []),
                    self._collect()["rows"],
                )
                session.commit()
        finally:
            session.close()

    def _load(self):
        """Reload ATT rows for the active group's selected analytical channels."""
        session = get_session()
        try:
            group = session.get(AnalyticalGroup, self.group_id)
            channel_data = (
                group.page_03_channel
                if group and isinstance(group.page_03_channel, list)
                else []
            )
            master_elements = session.query(MasterElement).order_by(
                MasterElement.itg_no
            ).all()
            elements = ordered_selected_elements(channel_data, master_elements)

            if not elements:
                self._selection_hint.setText(
                    "No analytical channels selected. Return to Order of Analytical Channel & Internal Standard."
                )
                self._left_table.setRowCount(1)
                self._right_table.setRowCount(1)
                self._populate_table(self._left_table, [None])
                self._populate_table(self._right_table, [None])
                return

            self._selection_hint.setText(
                f"Showing ATT for {len(elements)} selected analytical channel(s)."
            )

            half = (len(elements) + 1) // 2
            left_elements = elements[:half]
            right_elements = elements[half:]

            # Pad to same length
            max_rows = max(len(left_elements), len(right_elements))
            if len(left_elements) < max_rows:
                left_elements = left_elements + [None] * (max_rows - len(left_elements))
            if len(right_elements) < max_rows:
                right_elements = right_elements + [None] * (max_rows - len(right_elements))

            # Save current ATT values (from DB)
            saved_values = {}
            if group and group.page_02_attenuator and group.page_02_attenuator.get("rows"):
                for r in group.page_02_attenuator["rows"]:
                    itg = r.get("itg_no")
                    if itg is not None:
                        saved_values[int(itg)] = r.get("att_value", 0)
                    else:
                        saved_values[(r["element"], r["wavelength"])] = r.get("att_value", 0)

            # Update table heights based on new row count
            self._left_table.setRowCount(max_rows)
            self._right_table.setRowCount(max_rows)

            # Recalculate table height
            table_height = (max_rows * 27) + 27 + 3
            self._left_table.setFixedHeight(table_height)
            self._right_table.setFixedHeight(table_height)

            # Repopulate
            self._repopulate_table(self._left_table, left_elements, saved_values)
            self._repopulate_table(self._right_table, right_elements, saved_values)

        finally:
            session.close()

    def _repopulate_table(self, table, elements, saved_values):
        """Repopulate a table with saved data."""
        for row, me in enumerate(elements):
            if me is None:
                for col in range(4):
                    item = QTableWidgetItem("")
                    item.setFlags(Qt.ItemFlag.NoItemFlags)
                    if col < 3:
                        item.setBackground(QColor("#e8e8e8"))
                    else:
                        item.setBackground(QColor("white"))
                    table.setItem(row, col, item)
                continue

            if hasattr(me, 'ele_name'):
                ele = me.ele_name or ""
                itg = me.itg_no
                wl = me.wavelength or ""
            else:
                ele = me.get("ele_name", "")
                itg = me.get("itg_no", 0)
                wl = me.get("wavelength", "")

            # Element (read-only, grayish)
            ele_item = QTableWidgetItem(ele)
            ele_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            ele_item.setFlags(Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsEnabled)
            ele_item.setBackground(QColor("#e8e8e8"))
            ele_item.setForeground(QColor("black"))
            table.setItem(row, 0, ele_item)

            # ITG (read-only, grayish)
            itg_item = QTableWidgetItem(str(itg))
            itg_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            itg_item.setFlags(Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsEnabled)
            itg_item.setBackground(QColor("#e8e8e8"))
            itg_item.setForeground(QColor("black"))
            table.setItem(row, 1, itg_item)

            # Wavelength (read-only, grayish)
            wl_item = QTableWidgetItem(wl)
            wl_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            wl_item.setFlags(Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsEnabled)
            wl_item.setBackground(QColor("#e8e8e8"))
            wl_item.setForeground(QColor("black"))
            table.setItem(row, 2, wl_item)

            # ATT value (editable, white)
            att = saved_values.get(itg, 0) if itg in saved_values else saved_values.get((ele, wl), 0)
            att_item = QTableWidgetItem(str(att))
            att_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            att_item.setForeground(QColor("black"))
            table.setItem(row, 3, att_item)

    # =========================================================================
    # Message Box Helper
    # =========================================================================

    def _show_msg(self, title, text, icon=QMessageBox.Icon.Information):
        """Show a styled message box."""
        msg = QMessageBox(self)
        msg.setIcon(icon)
        msg.setWindowTitle(title)
        msg.setText(text)
        msg.setStyleSheet(
            "QLabel{color:black;font:9pt Arial;}"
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
        msg.exec()

    def _show_question(self, title, text):
        """Show a styled question dialog."""
        msg = QMessageBox(self)
        msg.setIcon(QMessageBox.Icon.Question)
        msg.setWindowTitle(title)
        msg.setText(text)
        msg.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        msg.setStyleSheet(
            "QLabel{color:black;font:9pt Arial;}"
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
        return msg.exec()
    
    def _validate_att_values(self) -> bool:
        """Validate that all ATT values are integers between 0 and 63."""
        for table in [self._left_table, self._right_table]:
            for row in range(table.rowCount()):
                ele_item = table.item(row, 0)
                itg_item = table.item(row, 1)
                att_item = table.item(row, 3)

                if not ele_item or not itg_item or not att_item:
                    continue

                ele = ele_item.text().strip()
                itg = itg_item.text().strip()
                att_text = att_item.text().strip()

                # Skip blank padding rows
                if not ele or not itg:
                    continue

                if att_text == "":
                    self._show_msg(
                        "Invalid ATT",
                        f"ATT value is empty for element '{ele}'.",
                        QMessageBox.Icon.Warning
                    )
                    return False

                try:
                    att_value = int(att_text)
                except ValueError:
                    self._show_msg(
                        "Invalid ATT",
                        f"ATT value for element '{ele}' must be a number between 0 and 63.",
                        QMessageBox.Icon.Warning
                    )
                    return False

                if att_value < 0 or att_value > 63:
                    self._show_msg(
                        "Invalid ATT",
                        f"ATT value for element '{ele}' must be between 0 and 63.",
                        QMessageBox.Icon.Warning
                    )
                    return False

        return True

    # =========================================================================
    # Buttons
    # =========================================================================

    def _on_ok(self):
        if not self._validate_att_values():
            return

        self._save()
        self._show_msg("Saved", "Attenuator settings saved successfully.")


    def _on_next(self):
        if not self._validate_att_values():
            return

        self._save()

        from ui.anainf.page_04_drift import DriftCorrectionPage
        self.main_window.set_right_widget(
            DriftCorrectionPage(self.main_window, self.group_id, self.group_name)
        )


    def _on_pre(self):
        if not self._validate_att_values():
            return

        self._save()

        from ui.anainf.page_03_channel import ChannelPage
        self.main_window.set_right_widget(
            ChannelPage(self.main_window, self.group_id, self.group_name)
        )

    def _on_print(self):
        self._show_msg("Print", "Print coming soon.")

    def _on_cancel(self):
        if self._show_question("Cancel", "Discard changes?") == QMessageBox.StandardButton.Yes:
            self.main_window._show_home_content()
