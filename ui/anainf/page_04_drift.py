"""
SpectraSoft — Page 4: Drift Correction Target Values

Manual-style Page 4 table:

AR-No. | NAME | H | L | K | H Target | L Target | K Target | α | β | k

Rows are generated from Page 3 channel information.

Important:
- No PDF/example target values are inserted automatically.
- H, L, and K sample names are optional.
- H, L, and K sample names are always stored in uppercase when entered.
- Internal Standard anchor rows default to H=L=K="*" and neutral drift values.
- Rows marked with "*" are skipped by Job 8 target filing.
- H Target, L Target, and K Target default to 0.00000.
- α defaults to 1.0000.
- β defaults to 0.00000.
- k defaults to 1.0000.
- All cells are editable for now.
- Later, Job 8 / recalibration jobs may auto-file values here.
"""

from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel,
    QPushButton, QFrame, QMessageBox,
    QTableWidget, QTableWidgetItem, QAbstractItemView,
    QHeaderView, QSizePolicy
)
from PyQt6.QtCore import Qt

from core.analysis.channel_identity import analytical_row_number
from core.persistence.database import get_session
from core.persistence.models import AnalyticalGroup
from ui.theme import primary_button_style


USER_ROW_KEYS = (
    "h_sample", "l_sample", "k_sample",
    "h_target", "l_target", "k_target",
    "alpha", "beta", "k_coeff",
)


def number_is_valid(text) -> bool:
    """True for an empty cell (the default is used) or a finite number."""
    raw = str(text or "").strip()
    if raw == "":
        return True
    try:
        value = float(raw)
    except ValueError:
        return False
    return value == value and value not in (float("inf"), float("-inf"))


def merge_drift_rows(saved_rows: list, fresh_rows: list) -> list:
    """Page 4 rows for the channels Page 3 lists now, keeping what was entered.

    fresh_rows come from Page 3 (AR-No., NAME and neutral defaults). The AR
    number identifies a row (manual 5.5, notes 1 and 2: even a repeated ITG is
    told apart by its AR number), so channels that share a NAME or an ITG
    (channel skip) keep their own drift values. The ITG saved with a row is a
    safety check: if AR n now holds a different channel than when it was saved
    (Page 3 was edited), the old values do not fit it, so the row returns to its
    defaults and is marked ``reset``. Rows saved before AR numbers were stored
    are matched by NAME, in order.
    """
    if not fresh_rows:
        return [dict(row) for row in saved_rows or []]

    by_ar: dict[str, dict] = {}
    by_name: dict[str, list] = {}
    for row in saved_rows or []:
        ar = str(row.get("ar_no", "")).strip()
        if ar:
            by_ar[ar] = row
        else:
            by_name.setdefault(str(row.get("name", "")).strip().upper(), []).append(row)

    merged = []
    for fresh in fresh_rows:
        if fresh.get("h_sample") == "*":
            # Internal standard: the manual fixes these values (5.7 note).
            merged.append(dict(fresh))
            continue

        row = dict(fresh)
        saved = by_ar.get(str(fresh.get("ar_no", "")).strip())
        if saved is None:
            candidates = by_name.get(str(fresh.get("name", "")).strip().upper()) or []
            saved = candidates.pop(0) if candidates else None

        if saved is not None:
            saved_itg = str(saved.get("itg", "")).strip()
            fresh_itg = str(fresh.get("itg", "")).strip()
            if saved_itg and fresh_itg and saved_itg != fresh_itg:
                row["reset"] = True
                merged.append(row)
                continue
            for key in USER_ROW_KEYS:
                row[key] = saved.get(key, fresh[key])
        for key in ("h_sample", "l_sample", "k_sample"):
            if str(row[key]).strip() == "*":
                row[key] = ""  # no longer an internal standard
        merged.append(row)
    return merged


