"""
SpectraSoft — Job 8: INT.2 for Target

This page captures drift target intensities for Page 4.

Workflow (manual 9.6):
1. User picks a sample name registered in H, L or K on Page 4 (and, if wanted,
   an Index).
2. User presses Start once per burn; N burns are collected (N is set on this
   page, standing in for the manual's Mode O).
3. The table shows only the elements that use this sample, as
   Element | AVE | N=1 | N=2 | ...
4. After the Nth burn "File Completed" is shown and the AVE values are filed
   into Page 4 by AR number:
   - If Page 4 H sample name matches current sample name -> H Target
   - If Page 4 L sample name matches current sample name -> L Target
   - If Page 4 K sample name matches current sample name -> K Target
5. Measuring the same sample again replaces the filed values (manual note 2).
6. An element name turns blue once its H and L targets are filed, and red once
   H, L and K are all filed (manual note 3).

Important:
- Target values filed into Page 4 are processed intensities, not raw ADC.
- AnalysisWorker handles real MCU communication.
- Empty H/L/K values on Page 4 are allowed and skipped.
- "*" in H/L/K means intentionally excluded / internal-standard anchor and is skipped.
"""

from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel,
    QPushButton, QFrame, QMessageBox,
    QProgressBar, QTableWidget, QTableWidgetItem, QComboBox,
    QAbstractItemView, QFileDialog, QSpinBox, QLineEdit
)
from PyQt6.QtCore import Qt, QTimer, QDate
from PyQt6.QtGui import QTextDocument, QPageLayout, QColor
from PyQt6.QtPrintSupport import QPrinter, QPrintPreviewDialog

from core.analysis.analysis_worker import AnalysisWorker
from core.analysis.channel_identity import (
    channel_display_name,
    normalized_channel_rows,
)
from core.analysis.drift_service import (
    file_target_values_by_ar,
    rows_matching_sample,
    target_fill_state,
)
from core.persistence.database import get_session
from core.persistence.models import AnalyticalGroup

import csv

# Manual 9.3: the number of analyses N can be set up to 21.
MAX_BURNS = 21
FILL_COLORS = {"blue": "#1a5fb4", "red": "#c01c28"}
from ui.analysis.job_page_style import restyle_job_page


