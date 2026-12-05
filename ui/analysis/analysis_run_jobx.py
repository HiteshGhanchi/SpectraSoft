"""
SpectraSoft — Job X: Content Analysis

This is the final routine analysis job.

Workflow:
1. User enters sample name.
2. User presses Start one or more times to collect burns.
3. AnalysisWorker returns pre-correction intensities.
4. CorrectionEngine applies:
      Page 4 drift correction
      Page 5 working curve
      Page 6 matrix correction
      Page 7 master correction
      Page 9 purity calculation
5. Page 8 display rules are used for order/formatting.
6. Table shows Element | AVE | N=1 | N=2 | ...

Important:
- Job X displays final chemical content values.
- Job X does not file calibration coefficients.
- Job X uses all registered analytical group data.
"""

from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel,
    QPushButton, QFrame, QMessageBox, QLineEdit,
    QProgressBar, QTableWidget, QTableWidgetItem,
    QAbstractItemView, QFileDialog, QComboBox
)
from PyQt6.QtCore import Qt, QTimer, QDate
from PyQt6.QtGui import QTextDocument, QPageLayout
from PyQt6.QtPrintSupport import QPrinter, QPrintPreviewDialog

from core.analysis.analysis_worker import AnalysisWorker
from ui.analysis.job_page_style import restyle_job_page
from core.analysis.channel_identity import channel_labels
from core.analysis.correction_engine import CorrectionEngine
from core.persistence.database import get_session
from core.persistence.models import (
    AnalyticalGroup,
    ProductSpecification,
    RControlSetting,
    ResultCalculationSetting,
)
from core.persistence.result_repository import file_analysis_result
from core.analysis.result_evaluation import evaluate_element_flags, evaluate_r_control
from core.persistence.matrix_correction_repository import (
    get_active_matrix_correction_dicts,
    get_authoritative_matrix_correction_keys,
)

import csv