class DriftCorrectionPage(QWidget):

    COL_AR = 0
    COL_NAME = 1
    COL_H = 2
    COL_L = 3
    COL_K = 4
    COL_H_TARGET = 5
    COL_L_TARGET = 6
    COL_K_TARGET = 7
    COL_ALPHA = 8
    COL_BETA = 9
    COL_K_COEFF = 10

    HEADERS = [
        "AR-No.",
        "NAME",
        "H",
        "L",
        "K",
        "H Target",
        "L Target",
        "K Target",
        "α",
        "β",
        "k",
    ]

    SAMPLE_COLUMNS = {COL_H, COL_L, COL_K}

    def __init__(self, main_window, group_id: int, group_name: str):
        super().__init__()

        self.main_window = main_window
        self.group_id = group_id
        self.group_name = group_name
        self._updating_table = False
        self._row_itgs: list[str] = []

        self.setAutoFillBackground(True)
        p = self.palette()
        p.setColor(self.backgroundRole(), Qt.GlobalColor.lightGray)
        self.setPalette(p)

        self._build_ui()
        self._load()

    # =========================================================================
    # UI
    # =========================================================================

    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # ── Title Bar ──────────────────────────────────────────────────────
        bar = QLabel(f"Drift Correction Target Values - {self.group_name}")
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
        outer.setStyleSheet("background:#d4d0c8;")
        root.addWidget(outer, stretch=1)

        outer_layout = QVBoxLayout(outer)
        outer_layout.setContentsMargins(14, 14, 14, 10)
        outer_layout.setSpacing(8)

        # ── Table Title ──────────────────────────────────────────────────
        title = QLabel("DRIFT CORRECTION TARGET VALUES")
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

        # ── Table ────────────────────────────────────────────────────────
        self.table = QTableWidget()
        self.table.setColumnCount(len(self.HEADERS))
        self.table.setHorizontalHeaderLabels(self.HEADERS)

        self.table.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Expanding
        )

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
        header.setStretchLastSection(True)
        header.setSectionsClickable(False)
        header.setHighlightSections(False)

        self.table.setColumnWidth(self.COL_AR, 60)
        self.table.setColumnWidth(self.COL_NAME, 80)
        self.table.setColumnWidth(self.COL_H, 90)
        self.table.setColumnWidth(self.COL_L, 90)
        self.table.setColumnWidth(self.COL_K, 90)
        self.table.setColumnWidth(self.COL_H_TARGET, 95)
        self.table.setColumnWidth(self.COL_L_TARGET, 95)
        self.table.setColumnWidth(self.COL_K_TARGET, 95)
        self.table.setColumnWidth(self.COL_ALPHA, 85)
        self.table.setColumnWidth(self.COL_BETA, 85)
        self.table.setColumnWidth(self.COL_K_COEFF, 85)

        for col in range(len(self.HEADERS)):
            header.setSectionResizeMode(col, QHeaderView.ResizeMode.Interactive)

        self.table.itemChanged.connect(self._on_item_changed)

        outer_layout.addWidget(self.table, stretch=1)

        # ── Drift operation actions ──────────────────────────────────────
        operation_bar = QHBoxLayout()
        operation_bar.setSpacing(6)

        operation_label = QLabel("Drift calculations:")
        operation_label.setStyleSheet("color:black;font:bold 9pt Arial;")
        operation_bar.addWidget(operation_label)

        for text, slot in [
            ("Job 8: Create Targets", self._open_job8),
            ("Job 3: Calculate α/β", self._open_job3),
            ("Job 2: Calculate k", self._open_job2),
        ]:
            button = QPushButton(text)
            # All three drift jobs share the same green; the theme would
            # otherwise colour them by the words in their labels.
            button.setStyleSheet(primary_button_style())
            button.setProperty("keepStyle", True)
            button.clicked.connect(slot)
            operation_bar.addWidget(button)

        operation_bar.addStretch()
        outer_layout.addLayout(operation_bar)

        # ── Help Note ─────────────────────────────────────────────────────
        note = QLabel(self.drift_help_text())
        note.setMinimumHeight(58)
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

        # ── Bottom Navigation ─────────────────────────────────────────────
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

    @staticmethod
    def drift_help_text() -> str:
        """Explain storage defaults, drift jobs, and physical sample roles."""
        return (
            "Storage: H/L/K sample names are optional and uppercase; targets default "
            "to 0.00000, α=1.0000, β=0.00000, k=1.0000. '*' marks internal-standard "
            "rows that are skipped. Job 8 measures the configured physical H/L/K drift "
            "samples and creates targets. Job 3 measures H and L and calculates α/β. "
            "Job 2 measures K and calculates k. Drift samples are repeatable reference "
            "samples, not certified working-curve standards."
        )

    # =========================================================================
    # Uppercase Handling
    # =========================================================================

    def _on_item_changed(self, item: QTableWidgetItem):
        """
        Force H, L, and K sample names to uppercase when entered.
        Empty values are allowed.
        """
        if self._updating_table:
            return

        if item.column() not in self.SAMPLE_COLUMNS:
            return

        current = item.text()
        upper = current.upper()

        if current != upper:
            self._updating_table = True
            item.setText(upper)
            self._updating_table = False

    # =========================================================================
    # Page 3 Source Rows
    # =========================================================================

    def _rows_from_page3(self) -> list:
        """
        Build Page 4 rows from Page 3 active analytical rows.

        AR-No. and NAME are filled from Page 3.
        H/L/K are optional and start blank for normal rows.

        Internal Standard anchor rows:
        - Identified when this row's ITG is referenced by another row's ise_ref.
        - Its own ise_ref is 0.
        - Defaults to H=L=K="*".
        - Targets stay 0.00000.
        - Coefficients stay neutral.
        """
        session = get_session()

        try:
            g = session.get(AnalyticalGroup, self.group_id)

            if not g or not g.page_03_channel:
                return []

            page3_rows = g.page_03_channel

            # ITGs referenced as internal standard by other elements.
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
                name = str(entry.get("name", "")).strip()
                ele = str(entry.get("ele", "")).strip()
                itg = str(entry.get("itg", "")).strip()

                display_name = name or ele or (f"ITG{itg}" if itg else "")

                if not display_name:
                    continue

                try:
                    own_ise_ref = int(entry.get("ise_ref", 0))
                except (TypeError, ValueError):
                    own_ise_ref = 0

                is_internal_standard_anchor = (
                    itg in referenced_itgs and own_ise_ref == 0
                )

                if is_internal_standard_anchor:
                    h_sample = "*"
                    l_sample = "*"
                    k_sample = "*"
                else:
                    h_sample = ""
                    l_sample = ""
                    k_sample = ""

                rows.append({
                    "ar_no": str(analytical_row_number(entry, idx)),
                    "itg": itg,
                    "name": display_name,

                    # Optional sample names.
                    # Internal standard anchor rows use "*" as skip marker.
                    "h_sample": h_sample,
                    "l_sample": l_sample,
                    "k_sample": k_sample,

                    # Day-1 target values unknown until Job 8/manual entry.
                    "h_target": "0.00000",
                    "l_target": "0.00000",
                    "k_target": "0.00000",

                    # Neutral drift correction state.
                    "alpha": "1.0000",
                    "beta": "0.00000",
                    "k_coeff": "1.0000",
                })

            return rows

        finally:
            session.close()

    # =========================================================================
    # Data Operations
    # =========================================================================

    def _populate_table(self, rows: list):
        self._updating_table = True

        self.table.setRowCount(len(rows))
        self._row_itgs = [str(row.get("itg", "")) for row in rows]

        for row_idx, row_data in enumerate(rows):
            self._set_cell(row_idx, self.COL_AR, str(row_data.get("ar_no", row_idx + 1)))
            self._set_cell(row_idx, self.COL_NAME, str(row_data.get("name", "")))

            self._set_cell(row_idx, self.COL_H, self._upper_text(row_data.get("h_sample", "")))
            self._set_cell(row_idx, self.COL_L, self._upper_text(row_data.get("l_sample", "")))
            self._set_cell(row_idx, self.COL_K, self._upper_text(row_data.get("k_sample", "")))

            # Show default target values even when saved value is blank.
            self._set_cell(
                row_idx,
                self.COL_H_TARGET,
                self._normalize_float_text(row_data.get("h_target", ""), "0.00000", 5)
            )
            self._set_cell(
                row_idx,
                self.COL_L_TARGET,
                self._normalize_float_text(row_data.get("l_target", ""), "0.00000", 5)
            )
            self._set_cell(
                row_idx,
                self.COL_K_TARGET,
                self._normalize_float_text(row_data.get("k_target", ""), "0.00000", 5)
            )

            # Show neutral drift correction defaults even when saved value is blank.
            self._set_cell(
                row_idx,
                self.COL_ALPHA,
                self._normalize_float_text(row_data.get("alpha", ""), "1.0000", 4)
            )
            self._set_cell(
                row_idx,
                self.COL_BETA,
                self._normalize_float_text(row_data.get("beta", ""), "0.00000", 5)
            )
            self._set_cell(
                row_idx,
                self.COL_K_COEFF,
                self._normalize_float_text(row_data.get("k_coeff", ""), "1.0000", 4)
            )

        self._lock_internal_standard_rows(rows)
        self.table.resizeRowsToContents()

        self._updating_table = False

    def _lock_internal_standard_rows(self, rows: list):
        """Manual 5.7 note: an internal-standard row is fixed (*, 0, 1, 0, 1).

        Its sample names, targets and coefficients cannot be edited.
        """
        from PyQt6.QtGui import QColor

        for row_idx, row_data in enumerate(rows):
            if str(row_data.get("h_sample", "")).strip() != "*":
                continue
            for col in range(self.COL_H, self.table.columnCount()):
                item = self.table.item(row_idx, col)
                if item is not None:
                    item.setFlags(Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsEnabled)
                    item.setBackground(QColor("#eef3f8"))
                    item.setForeground(QColor("#64748b"))

    def _set_cell(self, row: int, col: int, text: str):
        item = QTableWidgetItem(text)
        item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)

        item.setFlags(
            Qt.ItemFlag.ItemIsSelectable |
            Qt.ItemFlag.ItemIsEnabled |
            Qt.ItemFlag.ItemIsEditable
        )

        self.table.setItem(row, col, item)

    def _collect(self) -> dict:
        rows = []

        for row in range(self.table.rowCount()):
            row_data = {
                "itg": self._row_itgs[row] if row < len(self._row_itgs) else "",
                "ar_no": self._cell_text(row, self.COL_AR),
                "name": self._cell_text(row, self.COL_NAME),
                "h_sample": self._upper_text(self._cell_text(row, self.COL_H)),
                "l_sample": self._upper_text(self._cell_text(row, self.COL_L)),
                "k_sample": self._upper_text(self._cell_text(row, self.COL_K)),
                "h_target": self._normalize_float_text(
                    self._cell_text(row, self.COL_H_TARGET),
                    "0.00000",
                    5
                ),
                "l_target": self._normalize_float_text(
                    self._cell_text(row, self.COL_L_TARGET),
                    "0.00000",
                    5
                ),
                "k_target": self._normalize_float_text(
                    self._cell_text(row, self.COL_K_TARGET),
                    "0.00000",
                    5
                ),
                "alpha": self._normalize_float_text(
                    self._cell_text(row, self.COL_ALPHA),
                    "1.0000",
                    4
                ),
                "beta": self._normalize_float_text(
                    self._cell_text(row, self.COL_BETA),
                    "0.00000",
                    5
                ),
                "k_coeff": self._normalize_float_text(
                    self._cell_text(row, self.COL_K_COEFF),
                    "1.0000",
                    4
                ),
            }

            rows.append(row_data)

        return {
            "rows": rows
        }

    def _cell_text(self, row: int, col: int) -> str:
        item = self.table.item(row, col)
        return item.text().strip() if item else ""

    def _upper_text(self, value) -> str:
        return str(value or "").strip().upper()

    def _normalize_float_text(self, text: str, default: str, decimals: int) -> str:
        raw = str(text or "").strip()

        if raw == "":
            raw = default

        try:
            value = float(raw)
            return f"{value:.{decimals}f}"
        except ValueError:
            return default

    NUMBER_COLUMNS = (
        COL_H_TARGET, COL_L_TARGET, COL_K_TARGET,
        COL_ALPHA, COL_BETA, COL_K_COEFF,
    )

    def _invalid_number_cells(self) -> list:
        """(AR-No., column title) for every target/coefficient that is not a number."""
        bad = []
        for row in range(self.table.rowCount()):
            for col in self.NUMBER_COLUMNS:
                if not number_is_valid(self._cell_text(row, col)):
                    bad.append((self._cell_text(row, self.COL_AR), self.HEADERS[col]))
        return bad

    def _validate(self) -> bool:
        bad = self._invalid_number_cells()
        if not bad:
            return True
        listing = "\n".join(f"AR-No. {ar}: {title}" for ar, title in bad[:10])
        more = f"\n... and {len(bad) - 10} more" if len(bad) > 10 else ""
        self._show_msg(
            "Drift Correction",
            "These cells must be numbers (or left empty):\n" + listing + more,
            QMessageBox.Icon.Warning,
        )
        return False

    def _save(self):
        data = self._collect()

        session = get_session()

        try:
            g = session.get(AnalyticalGroup, self.group_id)

            if g:
                g.page_04_drift = data
                session.commit()

        finally:
            session.close()

    def _load(self):
        session = get_session()

        try:
            g = session.get(AnalyticalGroup, self.group_id)

            if g and g.page_04_drift:
                data = g.page_04_drift

                if isinstance(data, dict) and isinstance(data.get("rows"), list):
                    merged = merge_drift_rows(data["rows"], self._rows_from_page3())
                    self._populate_table(merged)
                    self._notify_resets(merged)
                    return

        finally:
            session.close()

        self._populate_table(self._rows_from_page3())

    # =========================================================================
    # Message Helpers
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
        return msg.exec()

    # =========================================================================
    # Buttons
    # =========================================================================

    def _on_ok(self):
        if not self._validate():
            return
        self._save()
        self._load()
        self._show_msg("Saved", "Drift correction data saved successfully.")

    def _on_next(self):
        if not self._validate():
            return
        self._save()

        try:
            from ui.anainf.page_05_working_curve import WorkingCurvePage
            self.main_window.set_right_widget(
                WorkingCurvePage(self.main_window, self.group_id, self.group_name)
            )
        except ImportError:
            self._show_msg("Next Page", "Page 5 is not built yet.")

    def _on_pre(self):
        if not self._validate():
            return
        self._save()

        from ui.anainf.page_02_attenuator import AttenuatorPage
        self.main_window.set_right_widget(
            AttenuatorPage(self.main_window, self.group_id, self.group_name)
        )

    def _on_print(self):
        self._show_msg("Print", "Print coming soon.")

    def _notify_resets(self, rows: list):
        reset = [row for row in rows if row.get("reset")]
        if not reset:
            return
        listing = ", ".join(f"AR-No. {r.get('ar_no')} ({r.get('name')})" for r in reset)
        self._show_msg(
            "Drift Correction",
            "Page 3 was changed for these channels after their drift values were saved, "
            "so they were reset to the defaults:"
            + chr(10) + listing + chr(10) + chr(10)
            + "Enter the sample names and targets again, then click OK.",
            QMessageBox.Icon.Warning,
        )

    def _save_before_job(self) -> bool:
        """The jobs read the saved page, so save what is typed before opening one."""
        if not self._validate():
            return False
        self._save()
        return True

    def _open_job8(self):
        if not self._save_before_job():
            return
        from ui.analysis.analysis_run_job8 import Job8RunPage
        self.main_window.set_right_widget(
            Job8RunPage(self.main_window, self.group_id, self.group_name, "8")
        )

    def _open_job3(self):
        if not self._save_before_job():
            return
        from ui.analysis.analysis_run_job3 import Job3RecalPage
        self.main_window.set_right_widget(
            Job3RecalPage(self.main_window, self.group_id, self.group_name, "3")
        )

    def _open_job2(self):
        if not self._save_before_job():
            return
        from ui.analysis.analysis_run_job2 import Job2RecalPage
        self.main_window.set_right_widget(
            Job2RecalPage(self.main_window, self.group_id, self.group_name, "2")
        )

    def _on_cancel(self):
        if self._show_question(
            "Cancel",
            "Discard changes?"
        ) == QMessageBox.StandardButton.Yes:
            self._load()
            self.main_window._show_home_content()
