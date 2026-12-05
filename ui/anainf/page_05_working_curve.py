"""
SpectraSoft — Page 5: Working Curve Coefficients & Channel Skip

This page stores polynomial coefficients used to convert drift-corrected
intensity INT.2 into concentration.

Formula:
    C = a*I^3 + b*I^2 + c*I + d

Rows are generated from Page 3 active analytical channels.

Manual-style columns:
- ELE: Element name from Page 3
- NAME: Display/report name from Page 3
- a: Cubic coefficient
- b: Quadratic coefficient
- c: Linear coefficient
- d: Intercept
- Y/N: Working curve / 100% correction flag
        I = Internal Standard
        Y = 100% correction active
        N = 100% correction inactive
        blank = unset/manual
- SKIP: Channel skip marker, normally blank or "+"
- POINT: Skip point / threshold, default 0.00000

Important:
- No PDF/example coefficient values are inserted automatically.
- Neutral/default equation is:
      a = 0.00000000
      b = 0.00000000
      c = 1.00000000
      d = 0.00000000
  which means C = I.
- Coefficients are editable.
- Y/N, SKIP, and POINT are editable.
- Coefficients are usually auto-filed later by Regression module.
- Previous saved coefficients are backed up before each save.
- Saved coefficients are tied to the selected Analytical Group.
"""

from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel,
    QPushButton, QFrame, QMessageBox,
    QTableWidget, QTableWidgetItem, QHeaderView,
    QAbstractItemView
)
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor

from ui.analysis.job_page_style import (
    PRIMARY,
    SECONDARY_BUTTON,
    _filled_button,
    style_table,
)
from ui.theme import COLORS
from core.persistence.database import get_session
from core.persistence.models import AnalyticalGroup
from core.persistence.working_curve_repository import (
    activate_curve,
    list_curves,
    retire_curve,
    update_active_curve_coefficients,
)


def restyle_working_curve_page(page) -> None:
    """Give Page 5 the application's look (same as the drift job pages)."""
    page.setStyleSheet("")
    palette = page.palette()
    palette.setColor(page.backgroundRole(), Qt.GlobalColor.white)
    page.setPalette(palette)

    page._title_bar.setFixedHeight(40)
    page._title_bar.setContentsMargins(14, 0, 0, 0)
    page._title_bar.setStyleSheet(
        f"background:{COLORS['shell']};color:{COLORS['shell_text']};"
        "font-size:12pt;font-weight:700;"
    )
    page._outer.setFrameShape(QFrame.Shape.NoFrame)
    page._outer.setStyleSheet(f"background:{COLORS['canvas']};")
    page._outer.layout().setContentsMargins(18, 14, 18, 10)
    page._outer.layout().setSpacing(10)

    page._page_title.setFixedHeight(30)
    page._page_title.setStyleSheet(
        f"QLabel{{background:transparent;color:{COLORS['shell']};"
        "font-size:11pt;font-weight:700;border:none;}"
    )
    page._note.setFixedHeight(46)
    page._note.setStyleSheet(
        f"QLabel{{background:{COLORS['blue_soft']};color:{COLORS['shell']};"
        f"border:1px solid {COLORS['border']};border-radius:6px;"
        "padding:8px 12px;font-size:10pt;}}"
    )
    page._versions_title.setStyleSheet(
        f"color:{COLORS['muted']};font-size:9pt;font-weight:700;background:transparent;"
    )
    page._info_label.setStyleSheet(
        f"color:{COLORS['muted']};font-size:9pt;background:transparent;border:none;"
    )

    style_table(page.table)
    page.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectItems)
    page.table.verticalHeader().setDefaultSectionSize(30)
    header = page.table.horizontalHeader()
    for col in range(len(page.HEADERS)):
        header.setSectionResizeMode(col, QHeaderView.ResizeMode.Stretch)
    style_table(page.curve_versions)
    page.curve_versions.verticalHeader().setDefaultSectionSize(28)
    page.curve_versions.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)

    page._btn_bar.setStyleSheet("background:transparent;")
    page._btn_bar.layout().setContentsMargins(18, 4, 18, 12)
    page._btn_bar.layout().setSpacing(8)
    for button in page.findChildren(QPushButton):
        button.setProperty("keepStyle", True)
        button.setFixedHeight(32)
        button.setMinimumWidth(96)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        if button.text() == "OK":
            button.setStyleSheet(_filled_button(*PRIMARY))
        else:
            button.setStyleSheet(SECONDARY_BUTTON)