class Job8RunPage(QWidget):
    """Job 8: INT.2 for Target page."""

    def __init__(self, main_window, group_id: int, group_name: str, job_type: str):
        super().__init__()

        self.main_window = main_window
        self.group_id = group_id
        self.group_name = group_name
        self.job_type = job_type

        self.worker = None
        self.results = []
        self.channels = []
        self._filed = False

        self.an_count = 0
        self.tan_count = 0

        self.setAutoFillBackground(True)
        p = self.palette()
        p.setColor(self.backgroundRole(), Qt.GlobalColor.lightGray)
        self.setPalette(p)

        self._build_ui()
        self._setup_job_ui()
        self._load_elements()
        self._update_table()
        restyle_job_page(self)
        if not self._load_page4_sample_names():
            self.status_label.setText(
                "No H, L or K sample names are saved on Page 4 yet. Type them in the H, L or K "
                "column(s) on Page 4, press OK, then open this job again."
            )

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

        self.title_label = QLabel(f"Job 8: INT.2 for Target - {self.group_name}")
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
        self.status_label = QLabel(
            "Ready. Enter a Page 4 sample name, then press Start."
        )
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

        self.an_label = QLabel("Burns this session: 0")
        self.an_label.setStyleSheet("font:9pt Arial; color:black;")
        footer_layout.addWidget(self.an_label)

        self.tan_label = QLabel("TAN: 0")
        self.tan_label.setStyleSheet("font:9pt Arial; color:black;")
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

        self.btn_print = QPushButton("Print")
        self.btn_print.setStyleSheet(btn_style)
        self.btn_print.clicked.connect(self._on_print)

        self.btn_export = QPushButton("Export CSV")
        self.btn_export.setStyleSheet(btn_style)
        self.btn_export.clicked.connect(self._on_export)

        self.btn_reset = QPushButton("Reset")
        self.btn_reset.setStyleSheet(btn_style)
        self.btn_reset.clicked.connect(self._on_reset)

        btn_layout.addWidget(self.btn_start)
        btn_layout.addWidget(self.btn_stop)
        btn_layout.addWidget(self.btn_print)
        btn_layout.addWidget(self.btn_export)
        btn_layout.addWidget(self.btn_reset)

        btn_layout.addStretch()

        cancel_btn = QPushButton("Cancel")
        cancel_btn.setStyleSheet(btn_style)
        cancel_btn.clicked.connect(self._on_cancel)
        btn_layout.addWidget(cancel_btn)

        outer_layout.addWidget(btn_bar)

    def _setup_job_ui(self):
        if self.params_area.layout():
            while self.params_area.layout().count():
                item = self.params_area.layout().takeAt(0)
                if item.widget():
                    item.widget().deleteLater()

            old_layout = self.params_area.layout()
            if old_layout:
                old_layout.deleteLater()

        layout = QVBoxLayout(self.params_area)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        row = QHBoxLayout()
        row.setSpacing(8)

        lbl = QLabel("Sample Name:")
        lbl.setStyleSheet("color:black;font:9pt Arial;")
        row.addWidget(lbl)

        self.sample_name = QComboBox()
        self.sample_name.setFixedWidth(260)
        self.sample_name.setStyleSheet(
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

        sample_names = self._load_page4_sample_names()

        self.sample_name.addItem("", "")

        for sample in sample_names:
            self.sample_name.addItem(sample, sample)

        self.sample_name.currentIndexChanged.connect(self._on_sample_changed)
        row.addWidget(self.sample_name)

        row.addSpacing(12)
        n_label = QLabel("N:")
        n_label.setStyleSheet("color:black;font:9pt Arial;")
        row.addWidget(n_label)
        self.n_spin = QSpinBox()
        self.n_spin.setRange(1, MAX_BURNS)
        self.n_spin.setValue(1)
        self.n_spin.setToolTip("Number of burns to average before the targets are filed")
        row.addWidget(self.n_spin)

        row.addSpacing(12)
        index_label = QLabel("Index:")
        index_label.setStyleSheet("color:black;font:9pt Arial;")
        row.addWidget(index_label)
        self.index_edit = QLineEdit()
        self.index_edit.setFixedWidth(140)
        self.index_edit.setPlaceholderText("any characters")
        row.addWidget(self.index_edit)

        row.addStretch()
        layout.addLayout(row)

    def _load_page4_sample_names(self) -> list:
        """
        Load unique sample names from Page 4 H/L/K columns.

        Rules:
        - Blank values are ignored.
        - "*" values are ignored because they mark skipped/internal-standard rows.
        - Names are converted to uppercase.
        """
        session = get_session()

        try:
            group = session.get(AnalyticalGroup, self.group_id)

            if not group or not group.page_04_drift:
                return []

            page4 = group.page_04_drift

            if not isinstance(page4, dict):
                return []

            rows = page4.get("rows", [])

            if not isinstance(rows, list):
                return []

            samples = set()

            for row in rows:
                for key in ["h_sample", "l_sample", "k_sample"]:
                    value = str(row.get(key, "")).strip().upper()

                    if not value:
                        continue

                    if value == "*":
                        continue

                    samples.add(value)

            return sorted(samples)

        finally:
            session.close()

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

    def _current_sample_name(self) -> str:
        return str(self.sample_name.currentData() or "").strip().upper()

    # =========================================================================
    # Data Loading
    # =========================================================================

    def _load_elements(self):
        session = get_session()

        try:
            group = session.get(AnalyticalGroup, self.group_id)

            if group and group.page_03_channel:
                for index, entry in enumerate(
                    normalized_channel_rows(group.page_03_channel)
                ):
                    label = channel_display_name(entry, index)
                    if label:
                        self.channels.append(
                            {"ar_no": int(entry["ar_no"]), "label": label}
                        )

        finally:
            session.close()

    def _page4_rows(self) -> list:
        """Page 4 rows as saved now (fresh from the database)."""
        session = get_session()

        try:
            group = session.get(AnalyticalGroup, self.group_id)
            page4 = group.page_04_drift if group else None
            if isinstance(page4, dict) and isinstance(page4.get("rows"), list):
                return [dict(row) for row in page4["rows"]]
            return []

        finally:
            session.close()

    def _visible_channels(self, page4_rows: list) -> list:
        """Manual 9.6 step 6: only the elements that use the selected sample."""
        wanted = set()
        for row in rows_matching_sample(page4_rows, self._current_sample_name()):
            try:
                wanted.add(int(str(row.get("ar_no", "")).strip()))
            except ValueError:
                continue
        return [ch for ch in self.channels if ch["ar_no"] in wanted]

    # =========================================================================
    # Table
    # =========================================================================

    def _table_data(self, channels: list):
        """(headers, rows of text) for the given channels and the burns so far."""
        averages = self._calculate_averages()
        headers = ["Element", "AVE"] + [f"N={i + 1}" for i in range(len(self.results))]
        rows = []
        for channel in channels:
            ar_no = channel["ar_no"]
            row = [
                channel["label"],
                f"{averages[ar_no]:.5f}" if ar_no in averages else "",
            ]
            for burn in self.results:
                row.append(f"{float(burn[ar_no]):.5f}" if ar_no in burn else "")
            rows.append(row)
        return headers, rows

    def _update_table(self):
        if not self.channels:
            self.table.setRowCount(0)
            self.table.setColumnCount(0)
            self.status_label.setText(
                "No elements configured. Complete Page 3 before running Job 8."
            )
            return

        page4_rows = self._page4_rows()
        by_ar = {}
        for page4_row in page4_rows:
            try:
                by_ar[int(str(page4_row.get("ar_no", "")).strip())] = page4_row
            except ValueError:
                continue

        channels = self._visible_channels(page4_rows)
        headers, rows = self._table_data(channels)

        self.table.setRowCount(len(rows))
        self.table.setColumnCount(len(headers))
        self.table.setHorizontalHeaderLabels(headers)
        for col in range(len(headers)):
            self.table.setColumnWidth(col, 90)

        for row_index, (channel, cells) in enumerate(zip(channels, rows)):
            for col, text in enumerate(cells):
                item = QTableWidgetItem(text)
                item.setTextAlignment(
                    Qt.AlignmentFlag.AlignCenter if col == 0
                    else Qt.AlignmentFlag.AlignRight
                )
                if col == 0:
                    state = target_fill_state(by_ar.get(channel["ar_no"], {}))
                    if state:
                        item.setForeground(QColor(FILL_COLORS[state]))
                        font = item.font()
                        font.setBold(True)
                        item.setFont(font)
                self.table.setItem(row_index, col, item)

        self.table.resizeRowsToContents()

    def _calculate_averages(self) -> dict:
        """Average of each channel over the burns so far, keyed by AR number."""
        averages = {}

        for channel in self.channels:
            ar_no = channel["ar_no"]
            values = []

            for burn in self.results:
                if ar_no in burn:
                    try:
                        values.append(float(burn[ar_no]))
                    except (TypeError, ValueError):
                        pass

            if values:
                averages[ar_no] = sum(values) / len(values)

        return averages

    def _burn_from_result(self, results: dict) -> dict:
        """One burn as {AR number: intensity}."""
        by_channel = results.get("channel_intensities")
        if isinstance(by_channel, dict):
            burn = {}
            for key, value in by_channel.items():
                if str(key).startswith("AR:"):
                    try:
                        burn[int(str(key)[3:])] = float(value)
                    except ValueError:
                        continue
            if burn:
                return burn

        data = results.get("intensities") or results.get("raw_adc") or results
        burn = {}
        for channel in self.channels:
            if channel["label"] in data:
                try:
                    burn[channel["ar_no"]] = float(data[channel["label"]])
                except (TypeError, ValueError):
                    continue
        return burn

    def _update_footer_counts(self):
        self.an_label.setText(f"Burns this session: {self.an_count}")
        self.tan_label.setText(f"TAN: {self.tan_count}")

    # =========================================================================
    # Actions
    # =========================================================================

    def _on_start(self):
        if self.worker and self.worker.isRunning():
            return

        if not self.channels:
            QMessageBox.warning(
                self,
                "No Elements",
                "No elements are configured for this analytical group.\n\n"
                "Please complete Page 3 before running Job 8."
            )
            return

        sample = self._current_sample_name()

        if not sample:
            QMessageBox.warning(
                self,
                "Sample Required",
                "Please select a sample name registered on Page 4."
            )
            return

        if sample == "*":
            QMessageBox.warning(
                self,
                "Invalid Sample",
                "'*' is reserved for skipped/internal-standard rows and cannot be measured in Job 8."
            )
            return

        if self._filed:
            # Manual 9.6 note 2: measuring the same sample again replaces
            # the values filed from the previous set of burns.
            self.results = []
            self._filed = False
            self.st_counter.setText("Burn: \u2014")
            self._update_table()

        self.btn_start.setEnabled(False)
        self.btn_stop.setEnabled(True)
        self.sample_name.setEnabled(False)
        self.n_spin.setEnabled(False)
        self.index_edit.setEnabled(False)

        self.status_label.setText(
            f"Starting burn {len(self.results) + 1} of {self.n_spin.value()} "
            f"for {sample}..."
        )
        self.progress_bar.setValue(0)

        self.worker = AnalysisWorker(
            group_id=self.group_id,
            params={
                "sample_name": sample,
                "job_type": "8"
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
        self.an_count += 1
        self.tan_count += 1
        self._update_footer_counts()

        self.results.append(self._burn_from_result(results))

        self.st_counter.setText(f"Burn: {len(self.results)}")
        self._update_table()
        self.progress_bar.setValue(100)

        total = self.n_spin.value()
        sample = self._current_sample_name()
        if len(self.results) >= total:
            self._file_to_page4()
        else:
            self.status_label.setText(
                f"Burn {len(self.results)} of {total} complete for sample {sample}. "
                "Move to a new spot and press Start."
            )

    def _on_sample_changed(self, _index):
        """A different sample starts a fresh set of burns."""
        if self.worker and self.worker.isRunning():
            return
        self.results = []
        self._filed = False
        self.st_counter.setText("Burn: \u2014")
        self._update_table()
        self.status_label.setText("Ready. Press Start to measure the selected sample.")

    def _on_error(self, error_msg: str):
        QMessageBox.critical(self, "Analysis Error", error_msg)

        self.status_label.setText(f"Error: {error_msg}")
        self.btn_start.setEnabled(True)
        self.btn_stop.setEnabled(False)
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

            if reply == QMessageBox.StandardButton.Yes:
                self.results = []
                self._filed = False
                self.st_counter.setText("Burn: \u2014")
                self.sample_name.setEnabled(True)
                self.n_spin.setEnabled(True)
                self.index_edit.setEnabled(True)
                self._update_table()
                self.status_label.setText("Reset. Ready for new target sample.")

    # =========================================================================
    # Cal / File to Page 4
    # =========================================================================

    def _file_to_page4(self):
        """File the averages into Page 4 once the Nth burn is done."""
        sample = self._current_sample_name()

        if not sample or sample == "*" or not self.results:
            return

        averages = self._calculate_averages()

        if not averages:
            QMessageBox.warning(
                self,
                "No Data",
                "No valid average intensities are available."
            )
            return

        filed_count = self._file_targets_to_page4(sample, averages)

        if filed_count == 0:
            QMessageBox.warning(
                self,
                "No Matching Page 4 Rows",
                f"No H, L, or K entries on Page 4 match sample name '{sample}'.\n\n"
                "Blank H/L/K values and '*' markers are skipped."
            )
            return

        self._filed = True
        self.sample_name.setEnabled(True)
        self.n_spin.setEnabled(True)
        self.index_edit.setEnabled(True)
        self._update_table()

        self.status_label.setText(
            f"File Completed for sample {sample}. Updated {filed_count} target cells. "
            "Select the next sample, or measure this one again to replace the values."
        )
        QMessageBox.information(
            self,
            "File Completed",
            f"Target values filed successfully.\n\n"
            f"Sample: {sample}\n"
            f"Cells updated: {filed_count}"
        )

    def _file_targets_to_page4(self, sample: str, averages: dict) -> int:
        """
        File current sample averages into Page 4.

        Match rule:
        averages is keyed by AR number.

        - If row H equals sample -> update H Target
        - If row L equals sample -> update L Target
        - If row K equals sample -> update K Target

        Skip rule:
        - Blank H/L/K entries are skipped.
        - "*" entries are skipped.
        """
        session = get_session()
        updated = 0

        try:
            group = session.get(AnalyticalGroup, self.group_id)

            if not group:
                return 0

            page4 = group.page_04_drift

            if not isinstance(page4, dict) or not isinstance(page4.get("rows"), list):
                QMessageBox.warning(
                    self,
                    "Page 4 Missing",
                    "Page 4 data is not available. Please complete Page 4 first."
                )
                return 0

            rows = page4["rows"]

            updated = file_target_values_by_ar(rows, sample, averages)

            group.page_04_drift = page4
            session.commit()

            return updated

        finally:
            session.close()

    # =========================================================================
    # Print
    # =========================================================================

    def _on_print(self):
        printer = QPrinter(QPrinter.PrinterMode.HighResolution)
        printer.setPageOrientation(QPageLayout.Orientation.Landscape)

        preview = QPrintPreviewDialog(printer, self)
        preview.paintRequested.connect(self._render_print_page)
        preview.exec()

    def _render_print_page(self, printer):
        doc = QTextDocument()
        html = self._generate_html_report()
        doc.setHtml(html)
        doc.print(printer)

    def _generate_html_report(self) -> str:
        title = f"SpectraSoft Job 8 Target Report - {self.group_name}"
        timestamp = QDate.currentDate().toString("dd-MM-yyyy")
        sample = self._current_sample_name() or "Unknown"

        # Manual 9.6 step 7: elements that are not registered for this sample
        # are printed as well, so the report covers every channel.
        headers, data_rows = self._table_data(self.channels)
        rows = [
            "<tr>" + "".join(f"<td>{val}</td>" for val in cells) + "</tr>"
            for cells in data_rows
        ]
        header_html = "".join(f"<th>{text}</th>" for text in headers)
        index_text = self.index_edit.text().strip() or "-"

        table_html = f"""
        <table border="1" cellpadding="5" cellspacing="0">
            <thead>
                <tr>{header_html}</tr>
            </thead>
            <tbody>
                {''.join(rows)}
            </tbody>
        </table>
        """

        return f"""
        <html>
        <head>
            <style>
                body {{ font-family: Arial, sans-serif; margin: 20px; }}
                h1 {{ color: #2c3e50; }}
                .meta {{ margin-bottom: 20px; }}
                .meta td {{ padding: 2px 10px; }}
                table {{ border-collapse: collapse; width: 100%; font-size: 10pt; }}
                th {{ background-color: #34495e; color: white; padding: 6px 8px; }}
                td {{ padding: 4px 8px; }}
            </style>
        </head>
        <body>
            <h1>{title}</h1>

            <table class="meta">
                <tr>
                    <td><b>Sample:</b> {sample}</td>
                    <td><b>Date:</b> {timestamp}</td>
                </tr>
                <tr>
                    <td><b>Job:</b> 8 / INT.2 for Target</td>
                    <td><b>Burns:</b> {len(self.results)}</td>
                </tr>
                <tr>
                    <td><b>Index:</b> {index_text}</td>
                    <td></td>
                </tr>
            </table>

            {table_html}

            <p style="margin-top:20px;font-size:9pt;color:#666;">
                Generated by SpectraSoft
            </p>
        </body>
        </html>
        """

    # =========================================================================
    # Export
    # =========================================================================

    def _on_export(self):
        if not self.results:
            QMessageBox.warning(self, "No Data", "No burns to export.")
            return

        path, _ = QFileDialog.getSaveFileName(
            self,
            "Export Target Results",
            "job8_target_results.csv",
            "CSV Files (*.csv)"
        )

        if not path:
            return

        try:
            with open(path, "w", newline="") as f:
                writer = csv.writer(f)

                headers, data_rows = self._table_data(self.channels)

                writer.writerow(headers)

                for cells in data_rows:
                    writer.writerow(cells)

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
