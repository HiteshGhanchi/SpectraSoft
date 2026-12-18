"""
SpectraSoft — Matrix Coefficient Calculation Page

This page calculates the Page 6 matrix correction coefficients (manual 7.4-7.5).

For one element to be corrected (the target) it fits every chosen matrix element
together, by multiple regression:

    C = C0 (1 + sum dj Cj) + sum lj Cj

    L element:  true - C0 gets  l * Cj        (overlapping effect)
    D element:  true - C0 gets  d * C0 * Cj   (absorption / excitation effect)

    C0 = content from the target's working curve before matrix correction
    Cj = certified content of matrix element j

Fitting the elements one by one would give wrong coefficients, because analysis
applies all of a target's rows together. Standards whose FLAG mark (set on the
Regression Calculation page) is "*" or "/" are left out. The page shows the
corrected content (CAL. CONT.), R. VALUE and S.D. = sqrt(sum R^2 / (n - 1)).

Filing creates one inactive Page 6 candidate per matrix element; Page 6 activates.
"""

from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel,
    QPushButton, QFrame, QMessageBox, QComboBox,
    QTableWidget, QTableWidgetItem, QAbstractItemView,
    QHeaderView, QFileDialog
)
from PyQt6.QtCore import Qt

from core.analysis.channel_identity import channel_keys
from core.analysis.job_channels import job_channel_rows, load_master_names
from core.persistence.database import get_session
from core.persistence.models import AnalyticalGroup
from core.analysis.matrix_correction_service import (
    build_matrix_samples,
    calculate_matrix_fit,
)
from core.persistence.matrix_correction_repository import (
    create_matrix_candidate,
    get_active_matrix_corrections,
)

import csv