CURVE_KEYS = ("a", "b", "c", "d", "yn", "norm", "skip", "point")


def merge_curve_rows(saved_rows: list, fresh_rows: list) -> list:
    """Give each Page 3 channel its own saved working-curve row.

    The AR number identifies a row (manual 5.5, notes 1 and 2: even a repeated
    ITG is told apart by its AR number), so two channels that share a NAME or an
    ITG (channel skip) keep separate coefficients. The ITG saved with a row is a
    safety check: if AR n now holds a different channel than when it was saved
    (Page 3 was edited), its old coefficients do not fit it, so the row is reset
    to the neutral curve and marked ``reset`` so the page can say so.
    Rows saved before AR numbers were stored are matched by NAME, in order.
    An internal-standard row is fixed by the manual (a=0, b=0, c=1, d=0, Y/N=I).
    """
    by_ar, by_name = {}, {}
    for row in saved_rows or []:
        ar = str(row.get("ar_no", "")).strip()
        if ar:
            by_ar[ar] = row
        else:
            key = str(row.get("name") or row.get("element") or row.get("ele") or "")
            by_name.setdefault(key.strip().upper(), []).append(row)

    merged = []
    for fresh in fresh_rows:
        if fresh.get("internal"):
            merged.append(dict(fresh))
            continue
        ar = str(fresh.get("ar_no", "")).strip()
        name = str(fresh.get("name") or fresh.get("element") or "").strip().upper()
        saved = by_ar.get(ar)
        if saved is None:
            candidates = by_name.get(name) or []
            saved = candidates.pop(0) if candidates else None

        row = dict(fresh)
        if saved is not None:
            saved_itg = str(saved.get("itg", "")).strip()
            fresh_itg = str(fresh.get("itg", "")).strip()
            if saved_itg and fresh_itg and saved_itg != fresh_itg:
                row["reset"] = True
                merged.append(row)
                continue
            for key in CURVE_KEYS:
                if key in saved:
                    row[key] = saved[key]
            # Older saves kept the skip point in "skip".
            if "point" not in saved:
                try:
                    float(str(saved.get("skip", "")).strip())
                    row["point"] = saved.get("skip")
                    row["skip"] = ""
                except (TypeError, ValueError):
                    pass
        merged.append(row)
    return merged


def skip_rule_problems(rows: list) -> list:
    """Manual 5.8 channel-skip rules. rows: dicts with name, yn, skip, ar_no."""
    problems = []
    for index, row in enumerate(rows):
        if str(row.get("skip", "")).strip() != "+":
            continue
        ar = row.get("ar_no", index + 1)
        nxt = rows[index + 1] if index + 1 < len(rows) else None
        name = str(row.get("name", "")).strip().upper()
        if nxt is None or str(nxt.get("name", "")).strip().upper() != name:
            problems.append(
                f"AR-No. {ar}: the row after a '+' (low content) must be the high-content "
                "row with exactly the same name."
            )
            continue
        for item in (row, nxt):
            if str(item.get("yn", "")).strip().upper() != "Y":
                problems.append(
                    f"AR-No. {item.get('ar_no', '?')}: set Y/N to Y for both the low and "
                    "the high content row of a channel skip."
                )
        try:
            point = float(str(row.get("point", "") or 0))
        except ValueError:
            point = 0.0
        if point <= 0:
            problems.append(
                f"AR-No. {ar}: enter the POINT, the content where the curve changes "
                "from low to high content."
            )
        if str(nxt.get("skip", "")).strip() == "+":
            problems.append(
                f"AR-No. {nxt.get('ar_no', '?')}: only the low-content row carries '+'."
            )
    return problems