class JobXRunPage(QWidget):
    """Job X: Content Analysis page."""

    def __init__(self, main_window, group_id: int, group_name: str, job_type: str = "X"):
        super().__init__()

        self.main_window = main_window
        self.group_id = group_id
        self.group_name = group_name
        self.job_type = job_type

        self.worker = None

        # Each item is final content result for one burn:
        # {"C": 0.1234, "SI": 0.6500, ...}
        self.results = []

        self.element_names = []

        self.an_count = 0
        self.tan_count = 0

        self.setAutoFillBackground(True)
        p = self.palette()
        p.setColor(self.backgroundRole(), Qt.GlobalColor.lightGray)
        self.setPalette(p)

        self._load_elements()
        self.product_names = self._load_products()
        self._build_ui()
        self._update_table()
        restyle_job_page(self)
        self.product_combo.setMaximumWidth(16777215)

    # =========================================================================
    # UI
    # =========================================================================

    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # ── Title Bar ──────────────────────────────────────────────────────
        title_bar = QWidget()
        title_bar.setFixedHeight(24)
        title_bar.setStyleSheet("background:#5c9bd5;")

        title_layout = QHBoxLayout(title_bar)
        title_layout.setContentsMargins(12, 0, 12, 0)

        self.title_label = QLabel(f"Job X: Content Analysis - {self.group_name}")
        self.title_label.setStyleSheet("color:white;font:bold 10pt Arial;")

        title_layout.addWidget(self.title_label)
        title_layout.addStretch()

        root.addWidget(title_bar)

        # ── Outer Frame ──────────────────────────────────────────────────
        outer = QFrame()
        outer.setFrameShape(QFrame.Shape.Box)
        outer.setFrameShadow(QFrame.Shadow.Sunken)
        outer.setLineWidth(2)
        outer.setStyleSheet("background:white;")

        root.addWidget(outer, stretch=1)

        outer_layout = QVBoxLayout(outer)
        outer_layout.setContentsMargins(10, 10, 10, 10)
        outer_layout.setSpacing(6)

        # ── Parameters ────────────────────────────────────────────────────
        self.params_area = QWidget()
        self.params_area.setFixedHeight(44)
        outer_layout.addWidget(self.params_area)

        self._build_params_area()

        # ── Progress Bar ─────────────────────────────────────────────────
        self.progress_bar = QProgressBar()
        self.progress_bar.setValue(0)
        self.progress_bar.setStyleSheet(
            "QProgressBar{"
            "background:#f0f0f0;"
            "border:1px solid #888888;"
            "height:20px;"
            "text-align:center;"
            "}"
            "QProgressBar::chunk{"
            "background:#0078d7;"
            "}"
        )
        outer_layout.addWidget(self.progress_bar)

        # ── Status Label ─────────────────────────────────────────────────
        self.status_label = QLabel("Ready. Enter sample name and press Start.")
        self.status_label.setStyleSheet(
            "QLabel{"
            "background:#d4d0c8;"
            "color:#333333;"
            "font:9pt Arial;"
            "border:1px solid #888888;"
            "padding:4px 6px;"
            "}"
        )
        outer_layout.addWidget(self.status_label)

        # ── ST Counter ───────────────────────────────────────────────────
        self.st_counter = QLabel("Burn: —")
        self.st_counter.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.st_counter.setStyleSheet("font:bold 9pt Arial; color:#555555;")
        outer_layout.addWidget(self.st_counter)

        # ── Results Table ────────────────────────────────────────────────
        self.table = QTableWidget()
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
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.verticalHeader().setDefaultSectionSize(27)

        outer_layout.addWidget(self.table, stretch=1)

        # ── Footer ───────────────────────────────────────────────────────
        footer = QWidget()
        footer.setAutoFillBackground(True)

        fbp = footer.palette()
        fbp.setColor(footer.backgroundRole(), Qt.GlobalColor.lightGray)
        footer.setPalette(fbp)

        footer.setStyleSheet("background:#d4d0c8; border-top:1px solid #888888;")
        footer.setFixedHeight(28)

        footer_layout = QHBoxLayout(footer)
        footer_layout.setContentsMargins(10, 4, 10, 4)
        footer_layout.setSpacing(20)

        self.an_label = QLabel("AN: 0")
        self.an_label.setStyleSheet("font:9pt Arial; color:black;")
        self.an_label.setVisible(False)
        footer_layout.addWidget(self.an_label)

        self.tan_label = QLabel("TAN: 0")
        self.tan_label.setStyleSheet("font:9pt Arial; color:black;")
        self.tan_label.setVisible(False)
        footer_layout.addWidget(self.tan_label)

        footer_layout.addStretch()

        outer_layout.addWidget(footer)

        # ── Buttons ──────────────────────────────────────────────────────
        btn_bar = QWidget()
        btn_bar.setAutoFillBackground(True)

        bbp = btn_bar.palette()
        bbp.setColor(btn_bar.backgroundRole(), Qt.GlobalColor.lightGray)
        btn_bar.setPalette(bbp)

        btn_bar.setFixedHeight(40)

        btn_layout = QHBoxLayout(btn_bar)
        btn_layout.setContentsMargins(0, 4, 0, 4)
        btn_layout.setSpacing(4)

        btn_style = self._button_style()

        self.btn_start = QPushButton("Start")
        self.btn_start.setStyleSheet(btn_style)
        self.btn_start.clicked.connect(self._on_start)

        self.btn_stop = QPushButton("Stop")
        self.btn_stop.setStyleSheet(btn_style)
        self.btn_stop.clicked.connect(self._on_stop)
        self.btn_stop.setEnabled(False)

        self.btn_reset = QPushButton("Reset")
        self.btn_reset.setStyleSheet(btn_style)
        self.btn_reset.clicked.connect(self._on_reset)

        self.btn_file_result = QPushButton("File Result")
        self.btn_file_result.setStyleSheet(btn_style)
        self.btn_file_result.clicked.connect(self._on_file_result)

        self.btn_print = QPushButton("Print")
        self.btn_print.setStyleSheet(btn_style)
        self.btn_print.clicked.connect(self._on_print)

        self.btn_export = QPushButton("Export CSV")
        self.btn_export.setStyleSheet(btn_style)
        self.btn_export.clicked.connect(self._on_export)

        btn_layout.addWidget(self.btn_start)
        btn_layout.addWidget(self.btn_stop)
        btn_layout.addWidget(self.btn_reset)
        btn_layout.addWidget(self.btn_file_result)
        btn_layout.addWidget(self.btn_print)
        btn_layout.addWidget(self.btn_export)

        btn_layout.addStretch()

        cancel_btn = QPushButton("Cancel")
        cancel_btn.setStyleSheet(btn_style)
        cancel_btn.clicked.connect(self._on_cancel)
        btn_layout.addWidget(cancel_btn)

        outer_layout.addWidget(btn_bar)

    def _build_params_area(self):
        layout = QVBoxLayout(self.params_area)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        row = QHBoxLayout()
        row.setSpacing(8)

        lbl = QLabel("Sample Name:")
        lbl.setStyleSheet("color:black;font:9pt Arial;")
        row.addWidget(lbl)

        self.sample_name = QLineEdit("")
        self.sample_name.setPlaceholderText("Enter unknown sample name")
        self.sample_name.setFixedWidth(260)
        self.sample_name.setStyleSheet(
            "QLineEdit{"
            "background:white;"
            "color:black;"
            "border:1px solid #888888;"
            "font:9pt Arial;"
            "padding:2px 4px;"
            "}"
        )
        self.sample_name.textEdited.connect(self._on_sample_name_edited)
        row.addWidget(self.sample_name)

        row.addWidget(QLabel("Product:"))
        self.product_combo = QComboBox()
        self.product_combo.addItem("(none)", "")
        self.product_combo.addItems(self.product_names)
        self.product_combo.setFixedWidth(180)
        row.addWidget(self.product_combo)

        row.addStretch()
        layout.addLayout(row)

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

    # =========================================================================
    # Sample Name
    # =========================================================================

    def _on_sample_name_edited(self, text: str):
        upper = text.upper()

        if text != upper:
            pos = self.sample_name.cursorPosition()
            self.sample_name.blockSignals(True)
            self.sample_name.setText(upper)
            self.sample_name.setCursorPosition(pos)
            self.sample_name.blockSignals(False)

    def _current_sample_name(self) -> str:
        return self.sample_name.text().strip().upper()

    # =========================================================================
    # Data Loading
    # =========================================================================

    def _load_elements(self):
        """
        Load element/display names from Page 3.
        """
        self.element_names = []

        session = get_session()

        try:
            group = session.get(AnalyticalGroup, self.group_id)

            if group and isinstance(group.page_03_channel, list):
                # one row per element NAME: a channel skip (two AR rows with
                # one name) gives a single result
                for channel in channel_labels(group.page_03_channel):
                    label = str(channel["label"]).strip()
                    if label and label not in self.element_names:
                        self.element_names.append(label)

        finally:
            session.close()

    def _load_products(self) -> list[str]:
        session = get_session()
        try:
            return sorted({
                row.product_name
                for row in session.query(ProductSpecification).filter_by(
                    analytical_group_id=self.group_id
                ).all()
                if row.product_name
            })
        finally:
            session.close()

    def _load_group_data_for_correction(self) -> dict:
        """
        Load all correction/configuration pages needed for Job X.
        """
        session = get_session()

        try:
            group = session.get(AnalyticalGroup, self.group_id)

            if not group:
                return {}

            product_specs = {}
            for row in session.query(ProductSpecification).filter_by(
                analytical_group_id=self.group_id
            ).all():
                product_specs.setdefault(row.product_name, {})[row.element_key] = {
                    "lower": row.lower_limit,
                    "upper": row.upper_limit,
                    "trace": row.trace_limit,
                }
            r_control = {
                row.element_key: {"a": row.a, "b": row.b, "c": row.c}
                for row in session.query(RControlSetting).filter_by(
                    analytical_group_id=self.group_id
                ).all()
            }
            result_settings = session.query(ResultCalculationSetting).filter_by(
                analytical_group_id=self.group_id
            ).one_or_none()

            return {
                "page_03_channel": group.page_03_channel or {},
                "page_04_drift": group.page_04_drift or {},
                "page_05_wc": group.page_05_wc or {},
                "page_06_matrix": group.page_06_matrix or {},
                "page_06_active_corrections": get_active_matrix_correction_dicts(
                    session, self.group_id
                ),
                "page_06_authoritative_keys": get_authoritative_matrix_correction_keys(
                    session, self.group_id
                ),
                "page_07_master": group.page_07_master or {},
                "page_08_display": group.page_08_display or {},
                "page_09_purity": group.page_09_purity or {},
                "page_10_product_specs": product_specs,
                "page_11_r_control": r_control,
                "page_12_result_settings": result_settings.settings if result_settings else {},
            }

        finally:
            session.close()

    # =========================================================================
    # Correction Pipeline
    # =========================================================================

    def _apply_content_pipeline(self, results: dict) -> dict:
        """Full correction chain for one burn.

        The worker's AR-keyed intensities ("AR:n") go through the AR chain, which
        merges a channel skip into one content per NAME. Name-keyed input (old
        callers) still uses the name chain.
        """
        engine = CorrectionEngine(self._load_group_data_for_correction())
        by_channel = results.get("channel_intensities") if isinstance(results, dict) else None
        if isinstance(by_channel, dict) and by_channel:
            return engine.apply_all_by_channel(by_channel)
        return engine.apply_all(results)

    def _display_element_names(self) -> list:
        """
        Determine display order using Page 8.

        If Page 8 has any ORDER > 0:
            show ORDER > 0 sorted by ORDER.

        Otherwise:
            show Page 3 order.
        """
        group_data = self._load_group_data_for_correction()
        page8 = group_data.get("page_08_display", {})

        if not isinstance(page8, dict):
            return list(self.element_names)

        rows = page8.get("rows", [])

        if not isinstance(rows, list):
            return list(self.element_names)

        ordered = []

        for row in rows:
            try:
                order = int(float(str(row.get("order", "0")).strip() or "0"))
            except (TypeError, ValueError):
                order = 0

            name = str(row.get("name", "")).strip()

            if order > 0 and name:
                ordered.append((order, name))

        if not ordered:
            return list(self.element_names)

        ordered.sort(key=lambda x: x[0])
        return list(dict.fromkeys(name for _, name in ordered))

    def _format_value_for_element(self, elem: str, value) -> str:
        """
        Format one result value using Page 8 DECI/MAGN.
        """
        group_data = self._load_group_data_for_correction()
        page8 = group_data.get("page_08_display", {})

        deci = 0
        magn = 0
        fig = 0

        if isinstance(page8, dict) and isinstance(page8.get("rows"), list):
            for row in page8["rows"]:
                name = str(row.get("name", "")).strip()

                if name.upper() == elem.upper():
                    try:
                        deci = int(float(str(row.get("deci", "0")).strip() or "0"))
                    except (TypeError, ValueError):
                        deci = 0

                    try:
                        magn = int(float(str(row.get("magn", "0")).strip() or "0"))
                    except (TypeError, ValueError):
                        magn = 0

                    try:
                        fig = int(float(str(row.get("fig", "0")).strip() or "0"))
                    except (TypeError, ValueError):
                        fig = 0

                    break

        return CorrectionEngine.format_value(value, deci=deci, magn=magn, fig=fig)

    # =========================================================================
    # Table
    # =========================================================================

    def _update_table(self):
        if not self.element_names:
            self.table.setRowCount(0)
            self.table.setColumnCount(0)
            self.status_label.setText(
                "No elements configured. Complete Page 3 before running Job X."
            )
            return

        num_burns = len(self.results)
        num_cols = 2 + num_burns

        display_elements = self._display_element_names()

        self.table.setRowCount(len(display_elements))
        self.table.setColumnCount(num_cols)

        headers = ["Element", "AVE"]

        for i in range(num_burns):
            headers.append(f"N={i + 1}")

        self.table.setHorizontalHeaderLabels(headers)

        self.table.setColumnWidth(0, 100)
        self.table.setColumnWidth(1, 100)

        for i in range(num_burns):
            self.table.setColumnWidth(2 + i, 100)

        averages = self._calculate_averages()

        for row, elem in enumerate(display_elements):
            elem_item = QTableWidgetItem(elem)
            elem_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.table.setItem(row, 0, elem_item)

            if elem in averages:
                avg_text = self._format_value_for_element(elem, averages[elem])
            else:
                avg_text = ""

            avg_item = QTableWidgetItem(avg_text)
            avg_item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            self.table.setItem(row, 1, avg_item)

            for burn_index, burn in enumerate(self.results):
                if elem in burn:
                    text = self._format_value_for_element(elem, burn[elem])
                else:
                    text = ""

                val_item = QTableWidgetItem(text)
                val_item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                self.table.setItem(row, 2 + burn_index, val_item)

        self.table.resizeRowsToContents()

    def _calculate_averages(self) -> dict:
        averages = {}

        for elem in self.element_names:
            values = []

            for burn in self.results:
                if elem in burn:
                    try:
                        values.append(float(burn[elem]))
                    except (TypeError, ValueError):
                        pass

            if values:
                averages[elem] = sum(values) / len(values)

        return averages

    def _update_footer_counts(self):
        self.an_label.setText(f"AN: {self.an_count}")
        self.tan_label.setText(f"TAN: {self.tan_count}")

    # =========================================================================
    # Actions
    # =========================================================================

    def _on_start(self):
        if self.worker and self.worker.isRunning():
            return

        if not self.element_names:
            QMessageBox.warning(
                self,
                "No Elements",
                "No elements are configured for this analytical group.\n\n"
                "Please complete Page 3 before running Job X."
            )
            return

        sample = self._current_sample_name()

        if not sample:
            QMessageBox.warning(
                self,
                "Sample Required",
                "Please enter the sample name before analysis."
            )
            return

        self.btn_start.setEnabled(False)
        self.btn_stop.setEnabled(True)
        self.sample_name.setEnabled(False)

        self.status_label.setText(f"Starting content analysis for {sample}...")
        self.progress_bar.setValue(0)

        self.worker = AnalysisWorker(
            group_id=self.group_id,
            params={
                "sample_name": sample,
                "job_type": "X"
            }
        )

        self.worker.progress.connect(self._on_progress)
        self.worker.result.connect(self._on_result)
        self.worker.error.connect(self._on_error)
        self.worker.finished.connect(self._on_finished)

        self.worker.start()

    def _on_stop(self):
        if self.worker and self.worker.isRunning():
            self.worker.stop()
            self.status_label.setText("Stopping...")
            self.btn_stop.setEnabled(False)

    def _on_progress(self, step: str, percent: int):
        self.status_label.setText(step)
        self.progress_bar.setValue(percent)

    def _on_result(self, results: dict):
        """
        Receive pre-correction intensities and calculate final content.
        """
        if "intensities" in results:
            pre_corrected = results["intensities"]
        elif "raw_adc" in results:
            pre_corrected = results["raw_adc"]
        else:
            pre_corrected = results

        final_content = self._apply_content_pipeline(results)

        group_data = self._load_group_data_for_correction()
        flags = evaluate_element_flags(
            final_content,
            group_data.get("page_10_product_specs", {}),
        )
        burn_values = {
            element: [burn.get(element) for burn in self.results] + [final_content.get(element)]
            for element in final_content
        }
        flags.update(
            evaluate_r_control(
                burn_values,
                group_data.get("page_11_r_control", {}),
            )
        )

        self.an_count += 1
        self.tan_count += 1
        self._update_footer_counts()

        self.results.append(final_content)
        self._last_flags = flags

        self.st_counter.setText(f"Burn: {len(self.results)}")
        self._update_table()

        self.status_label.setText(
            f"Burn {len(self.results)} complete for sample {self._current_sample_name()}."
        )
        self.progress_bar.setValue(100)

    def _on_error(self, error_msg: str):
        QMessageBox.critical(self, "Analysis Error", error_msg)

        self.status_label.setText(f"Error: {error_msg}")
        self.btn_start.setEnabled(True)
        self.btn_stop.setEnabled(False)
        self.sample_name.setEnabled(True)
        self.progress_bar.setValue(0)

    def _on_finished(self):
        self.worker = None

        self.btn_start.setEnabled(True)
        self.btn_stop.setEnabled(False)

        if self.status_label.text() == "Stopping...":
            self.status_label.setText("Stopped")

    def _on_reset(self):
        if self.results:
            reply = QMessageBox.question(
                self,
                "Reset",
                "Clear all burns for this sample?",
                QMessageBox.StandardButton.Yes |
                QMessageBox.StandardButton.No
            )

            if reply != QMessageBox.StandardButton.Yes:
                return

        self.results = []
        self.st_counter.setText("Burn: —")
        self.sample_name.setEnabled(True)
        self._update_table()
        self.status_label.setText("Reset. Ready for new sample.")

    def _on_file_result(self):
        if not self.results:
            QMessageBox.warning(self, "No Result", "Run at least one burn before filing.")
            return
        averages = self._calculate_averages()
        sample = self._current_sample_name()
        session = get_session()
        try:
            method_snapshot = self._load_group_data_for_correction()
            method_snapshot["product_name"] = self.product_combo.currentData() or ""
            file_analysis_result(
                session,
                self.group_id,
                "X",
                sample,
                self.results,
                averages,
                averages,
                getattr(self, "_last_flags", {}),
                method_snapshot,
            )
        finally:
            session.close()
        self.status_label.setText(f"Filed Job X result for {sample}.")

    # =========================================================================
    # Print / Export
    # =========================================================================

    def _on_print(self):
        printer = QPrinter(QPrinter.PrinterMode.HighResolution)
        printer.setPageOrientation(QPageLayout.Orientation.Landscape)

        preview = QPrintPreviewDialog(printer, self)
        preview.paintRequested.connect(self._render_print_page)
        preview.exec()

    def _render_print_page(self, printer):
        doc = QTextDocument()
        doc.setHtml(self._generate_html_report())
        doc.print(printer)

    def _generate_html_report(self) -> str:
        title = f"SpectraSoft Content Analysis Report - {self.group_name}"
        timestamp = QDate.currentDate().toString("dd-MM-yyyy")
        sample = self._current_sample_name() or "Unknown"

        rows = []

        if self.table.rowCount() > 0 and self.table.columnCount() > 0:
            for row in range(self.table.rowCount()):
                row_html = "<tr>"

                for col in range(self.table.columnCount()):
                    item = self.table.item(row, col)
                    val = item.text() if item else ""
                    row_html += f"<td>{val}</td>"

                row_html += "</tr>"
                rows.append(row_html)

        headers = ""

        for col in range(self.table.columnCount()):
            header_item = self.table.horizontalHeaderItem(col)
            headers += f"<th>{header_item.text() if header_item else ''}</th>"

        return f"""
        <html>
        <head>
            <style>
                body {{ font-family: Arial, sans-serif; margin: 20px; }}
                table {{ border-collapse: collapse; width: 100%; font-size: 9pt; }}
                th {{ background-color: #34495e; color: white; padding: 5px; }}
                td {{ border: 1px solid #777; padding: 4px; }}
            </style>
        </head>
        <body>
            <h1>{title}</h1>
            <p><b>Date:</b> {timestamp}</p>
            <p><b>Sample:</b> {sample}</p>
            <p><b>Burns:</b> {len(self.results)}</p>

            <table>
                <tr>{headers}</tr>
                {''.join(rows)}
            </table>
        </body>
        </html>
        """

    def _on_export(self):
        if not self.results:
            QMessageBox.warning(self, "No Data", "No burns to export.")
            return

        sample = self._current_sample_name() or "UNKNOWN"

        path, _ = QFileDialog.getSaveFileName(
            self,
            "Export Content Analysis",
            f"jobx_content_{sample}.csv",
            "CSV Files (*.csv)"
        )

        if not path:
            return

        try:
            with open(path, "w", newline="") as f:
                writer = csv.writer(f)

                headers = []

                for col in range(self.table.columnCount()):
                    header_item = self.table.horizontalHeaderItem(col)
                    headers.append(header_item.text() if header_item else "")

                writer.writerow(headers)

                for row_idx in range(self.table.rowCount()):
                    row_data = []

                    for col in range(self.table.columnCount()):
                        item = self.table.item(row_idx, col)
                        row_data.append(item.text() if item else "")

                    writer.writerow(row_data)

            QMessageBox.information(
                self,
                "Exported",
                f"Results exported to:\n{path}"
            )

        except Exception as e:
            QMessageBox.critical(self, "Export Failed", str(e))

    # =========================================================================
    # Navigation
    # =========================================================================

    def _on_cancel(self):
        if self.worker and self.worker.isRunning():
            reply = QMessageBox.question(
                self,
                "Cancel Analysis",
                "Analysis is still running. Stop and cancel?",
                QMessageBox.StandardButton.Yes |
                QMessageBox.StandardButton.No
            )

            if reply == QMessageBox.StandardButton.Yes:
                self.worker.stop()
                QTimer.singleShot(500, self._go_back)
            else:
                return
        else:
            self._go_back()

    def _go_back(self):
        from ui.analysis.job_selection import JobSelectionPage
        self.main_window.set_right_widget(JobSelectionPage(self.main_window))

    def wants_fullscreen(self) -> bool:
        return True