class MatrixCalculationPage(QWidget):
    """
    Regression-side Matrix Coefficient Calculator.

    This page does not run hardware.
    It calculates D/L coefficients and files them into Page 6.
    """

    COL_USE = 0
    COL_AR = 1
    COL_ITG = 2
    COL_ELE = 3
    COL_NAME = 4
    COL_TYPE = 5

    def __init__(self, main_window, group_id: int, group_name: str):
        super().__init__()

        self.main_window = main_window
        self.group_id = group_id
        self.group_name = group_name

        self.channels = []        # [{"key","ar_no","itg","ele","name","text"}]
        self.current_result = None
        self.current_samples = []
        self._loading = False

        self.setAutoFillBackground(True)
        p = self.palette()
        p.setColor(self.backgroundRole(), Qt.GlobalColor.lightGray)
        self.setPalette(p)

        self._load_elements()
        self._build_ui()
        self._populate_target_combo()
        self._on_target_changed()

    # =========================================================================
    # UI
    # =========================================================================

    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # ── Title Bar ──────────────────────────────────────────────────────
        bar = QLabel(f"Matrix Coefficient Calculation - {self.group_name}")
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

        # ── Page Title ───────────────────────────────────────────────────
        title = QLabel("MATRIX COEFFICIENT CALCULATION")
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

        # ── Info ─────────────────────────────────────────────────────────
        info = QLabel(
            "Choose the element to be corrected, tick every matrix element that "
            "affects it and mark each L (overlapping) or D (absorption). All are "
            "fitted together: C = C0 (1 + sum dj Cj) + sum lj Cj. Standards flagged "
            "* or / on the Regression page are left out."
        )
        info.setWordWrap(True)
        info.setFixedHeight(52)
        info.setStyleSheet(
            "QLabel{"
            "background:#f0ece4;"
            "color:#555555;"
            "font:9pt Arial;"
            "border:1px solid #888888;"
            "padding:4px 6px;"
            "}"
        )
        outer_layout.addWidget(info)

        # ── Target ───────────────────────────────────────────────────────
        controls = QHBoxLayout()
        controls.setSpacing(8)

        lbl_target = QLabel("Element to be corrected:")
        lbl_target.setStyleSheet("font:9pt Arial;color:black;")
        controls.addWidget(lbl_target)

        self.target_combo = QComboBox()
        self.target_combo.setMinimumWidth(380)
        self.target_combo.setStyleSheet(self._combo_style())
        self.target_combo.currentIndexChanged.connect(self._on_target_changed)
        controls.addWidget(self.target_combo)

        controls.addStretch()

        self.points_label = QLabel("Points: 0")
        self.points_label.setStyleSheet("font:9pt Arial;color:#333333;")
        controls.addWidget(self.points_label)

        outer_layout.addLayout(controls)

        # ── Matrix elements: tick the ones that correct this target ───────
        self.elem_table = QTableWidget()
        self.elem_table.setColumnCount(6)
        self.elem_table.setHorizontalHeaderLabels(
            ["Use", "AR-No.", "ITG", "ELE", "NAME", "D/L"]
        )
        self.elem_table.verticalHeader().setVisible(False)
        self.elem_table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.elem_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.elem_table.horizontalHeader().setSectionsClickable(False)
        self.elem_table.horizontalHeader().setStretchLastSection(False)
        for col, width in enumerate((60, 90, 90, 140, 140, 100)):
            self.elem_table.setColumnWidth(col, width)
        self.elem_table.setFixedHeight(150)
        self.elem_table.itemChanged.connect(self._on_matrix_selection_changed)
        outer_layout.addWidget(self.elem_table)

        # ── Table ────────────────────────────────────────────────────────
        self.table = QTableWidget()
        self.table.setColumnCount(6)
        self.table.setHorizontalHeaderLabels([])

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
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)

        header = self.table.horizontalHeader()
        header.setSectionsClickable(False)
        header.setHighlightSections(False)
        header.setStretchLastSection(False)


        outer_layout.addWidget(self.table, stretch=1)

        self.table.setMinimumHeight(120)
        self.elem_table.setStyleSheet(self.table.styleSheet())

        # ── Coefficients (manual Disp. 5) ────────────────────────────────
        self.coeff_table = QTableWidget()
        self.coeff_table.setColumnCount(7)
        self.coeff_table.setHorizontalHeaderLabels(
            ["AR-No.", "ITG", "ELE", "NAME", "D/L", "Coefficient", "Applied as"]
        )
        self.coeff_table.verticalHeader().setVisible(False)
        self.coeff_table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.coeff_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.coeff_table.horizontalHeader().setSectionsClickable(False)
        self.coeff_table.horizontalHeader().setStretchLastSection(True)
        for col, width in enumerate((80, 80, 120, 120, 60, 160)):
            self.coeff_table.setColumnWidth(col, width)
        self.coeff_table.setFixedHeight(130)
        self.coeff_table.setStyleSheet(self.table.styleSheet())
        outer_layout.addWidget(self.coeff_table)

        # ── Result Label ─────────────────────────────────────────────────
        self.result_label = QLabel("COEFF. = —")
        self.result_label.setFixedHeight(34)
        self.result_label.setStyleSheet(
            "QLabel{"
            "background:#f0ece4;"
            "color:#333333;"
            "font:bold 9pt Arial;"
            "border:1px solid #888888;"
            "padding:4px 6px;"
            "}"
        )
        outer_layout.addWidget(self.result_label)

        # ── Action Buttons ───────────────────────────────────────────────
        action_row = QHBoxLayout()
        action_row.setSpacing(6)

        btn_calc = QPushButton("Calculate")
        btn_calc.setStyleSheet(self._button_style())
        btn_calc.clicked.connect(self._on_calculate)
        action_row.addWidget(btn_calc)

        btn_file = QPushButton("File to Page 6")
        btn_file.setStyleSheet(self._button_style())
        btn_file.clicked.connect(self._on_file_to_page6)
        action_row.addWidget(btn_file)

        btn_export = QPushButton("Export CSV")
        btn_export.setStyleSheet(self._button_style())
        btn_export.clicked.connect(self._on_export_csv)
        action_row.addWidget(btn_export)

        action_row.addStretch()
        outer_layout.addLayout(action_row)

        # ── Bottom Navigation ────────────────────────────────────────────
        btn_bar = QWidget()
        btn_bar.setAutoFillBackground(True)
        btn_bar.setStyleSheet("background:#d4d0c8;")

        nav = QHBoxLayout(btn_bar)
        nav.setContentsMargins(12, 4, 12, 8)
        nav.setSpacing(4)

        for text, slot in [
            ("Page 6", self._on_page6),
            ("Working Curve Regression", self._on_working_curve_regression),
            ("Chemical Standards", self._on_chemical_standards),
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
            "min-width:70px;"
            "}"
            "QPushButton:pressed{"
            "border:2px inset #888888;"
            "}"
        )

    def _combo_style(self) -> str:
        return (
            "QComboBox{"
            "background:white;"
            "color:black;"
            "border:1px solid #888888;"
            "font:9pt Arial;"
            "padding:2px 4px;"
            "}"
            "QComboBox QAbstractItemView{"
            "background:white;"
            "color:black;"
            "selection-background-color:#0078d7;"
            "selection-color:white;"
            "}"
        )

    # =========================================================================
    # Load Element / Data
    # =========================================================================

    def _load_elements(self):
        self.channels = []

        session = get_session()

        try:
            group = session.get(AnalyticalGroup, self.group_id)

            if group and isinstance(group.page_03_channel, list):
                keys = {
                    int(c["ar_no"]): c["key"]
                    for c in channel_keys(group.page_03_channel)
                }
                rows = job_channel_rows(
                    group.page_03_channel, load_master_names(session)
                )
                for row in rows:
                    key = keys.get(row["ar_no"])
                    if key is None or not str(row["label"]).strip():
                        continue
                    self.channels.append({
                        "key": key,
                        "ar_no": row["ar_no"],
                        "itg": row["itg"],
                        "ele": row["ele"],
                        "name": row["name"],
                        "text": (
                            f"AR-No. {row['ar_no']}  |  ITG {row['itg']}  |  "
                            f"ELE {row['ele']}  |  NAME {row['name']}"
                        ),
                    })

        finally:
            session.close()

    def _channel(self, key: str) -> dict:
        wanted = str(key).strip().upper()
        for channel in self.channels:
            if channel["key"].upper() == wanted:
                return channel
        return {"key": key, "ar_no": "", "itg": "", "ele": key, "name": "", "text": key}

    def _populate_target_combo(self):
        self.target_combo.blockSignals(True)
        self.target_combo.clear()
        for channel in self.channels:
            self.target_combo.addItem(channel["text"], channel["key"])
        self.target_combo.blockSignals(False)

    def _registered_terms(self, target: str) -> dict:
        """{matrix element key: type} already filed for this target (manual 7.5)."""
        session = get_session()
        try:
            rows = get_active_matrix_corrections(session, self.group_id)
            return {
                str(row.interfering_element_key).upper(): str(row.correction_type).upper()
                for row in rows
                if str(row.target_element_key).upper() == str(target).upper()
            }
        finally:
            session.close()

    def _on_target_changed(self, _index=None):
        """A new element to be corrected: list the other elements as candidates."""
        target = self._target_element()
        registered = self._registered_terms(target) if target else {}

        self._loading = True
        try:
            self.elem_table.setRowCount(0)
            others = [c for c in self.channels if c["key"].upper() != target.upper()]
            self.elem_table.setRowCount(len(others))
            for row, channel in enumerate(others):
                use = QTableWidgetItem()
                use.setFlags(
                    Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEnabled
                )
                use.setCheckState(
                    Qt.CheckState.Checked if channel["key"].upper() in registered
                    else Qt.CheckState.Unchecked
                )
                use.setData(Qt.ItemDataRole.UserRole, channel["key"])
                self.elem_table.setItem(row, self.COL_USE, use)
                for col, value in (
                    (self.COL_AR, channel["ar_no"]), (self.COL_ITG, channel["itg"]),
                    (self.COL_ELE, channel["ele"]), (self.COL_NAME, channel["name"]),
                ):
                    item = QTableWidgetItem(str(value))
                    item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                    self.elem_table.setItem(row, col, item)

                combo = QComboBox()
                combo.addItems(["L", "D"])
                combo.setCurrentText(registered.get(channel["key"].upper(), "L"))
                combo.setStyleSheet(self._combo_style())
                combo.currentIndexChanged.connect(self._refresh_table)
                self.elem_table.setCellWidget(row, self.COL_TYPE, combo)
        finally:
            self._loading = False

        self._refresh_table()

    def _on_matrix_selection_changed(self, _item=None):
        if not self._loading:
            self._refresh_table()

    # =========================================================================
    # Current Selections
    # =========================================================================

    def _target_element(self) -> str:
        return str(self.target_combo.currentData() or "").strip()

    def _selected_terms(self) -> list:
        """[{"element": key, "type": "L"/"D"}] for the ticked matrix elements."""
        terms = []
        for row in range(self.elem_table.rowCount()):
            use = self.elem_table.item(row, self.COL_USE)
            if use is None or use.checkState() != Qt.CheckState.Checked:
                continue
            combo = self.elem_table.cellWidget(row, self.COL_TYPE)
            terms.append({
                "element": str(use.data(Qt.ItemDataRole.UserRole)),
                "type": combo.currentText() if combo else "L",
            })
        return terms

    # =========================================================================
    # Data Pairing
    # =========================================================================

    def _build_samples(self, target: str, terms: list) -> dict:
        session = get_session()
        try:
            return build_matrix_samples(
                session,
                self.group_id,
                target,
                [term["element"] for term in terms],
            )
        finally:
            session.close()

    def _refresh_table(self, *_args):
        """Show the standards the fit would use for the selection (no result yet)."""
        if self._loading:
            return

        self.current_result = None
        self.result_label.setText("COEFF. = —")
        self.coeff_table.setRowCount(0)

        target = self._target_element()
        terms = self._selected_terms()
        self.current_samples = []
        skipped = []

        if target and terms:
            try:
                built = self._build_samples(target, terms)
            except ValueError as error:
                self._show_msg("Calculation Failed", str(error), QMessageBox.Icon.Warning)
                built = {"samples": [], "skipped": []}
            self.current_samples = built["samples"]
            skipped = built["skipped"]

        self._fill_sample_table(terms)

        text = f"Points: {len(self.current_samples)}"
        if skipped:
            text += "   left out: " + ", ".join(
                f"{entry['sample']} ({entry['reason']}"
                + (f" {entry['flag']}" if entry.get("flag") else "") + ")"
                for entry in skipped
            )
        self.points_label.setText(text)

    @staticmethod
    def _number(value: float, decimals: int = 6) -> str:
        """Fixed decimals; a value that rounds to zero never shows as -0.000000."""
        text = f"{float(value):.{decimals}f}"
        return text[1:] if text.startswith("-") and float(text) == 0.0 else text

    def _fill_sample_table(self, terms: list, points: list | None = None):
        """Sample | FLAG | C0 | CONT. | one Cj per matrix element | CAL. CONT. | R. VALUE."""
        by_sample = {point["sample"]: point for point in points or []}
        headers = ["Sample", "FLAG", "C0", "CONT."]
        headers += [self._channel(term["element"])["ele"] for term in terms]
        headers += ["CAL. CONT.", "R. VALUE"]

        self.table.clearContents()
        self.table.setColumnCount(len(headers))
        self.table.setHorizontalHeaderLabels(headers)
        self.table.setRowCount(len(self.current_samples))
        for col in range(len(headers)):
            self.table.setColumnWidth(col, 120)

        right = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        for row, sample in enumerate(self.current_samples):
            cells = [sample["sample"], sample.get("flag") or "",
                     f"{sample['c0']:.6f}", f"{sample['true']:.6f}"]
            cells += [f"{sample['contents'][term['element'].upper()]:.6f}" for term in terms]
            point = by_sample.get(sample["sample"])
            cells += [self._number(point["predicted"]) if point else "",
                      self._number(point["residual"]) if point else ""]
            for col, text in enumerate(cells):
                item = QTableWidgetItem(text)
                item.setTextAlignment(
                    Qt.AlignmentFlag.AlignCenter if col < 2 else right
                )
                self.table.setItem(row, col, item)
        self.table.resizeRowsToContents()

    # =========================================================================
    # Calculation
    # =========================================================================

    def _on_calculate(self):
        target = self._target_element()
        terms = self._selected_terms()

        if not target:
            self._show_msg(
                "Missing Selection",
                "Please select the element to be corrected.",
                QMessageBox.Icon.Warning
            )
            return

        if not terms:
            self._show_msg(
                "Missing Selection",
                "Tick at least one matrix element.",
                QMessageBox.Icon.Warning
            )
            return

        try:
            built = self._build_samples(target, terms)
        except ValueError as error:
            self.table.setRowCount(0)
            self.points_label.setText("Points: 0")
            self.result_label.setText(str(error))
            return

        samples = built["samples"]
        self.current_samples = samples

        if not samples:
            self._show_msg(
                "No Valid Data",
                "No valid data found for these elements.\n\n"
                "Check Job 7 measurements, Chemical Standards, the active working "
                "curve of the target, and the FLAG marks on the Regression page.",
                QMessageBox.Icon.Warning
            )
            return

        try:
            result = calculate_matrix_fit(samples, terms)
        except Exception as e:
            self._show_msg(
                "Calculation Failed",
                str(e),
                QMessageBox.Icon.Warning
            )
            return

        self.current_result = {
            "target": target,
            "terms": terms,
            "coefficients": result["coefficients"],
            "point_count": result["point_count"],
            "r2": result["r2"],
            "rmse": result["rmse"],
            "sd": result["sd"],
            "working_curve_id": next(
                (s.get("working_curve_id") for s in samples if s.get("working_curve_id")),
                None,
            ),
        }

        self._fill_sample_table(terms, result["points"])
        self._fill_coefficient_table(result["coefficients"])

        r2 = result["r2"]
        text = (
            f"S.D. = {result['sd']:.6f}     "
            f"Points = {result['point_count']}     "
            f"Working Curve ID = {self.current_result['working_curve_id'] or 'legacy'}     "
            f"R² = {f'{r2:.6f}' if r2 is not None else '—'}"
        )
        if result["warnings"]:
            text += "     " + result["warnings"][0]
        self.result_label.setText(text)

    def _fill_coefficient_table(self, coefficients: list):
        self.coeff_table.setRowCount(len(coefficients))
        for row, entry in enumerate(coefficients):
            channel = self._channel(entry["element"])
            applied = (
                "C0 + l · Cj" if entry["type"] == "L" else "C0 · (1 + d · Cj)"
            )
            cells = [channel["ar_no"], channel["itg"], channel["ele"], channel["name"],
                     entry["type"], f"{entry['coefficient']:.8f}", applied]
            for col, value in enumerate(cells):
                item = QTableWidgetItem(str(value))
                item.setTextAlignment(
                    Qt.AlignmentFlag.AlignCenter if col != 5
                    else Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
                )
                self.coeff_table.setItem(row, col, item)

    def _on_file_to_page6(self):
        # always from the elements and flags selected now
        self._on_calculate()

        if not self.current_result:
            return

        count = self._file_current_result_to_page6()

        self._show_msg(
            "Filed",
            f"{count} matrix coefficient(s) filed as inactive Page 6 candidates.\n\n"
            "They are not used by analyses until each is activated on Page 6."
        )

    def _file_current_result_to_page6(self) -> int:
        result = self.current_result
        filed = 0

        session = get_session()

        try:
            group = session.get(AnalyticalGroup, self.group_id)

            if not group:
                return 0

            for entry in result["coefficients"]:
                create_matrix_candidate(
                    session,
                    self.group_id,
                    result["target"],
                    entry["element"],
                    entry["type"],
                    entry["coefficient"],
                    source_working_curve_id=result.get("working_curve_id"),
                    point_count=result.get("point_count", 0),
                    fit_stats={"r2": result.get("r2"), "rmse": result.get("rmse")},
                )
                filed += 1

            # The candidates remain inactive. Do not write them to legacy Page 6
            # JSON because legacy consumers treat every stored row as active.
            # Page 6 synchronizes the compatibility JSON when a candidate is
            # explicitly activated.

        finally:
            session.close()

        return filed

    # =========================================================================
    # Helpers
    # =========================================================================

    def _to_float(self, value, default: float = 0.0) -> float:
        try:
            text = str(value).strip()

            if text == "":
                return default

            return float(text)

        except (TypeError, ValueError):
            return default

    # =========================================================================
    # Navigation / Export
    # =========================================================================

    def _on_page6(self):
        from ui.anainf.page_06_matrix import CorrectionPage

        self.main_window.set_right_widget(
            CorrectionPage(
                self.main_window,
                self.group_id,
                self.group_name
            )
        )

    def _on_working_curve_regression(self):
        from ui.regression.regression_calculation_page import RegressionCalculationPage

        self.main_window.set_right_widget(
            RegressionCalculationPage(
                self.main_window,
                self.group_id,
                self.group_name
            )
        )

    def _on_chemical_standards(self):
        from ui.regression.chemical_standards_page import ChemicalStandardsPage

        self.main_window.set_right_widget(
            ChemicalStandardsPage(
                self.main_window,
                self.group_id,
                self.group_name
            )
        )

    def _on_export_csv(self):
        target = self._target_element()
        terms = self._selected_terms()

        if not target or not terms:
            self._show_msg(
                "Missing Selection",
                "Please select the element to be corrected and its matrix elements.",
                QMessageBox.Icon.Warning
            )
            return

        path, _ = QFileDialog.getSaveFileName(
            self,
            "Export Matrix Calculation Data",
            f"matrix_{target}.csv",
            "CSV Files (*.csv)"
        )

        if not path:
            return

        try:
            with open(path, "w", newline="", encoding="utf-8") as f:
                writer = csv.writer(f)
                writer.writerow(["Element to be corrected", self._channel(target)["text"]])

                headers = [
                    self.table.horizontalHeaderItem(col).text()
                    for col in range(self.table.columnCount())
                ]
                writer.writerow(headers)
                for row in range(self.table.rowCount()):
                    writer.writerow([
                        self.table.item(row, col).text() if self.table.item(row, col) else ""
                        for col in range(self.table.columnCount())
                    ])

                if self.current_result:
                    writer.writerow([])
                    writer.writerow(["AR-No.", "ITG", "ELE", "NAME", "D/L", "Coefficient"])
                    for entry in self.current_result["coefficients"]:
                        channel = self._channel(entry["element"])
                        writer.writerow([
                            channel["ar_no"], channel["itg"], channel["ele"],
                            channel["name"], entry["type"], entry["coefficient"],
                        ])
                    writer.writerow(["S.D.", self.current_result["sd"]])
                    writer.writerow(["Points", self.current_result["point_count"]])

            self._show_msg(
                "Exported",
                f"Matrix calculation data exported to:\n{path}"
            )

        except Exception as e:
            self._show_msg(
                "Export Failed",
                str(e),
                QMessageBox.Icon.Critical
            )

    def _on_print(self):
        self._show_msg("Print", "Print coming soon.")

    def _on_cancel(self):
        self.main_window._show_home_content()

    # =========================================================================
    # Message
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