class WorkingCurvePage(QWidget):

    COL_AR = 0
    COL_NAME = 1
    COL_ELE = 2
    COL_A = 3
    COL_B = 4
    COL_C = 5
    COL_D = 6
    COL_YN = 7
    COL_SKIP = 8
    COL_POINT = 9

    HEADERS = [
        "AR-No.",
        "NAME",
        "ELE",
        "a",
        "b",
        "c",
        "d",
        "Y/N",
        "SKIP",
        "POINT",
    ]

    def __init__(self, main_window, group_id: int, group_name: str):
        super().__init__()

        self.main_window = main_window
        self.group_id = group_id
        self.group_name = group_name
        self._updating_table = False
        self._row_itgs = []
        self._row_ar = []
        self._row_internal = []

        self.setAutoFillBackground(True)
        p = self.palette()
        p.setColor(self.backgroundRole(), Qt.GlobalColor.lightGray)
        self.setPalette(p)

        self._build_ui()
        self._load()
        restyle_working_curve_page(self)

    # =========================================================================
    # UI
    # =========================================================================

    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # ── Title Bar ──────────────────────────────────────────────────────
        bar = QLabel(f"Working Curve Coefficients - {self.group_name}")
        bar.setFixedHeight(24)
        bar.setContentsMargins(12, 0, 0, 0)
        bar.setAlignment(Qt.AlignmentFlag.AlignVCenter)
        bar.setStyleSheet(
            "background:#5c9bd5;"
            "color:white;"
            "font:bold 10pt Arial;"
        )
        root.addWidget(bar)
        self._title_bar = bar

        # ── Outer Frame ──────────────────────────────────────────────────
        outer = QFrame()
        outer.setFrameShape(QFrame.Shape.Box)
        outer.setFrameShadow(QFrame.Shadow.Sunken)
        outer.setLineWidth(2)
        outer.setStyleSheet("background:#d4d0c8;")
        root.addWidget(outer, stretch=1)
        self._outer = outer

        outer_layout = QVBoxLayout(outer)
        outer_layout.setContentsMargins(14, 14, 14, 10)
        outer_layout.setSpacing(8)

        # ── Page Title ───────────────────────────────────────────────────
        title = QLabel("WORKING CURVE COEFFICIENTS & CHANNEL SKIP")
        title.setFixedHeight(24)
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
        outer_layout.addWidget(title)
        self._page_title = title

        # ── Help Note ────────────────────────────────────────────────────
        note = QLabel(
            "Y/N: I = Internal Standard, Y = 100% correction active, "
            "N = inactive. SKIP is normally blank or '+'. POINT defaults to 0.00000."
        )
        note.setFixedHeight(38)
        note.setWordWrap(True)
        note.setStyleSheet(
            "QLabel{"
            "background:#f0ece4;"
            "color:#555555;"
            "font:9pt Arial;"
            "border:1px solid #888888;"
            "padding:4px 6px;"
            "}"
        )
        outer_layout.addWidget(note)
        self._note = note

        # ── Table ────────────────────────────────────────────────────────
        self.table = QTableWidget()
        self.table.setColumnCount(len(self.HEADERS))
        self.table.setHorizontalHeaderLabels(self.HEADERS)

        self.table.setStyleSheet(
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
            "background:white;"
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
        )

        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectItems)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(
            QAbstractItemView.EditTrigger.DoubleClicked |
            QAbstractItemView.EditTrigger.SelectedClicked |
            QAbstractItemView.EditTrigger.EditKeyPressed
        )
        self.table.verticalHeader().setDefaultSectionSize(27)

        header = self.table.horizontalHeader()
        header.setSectionsClickable(False)
        header.setHighlightSections(False)
        header.setStretchLastSection(True)

        self.table.setColumnWidth(self.COL_AR, 70)
        self.table.setColumnWidth(self.COL_NAME, 80)
        self.table.setColumnWidth(self.COL_ELE, 80)
        self.table.setColumnWidth(self.COL_A, 105)
        self.table.setColumnWidth(self.COL_B, 105)
        self.table.setColumnWidth(self.COL_C, 105)
        self.table.setColumnWidth(self.COL_D, 105)
        self.table.setColumnWidth(self.COL_YN, 60)
        self.table.setColumnWidth(self.COL_SKIP, 60)
        self.table.setColumnWidth(self.COL_POINT, 90)

        for col in range(len(self.HEADERS)):
            header.setSectionResizeMode(col, QHeaderView.ResizeMode.Interactive)

        self.table.itemChanged.connect(self._on_item_changed)

        outer_layout.addWidget(self.table, stretch=1)

        self.curve_versions = QTableWidget(0, 6)
        self.curve_versions.setHorizontalHeaderLabels(
            ["Curve ID", "Element", "Type", "Status", "Points", "R² / RMSE"]
        )
        self.curve_versions.setStyleSheet(
            "QTableWidget{background:white;color:black;border:1px solid #888888;}"
            "QHeaderView::section{background:#0078d7;color:white;font-weight:bold;}"
        )
        self.curve_versions.setMaximumHeight(150)
        self._versions_title = QLabel("WORKING CURVE VERSIONS")
        outer_layout.addWidget(self._versions_title)
        outer_layout.addWidget(self.curve_versions)

        version_buttons = QHBoxLayout()
        self.activate_curve_button = QPushButton("Activate Selected Curve")
        self.activate_curve_button.setStyleSheet(self._button_style())
        self.activate_curve_button.clicked.connect(self._activate_selected_curve)
        version_buttons.addWidget(self.activate_curve_button)
        self.retire_curve_button = QPushButton("Retire Selected Curve")
        self.retire_curve_button.setStyleSheet(self._button_style())
        self.retire_curve_button.clicked.connect(self._retire_selected_curve)
        version_buttons.addWidget(self.retire_curve_button)
        version_buttons.addStretch()
        outer_layout.addLayout(version_buttons)

        # ── Info / Reset Row ─────────────────────────────────────────────
        ctrl_layout = QHBoxLayout()
        ctrl_layout.setSpacing(6)

        btn_reset = QPushButton("Reset Coefficients")
        btn_reset.setStyleSheet(self._button_style())
        btn_reset.clicked.connect(self._on_reset)
        ctrl_layout.addWidget(btn_reset)

        btn_restore = QPushButton("Restore Previous")
        btn_restore.setStyleSheet(self._button_style())
        btn_restore.clicked.connect(self._on_restore_previous)
        ctrl_layout.addWidget(btn_restore)

        ctrl_layout.addStretch()

        info_lbl = QLabel(
            "Coefficients are normally filed by Regression. Manual override is allowed."
        )
        info_lbl.setStyleSheet(
            "QLabel{"
            "color:#555555;"
            "font:9pt Arial;"
            "border:none;"
            "background:#d4d0c8;"
            "}"
        )
        ctrl_layout.addWidget(info_lbl)
        self._info_label = info_lbl

        outer_layout.addLayout(ctrl_layout)

        # ── Bottom Navigation ────────────────────────────────────────────
        btn_bar = QWidget()
        btn_bar.setAutoFillBackground(True)
        btn_bar.setStyleSheet("background:#d4d0c8;")

        nav = QHBoxLayout(btn_bar)
        nav.setContentsMargins(12, 4, 12, 8)
        nav.setSpacing(4)

        for text, slot in [
            ("OK", self._on_ok),
            ("Next", self._on_next),
            ("Previous", self._on_pre),
            ("Print", self._on_print),
        ]:
            btn = QPushButton(text)
            btn.setStyleSheet(self._button_style())
            btn.clicked.connect(slot)
            nav.addWidget(btn)

        nav.addStretch()

        cancel_btn = QPushButton("Cancel")
        cancel_btn.setStyleSheet(self._button_style())
        cancel_btn.clicked.connect(self._on_cancel)
        nav.addWidget(cancel_btn)

        root.addWidget(btn_bar)
        self._btn_bar = btn_bar

    # =========================================================================
    # Styles
    # =========================================================================

    def _button_style(self) -> str:
        return (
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

    # =========================================================================
    # Table Editing / Validation Helpers
    # =========================================================================

    def _on_item_changed(self, item: QTableWidgetItem):
        if self._updating_table:
            return

        col = item.column()
        text = item.text().strip()

        # Normalize Y/N column.
        if col == self.COL_YN:
            value = text.upper()

            if value not in ["", "I", "Y", "N"]:
                self._updating_table = True
                item.setText("")
                self._updating_table = False
                self._show_msg(
                    "Invalid Y/N",
                    "Y/N must be blank, I, Y, or N.",
                    QMessageBox.Icon.Warning
                )
                return

            if value != text:
                self._updating_table = True
                item.setText(value)
                self._updating_table = False

        # Normalize SKIP column.
        elif col == self.COL_SKIP:
            value = text.upper()

            if value not in ["", "+"]:
                self._updating_table = True
                item.setText("")
                self._updating_table = False
                self._show_msg(
                    "Invalid SKIP",
                    "SKIP must be blank or '+'.",
                    QMessageBox.Icon.Warning
                )
                return

            if value != text:
                self._updating_table = True
                item.setText(value)
                self._updating_table = False

    # =========================================================================
    # Page 3 Rows
    # =========================================================================

    def _rows_from_page3(self) -> list:
        """
        Build Page 5 rows from Page 3 active analytical rows.

        Internal Standard rows default to Y/N = I.
        Normal rows default to Y/N = Y.
        """
        session = get_session()

        try:
            group = session.get(AnalyticalGroup, self.group_id)

            if not group or not group.page_03_channel:
                return []

            page3_rows = group.page_03_channel
            referenced_itgs = set()

            for entry in page3_rows:
                try:
                    ise_ref = int(entry.get("ise_ref", 0))
                except (TypeError, ValueError):
                    ise_ref = 0

                if ise_ref > 0:
                    referenced_itgs.add(str(ise_ref))

            rows = []

            for idx, entry in enumerate(page3_rows):
                ele = str(entry.get("ele", "")).strip()
                name = str(entry.get("name", "")).strip()
                itg = str(entry.get("itg", "")).strip()

                display_key = name or ele or (f"ITG{itg}" if itg else "")

                if not display_key:
                    continue

                try:
                    own_ise_ref = int(entry.get("ise_ref", 0))
                except (TypeError, ValueError):
                    own_ise_ref = 0

                is_internal_standard = (
                    itg in referenced_itgs and own_ise_ref == 0
                )

                yn_default = "I" if is_internal_standard else "Y"

                rows.append({
                    "ar_no": str(idx + 1),
                    "itg": itg,
                    "internal": is_internal_standard,
                    "element": display_key,
                    "ele": ele or display_key,
                    "name": name or display_key,

                    # Neutral working curve:
                    # C = I
                    "a": "0.00000000",
                    "b": "0.00000000",
                    "c": "1.00000000",
                    "d": "0.00000000",

                    "yn": yn_default,
                    "norm": yn_default,
                    "skip": "",
                    "point": "0.00000",
                })

            return rows

        finally:
            session.close()

    # =========================================================================
    # Table Population
    # =========================================================================

    def _populate_table(self, rows: list):
        self._updating_table = True

        self.table.setRowCount(len(rows))
        self._row_itgs = [str(row.get("itg", "")) for row in rows]
        self._row_ar = [str(row.get("ar_no", i + 1)) for i, row in enumerate(rows)]
        self._row_internal = [bool(row.get("internal")) for row in rows]

        for row_idx, row_data in enumerate(rows):
            self._set_text_cell(
                row_idx,
                self.COL_AR,
                self._row_ar[row_idx],
                editable=False
            )

            self._set_text_cell(
                row_idx,
                self.COL_ELE,
                str(row_data.get("ele", row_data.get("element", ""))),
                editable=False
            )

            self._set_text_cell(
                row_idx,
                self.COL_NAME,
                str(row_data.get("name", row_data.get("element", ""))),
                editable=False
            )

            self._set_text_cell(
                row_idx,
                self.COL_A,
                self._normalize_float_text(row_data.get("a", ""), "0.00000000", 8)
            )
            self._set_text_cell(
                row_idx,
                self.COL_B,
                self._normalize_float_text(row_data.get("b", ""), "0.00000000", 8)
            )
            self._set_text_cell(
                row_idx,
                self.COL_C,
                self._normalize_float_text(row_data.get("c", ""), "1.00000000", 8)
            )
            self._set_text_cell(
                row_idx,
                self.COL_D,
                self._normalize_float_text(row_data.get("d", ""), "0.00000000", 8)
            )

            yn = str(
                row_data.get(
                    "yn",
                    row_data.get("norm", "Y")
                )
            ).strip().upper()

            if yn not in ["", "I", "Y", "N"]:
                yn = "Y"

            self._set_text_cell(row_idx, self.COL_YN, yn)

            skip = str(row_data.get("skip", "")).strip().upper()

            if skip not in ["", "+"]:
                skip = ""

            self._set_text_cell(row_idx, self.COL_SKIP, skip)

            self._set_text_cell(
                row_idx,
                self.COL_POINT,
                self._normalize_float_text(row_data.get("point", ""), "0.00000", 5)
            )

        self._lock_internal_standard_rows()
        self.table.resizeRowsToContents()

        self._updating_table = False

    def _lock_internal_standard_rows(self):
        """Manual 5.8 note 1: the internal standard is fixed (0, 0, 1, 0, I)."""
        for row_idx, internal in enumerate(self._row_internal):
            if not internal:
                continue
            for col in range(self.COL_A, self.COL_POINT + 1):
                item = self.table.item(row_idx, col)
                if item is not None:
                    item.setFlags(Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsEnabled)
                    item.setBackground(QColor(COLORS['surface_alt']))
                    item.setForeground(QColor(COLORS['muted']))

    def _set_text_cell(self, row: int, col: int, text: str, editable: bool = True):
        item = QTableWidgetItem(str(text))
        item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)

        flags = Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsEnabled

        if editable:
            flags |= Qt.ItemFlag.ItemIsEditable
        else:
            item.setBackground(QColor(COLORS['surface_alt']))
            item.setForeground(QColor(COLORS['muted']))

        item.setFlags(flags)
        self.table.setItem(row, col, item)

    # =========================================================================
    # Data Operations
    # =========================================================================

    def _load(self):
        session = get_session()

        try:
            group = session.get(AnalyticalGroup, self.group_id)

            if group and group.page_05_wc:
                data = group.page_05_wc

                if isinstance(data, dict) and isinstance(data.get("coefficients"), list):
                    saved_rows = data["coefficients"]

                    page3_rows = self._rows_from_page3()
                    merged_rows = merge_curve_rows(saved_rows, page3_rows)

                    self._populate_table(merged_rows)
                    self._load_curve_versions()
                    self._notify_resets(merged_rows)
                    return

        finally:
            session.close()

        self._populate_table(self._rows_from_page3())
        self._load_curve_versions()

    def _notify_resets(self, rows: list):
        reset = [row for row in rows if row.get("reset")]
        if not reset:
            return
        listing = ", ".join(f"AR-No. {r.get('ar_no')} ({r.get('name')})" for r in reset)
        self._show_msg(
            "Working Curve",
            "Page 3 was changed for these channels after their curves were saved, so "
            "their coefficients were reset to the neutral curve (a=0, b=0, c=1, d=0):\n"
            + listing + "\n\nEnter the coefficients again, then click OK.",
            QMessageBox.Icon.Warning,
        )

    def _load_curve_versions(self):
        session = get_session()
        try:
            curves = list_curves(session, self.group_id)
        finally:
            session.close()
        self.curve_versions.setRowCount(len(curves))
        for index, curve in enumerate(curves):
            values = [
                str(curve.id),
                curve.element_key,
                curve.curve_type,
                curve.status,
                str(curve.point_count),
                f"{curve.r2 if curve.r2 is not None else '—'} / {curve.rmse if curve.rmse is not None else '—'}",
            ]
            for col, value in enumerate(values):
                self.curve_versions.setItem(index, col, QTableWidgetItem(value))

    def _selected_curve_id(self):
        row = self.curve_versions.currentRow()
        if row < 0 or self.curve_versions.item(row, 0) is None:
            return None
        try:
            return int(self.curve_versions.item(row, 0).text())
        except ValueError:
            return None

    def _activate_selected_curve(self):
        curve_id = self._selected_curve_id()
        if curve_id is None:
            return
        session = get_session()
        try:
            curve = activate_curve(session, curve_id)
            element = str(curve.element_key or "").strip().upper()
            values = None
            if curve.coefficients:
                first = curve.coefficients[0]
                values = (first.a, first.b, first.c, first.d)
        finally:
            session.close()
        self._load_curve_versions()
        self._show_activated_curve(element, values)

    def _show_activated_curve(self, element: str, values):
        """The activated curve is the one the analysis uses, so show it in the table.

        Curves are filed by element NAME, so only a name that belongs to one
        channel can take it; the two rows of a channel skip are typed by hand.
        """
        if values is None:
            return
        rows = [
            row for row in range(self.table.rowCount())
            if self._cell_text(row, self.COL_NAME).strip().upper() == element
        ]
        if len(rows) != 1:
            if len(rows) > 1:
                self._show_msg(
                    "Working Curve",
                    f"{element} is on {len(rows)} channels (channel skip). Curve versions "
                    "are filed by element name, so enter a, b, c and d for each of its "
                    "rows here by hand.",
                    QMessageBox.Icon.Warning,
                )
            return
        row = rows[0]
        self._updating_table = True
        for col, value in zip((self.COL_A, self.COL_B, self.COL_C, self.COL_D), values):
            item = self.table.item(row, col)
            if item is not None:
                item.setText(self._normalize_float_text(value, "0.00000000", 8))
        self._updating_table = False
        self._show_msg(
            "Working Curve",
            f"Curve loaded into the table for {element}. Click OK to save it."
        )

    def _retire_selected_curve(self):
        curve_id = self._selected_curve_id()
        if curve_id is None:
            return
        session = get_session()
        try:
            retire_curve(session, curve_id)
        finally:
            session.close()
        self._load_curve_versions()

    def _collect(self) -> dict:
        coefficients = []

        for row in range(self.table.rowCount()):
            ele = self._cell_text(row, self.COL_ELE)
            name = self._cell_text(row, self.COL_NAME)

            if not ele and not name:
                continue

            element_key = name or ele

            yn = self._cell_text(row, self.COL_YN).upper()

            if yn not in ["", "I", "Y", "N"]:
                yn = "Y"

            skip = self._cell_text(row, self.COL_SKIP).upper()

            if skip not in ["", "+"]:
                skip = ""

            coefficients.append({
                "itg": self._row_itgs[row] if row < len(self._row_itgs) else "",
                "ar_no": self._row_ar[row] if row < len(self._row_ar) else str(row + 1),
                "element": element_key,
                "ele": ele,
                "name": name,
                "a": self._to_float(self._cell_text(row, self.COL_A), 0.0),
                "b": self._to_float(self._cell_text(row, self.COL_B), 0.0),
                "c": self._to_float(self._cell_text(row, self.COL_C), 1.0),
                "d": self._to_float(self._cell_text(row, self.COL_D), 0.0),

                # Manual-style Page 5 fields:
                "yn": yn,
                "norm": yn,      # compatibility with older code
                "skip": skip,    # blank or "+"
                "point": self._to_float(self._cell_text(row, self.COL_POINT), 0.0),
            })

        return {
            "coefficients": coefficients
        }

    def _save(self):
        new_data = self._collect()

        session = get_session()

        try:
            group = session.get(AnalyticalGroup, self.group_id)

            if group:
                counts = {}
                for row in new_data.get("coefficients", []):
                    key = str(row.get("name") or row.get("element") or "").strip().upper()
                    counts[key] = counts.get(key, 0) + 1
                for row in new_data.get("coefficients", []):
                    key = str(row.get("name") or row.get("element") or "").strip().upper()
                    if counts.get(key, 0) > 1:
                        # The regression store is keyed by element name, so a name
                        # shared by two channels (channel skip) cannot be synced
                        # without one overwriting the other. Page 5 keeps both.
                        continue
                    update_active_curve_coefficients(
                        session,
                        self.group_id,
                        row.get("element") or row.get("name") or row.get("ele"),
                        row,
                    )
                old_data = group.page_05_wc or {}
                old_coefficients = []

                if isinstance(old_data, dict):
                    old_coefficients = old_data.get("coefficients", [])

                    if not isinstance(old_coefficients, list):
                        old_coefficients = []

                group.page_05_wc = {
                    "coefficients": new_data.get("coefficients", []),
                    "backup_coefficients": old_coefficients,
                }

                session.commit()

        finally:
            session.close()

    # =========================================================================
    # Helpers
    # =========================================================================

    def _cell_text(self, row: int, col: int) -> str:
        item = self.table.item(row, col)

        if not item:
            return ""

        return item.text().strip()

    def _to_float(self, text, default: float = 0.0) -> float:
        try:
            value = str(text or "").strip()

            if value == "":
                return default

            return float(value)

        except (TypeError, ValueError):
            return default

    def _normalize_float_text(self, value, default: str, decimals: int) -> str:
        raw = str(value or "").strip()

        if raw == "":
            raw = default

        try:
            return f"{float(raw):.{decimals}f}"

        except (TypeError, ValueError):
            return default

    # =========================================================================
    # Buttons
    # =========================================================================

    def _on_reset(self):
        if QMessageBox.question(
            self,
            "Reset",
            "Reset all working curve coefficients to neutral default values?\n\n"
            "a = 0.00000000\n"
            "b = 0.00000000\n"
            "c = 1.00000000\n"
            "d = 0.00000000\n\n"
            "Y/N, SKIP, and POINT will also reset to default values.\n\n"
            "This only changes the table. Click OK to save.",
            QMessageBox.StandardButton.Yes |
            QMessageBox.StandardButton.No
        ) != QMessageBox.StandardButton.Yes:
            return

        page3_defaults = self._rows_from_page3()
        self._populate_table(page3_defaults)

    def _on_restore_previous(self):
        session = get_session()

        try:
            group = session.get(AnalyticalGroup, self.group_id)

            if not group or not group.page_05_wc:
                self._show_msg(
                    "No Backup",
                    "No previous working curve coefficients are available.",
                    QMessageBox.Icon.Warning
                )
                return

            data = group.page_05_wc

            if not isinstance(data, dict):
                self._show_msg(
                    "No Backup",
                    "No previous working curve coefficients are available.",
                    QMessageBox.Icon.Warning
                )
                return

            backup = data.get("backup_coefficients", [])

            if not isinstance(backup, list) or not backup:
                self._show_msg(
                    "No Backup",
                    "No previous working curve coefficients are available.",
                    QMessageBox.Icon.Warning
                )
                return

        finally:
            session.close()

        reply = QMessageBox.question(
            self,
            "Restore Previous",
            "Restore the previous working curve coefficients?\n\n"
            "The table will be restored first. Click OK to save.",
            QMessageBox.StandardButton.Yes |
            QMessageBox.StandardButton.No
        )

        if reply != QMessageBox.StandardButton.Yes:
            return

        page3_rows = self._rows_from_page3()
        merged_rows = merge_curve_rows(backup, page3_rows)
        self._populate_table(merged_rows)

        self._show_msg(
            "Restored",
            "Previous working curve coefficients restored in the table.\n\n"
            "Click OK to save them."
        )

    def _validate(self) -> bool:
        problems = []
        for row in range(self.table.rowCount()):
            ar = self._row_ar[row] if row < len(self._row_ar) else str(row + 1)
            for col, title in (
                (self.COL_A, "a"), (self.COL_B, "b"), (self.COL_C, "c"),
                (self.COL_D, "d"), (self.COL_POINT, "POINT"),
            ):
                text = self._cell_text(row, col)
                if text:
                    try:
                        float(text)
                    except ValueError:
                        problems.append(f"AR-No. {ar}: {title} must be a number.")
        rows = [
            {
                "ar_no": self._row_ar[r] if r < len(self._row_ar) else str(r + 1),
                "name": self._cell_text(r, self.COL_NAME),
                "yn": self._cell_text(r, self.COL_YN),
                "skip": self._cell_text(r, self.COL_SKIP),
                "point": self._cell_text(r, self.COL_POINT),
            }
            for r in range(self.table.rowCount())
        ]
        problems += skip_rule_problems(rows)
        if not problems:
            return True
        more = f"\n... and {len(problems) - 10} more" if len(problems) > 10 else ""
        self._show_msg(
            "Working Curve",
            "Please correct these before saving:\n" + "\n".join(problems[:10]) + more,
            QMessageBox.Icon.Warning,
        )
        return False

    def _on_ok(self):
        if not self._validate():
            return
        self._save()
        self._show_msg("Saved", "Working curve data saved successfully.")

    def _on_next(self):
        if not self._validate():
            return
        self._save()

        try:
            from ui.anainf.page_06_matrix import CorrectionPage

            self.main_window.set_right_widget(
                CorrectionPage(
                    self.main_window,
                    self.group_id,
                    self.group_name
                )
            )

        except ImportError:
            self._show_msg("Next Page", "Page 6 is not built yet.")

    def _on_pre(self):
        if not self._validate():
            return
        self._save()

        try:
            from ui.anainf.page_04_drift import DriftCorrectionPage

            self.main_window.set_right_widget(
                DriftCorrectionPage(
                    self.main_window,
                    self.group_id,
                    self.group_name
                )
            )

        except ImportError:
            pass

    def _on_print(self):
        self._show_msg("Print", "Print coming soon.")

    def _on_cancel(self):
        if self._show_question("Cancel", "Discard changes?"):
            self._load()
            self.main_window._show_home_content()

    # =========================================================================
    # Message Box Helpers
    # =========================================================================

    def _show_msg(self, title, text, icon=QMessageBox.Icon.Information):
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
        msg = QMessageBox(self)
        msg.setIcon(QMessageBox.Icon.Question)
        msg.setWindowTitle(title)
        msg.setText(text)
        msg.setStandardButtons(
            QMessageBox.StandardButton.Yes |
            QMessageBox.StandardButton.No
        )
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
        return msg.exec() == QMessageBox.StandardButton.Yes
