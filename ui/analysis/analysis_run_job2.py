"""
SpectraSoft — Job 2: 1-Point Recalibration

This page performs 1-point recalibration using Page 4 K sample mappings.

Workflow (manual 9.5):
1. User selects a Page 4 K sample name (and, if wanted, an Index).
2. User presses Start once per burn; N burns are collected (N is set on this
   page, standing in for the manual's Mode O).
3. After the Nth burn the average is stored and "Set next Sample" is shown.
4. Repeat for every K sample registered on Page 4.
5. User presses Cal / File (the manual's F3).
6. The software updates the Page 4 k value of every row whose K sample was
   measured, and shows k together with the current alpha and beta.
   Rows that cannot be calculated keep their previous k.

Formula:
    k = K_Target / (alpha * I_K + beta)

Where:
    I_K      = current measured AVE intensity for the selected K sample
    K_Target = stored K Target from Page 4
    alpha    = current Page 4 alpha
    beta     = current Page 4 beta

Important:
- Uses processed intensities from AnalysisWorker, not raw ADC.
- Blank K values are skipped.
- "*" K values are skipped.
- Existing alpha and beta values are preserved.
- Results are keyed by AR number, so channels sharing a NAME stay apart.
"""

from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel,
    QPushButton, QFrame, QMessageBox,
    QProgressBar, QTableWidget, QTableWidgetItem,
    QAbstractItemView, QFileDialog, QComboBox, QSpinBox, QLineEdit
)
from PyQt6.QtCore import Qt, QTimer, QDate
from PyQt6.QtGui import QTextDocument, QPageLayout
from PyQt6.QtPrintSupport import QPrinter, QPrintPreviewDialog

from core.analysis.analysis_worker import AnalysisWorker
from core.analysis.channel_identity import channel_labels
from core.analysis.drift_service import (
    ONE_POINT_SKIP_REASONS,
    recalibrate_one_point,
    rows_matching_sample,
)
from core.persistence.database import get_session
from sqlalchemy.orm.attributes import flag_modified
from core.persistence.models import AnalyticalGroup

import csv

# Manual 9.3: the number of analyses N can be set up to 21.
MAX_BURNS = 21
from ui.analysis.job_page_style import restyle_job_page


class Job2RecalPage(QWidget):
    """Job 2: 1-Point Recalibration page."""

    def __init__(self, main_window, group_id: int, group_name: str, job_type: str = "2"):
        super().__init__()

        self.main_window = main_window
        self.group_id = group_id
        self.group_name = group_name
        self.job_type = job_type

        self.worker = None
        self.results = []        # burns of the current sample: {AR number: intensity}
        self.sample_results = {}  # stored averages: {SAMPLE: {AR number: average}}
        self.channels = []
        self.required_samples = []

        self.an_count = 0
        self.tan_count = 0

        self.setAutoFillBackground(True)
        p = self.palette()
        p.setColor(self.backgroundRole(), Qt.GlobalColor.lightGray)
        self.setPalette(p)

        self._build_ui()
        self._setup_job_ui()
        self._load_elements()
        self._load_required_samples()
        self._populate_sample_dropdown()
        self._update_table()
        self._update_summary()
        restyle_job_page(self)
        if not self.required_samples:
            self.status_label.setText(
                "No K sample names are saved on Page 4 yet. Type them in the K "
                "column(s) on Page 4, press OK, then open this job again."
            )

    # =========================================================================
    # UI
    # =========================================================================

    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # ── Title Bar ─────────────────────────────────────────────────────
        title_bar = QWidget()
        title_bar.setFixedHeight(24)
        title_bar.setStyleSheet("background:#5c9bd5;")

        title_layout = QHBoxLayout(title_bar)
        title_layout.setContentsMargins(12, 0, 12, 0)

        self.title_label = QLabel(f"Job 2: 1-Point Recalibration - {self.group_name}")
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

        # ── Parameter Area ───────────────────────────────────────────────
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
            "Ready. Select a Page 4 K sample, then press Start. The average is stored after the Nth burn."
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

        # ── Summary Label ────────────────────────────────────────────────
        self.summary_label = QLabel("")
        self.summary_label.setFixedHeight(34)
        self.summary_label.setStyleSheet(
            "QLabel{"
            "background:#f0ece4;"
            "color:#333333;"
            "font:9pt Arial;"
            "border:1px solid #888888;"
            "padding:4px 6px;"
            "}"
        )
        outer_layout.addWidget(self.summary_label)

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

        # Manual 9.5 step 9: k (with the current alpha and beta) is shown after Cal.
        self.result_table = QTableWidget()
        self.result_table.setStyleSheet(self.table.styleSheet())
        self.result_table.verticalHeader().setVisible(False)
        self.result_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.result_table.verticalHeader().setDefaultSectionSize(27)
        self.result_table.setMaximumHeight(190)
        self.result_table.hide()
        outer_layout.addWidget(self.result_table)

        # ── Footer ───────────────────────────────────────────────────────
        footer = QWidget()
        footer.setAutoFillBackground(True)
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

        self.btn_cal = QPushButton("Cal / File")
        self.btn_cal.setStyleSheet(btn_style)
        self.btn_cal.clicked.connect(self._on_cal_file)

        self.btn_reset = QPushButton("Reset Current")
        self.btn_reset.setStyleSheet(btn_style)
        self.btn_reset.clicked.connect(self._on_reset_current)

        self.btn_reset_session = QPushButton("Reset Session")
        self.btn_reset_session.setStyleSheet(btn_style)
        self.btn_reset_session.clicked.connect(self._on_reset_session)

        self.btn_export = QPushButton("Export CSV")
        self.btn_export.setStyleSheet(btn_style)
        self.btn_export.clicked.connect(self._on_export)

        self.btn_print = QPushButton("Print")
        self.btn_print.setStyleSheet(btn_style)
        self.btn_print.clicked.connect(self._on_print)

        btn_layout.addWidget(self.btn_start)
        btn_layout.addWidget(self.btn_stop)
        btn_layout.addWidget(self.btn_cal)
        btn_layout.addWidget(self.btn_reset)
        btn_layout.addWidget(self.btn_reset_session)
        btn_layout.addWidget(self.btn_export)
        btn_layout.addWidget(self.btn_print)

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

        lbl = QLabel("K Sample:")
        lbl.setStyleSheet("color:black;font:9pt Arial;")
        row.addWidget(lbl)

        self.sample_name = QComboBox()
        self.sample_name.setFixedWidth(280)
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
        self.sample_name.currentIndexChanged.connect(self._on_sample_changed)
        row.addWidget(self.sample_name)

        row.addSpacing(12)
        n_label = QLabel("N:")
        n_label.setStyleSheet("color:black;font:9pt Arial;")
        row.addWidget(n_label)
        self.n_spin = QSpinBox()
        self.n_spin.setRange(1, MAX_BURNS)
        self.n_spin.setValue(1)
        self.n_spin.setToolTip("Number of burns to average for each sample")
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
    # Load Page 3 / Page 4 Data
    # =========================================================================

    def _load_elements(self):
        session = get_session()

        try:
            group = session.get(AnalyticalGroup, self.group_id)

            if group and group.page_03_channel:
                self.channels = channel_labels(group.page_03_channel)

        finally:
            session.close()

    def _load_required_samples(self):
        """
        Load unique K sample names from Page 4.

        Job 2 uses only K samples.
        Blank and "*" are ignored.
        """
        session = get_session()

        try:
            group = session.get(AnalyticalGroup, self.group_id)

            if not group or not group.page_04_drift:
                self.required_samples = []
                return

            page4 = group.page_04_drift

            if not isinstance(page4, dict):
                self.required_samples = []
                return

            rows = page4.get("rows", [])

            if not isinstance(rows, list):
                self.required_samples = []
                return

            samples = set()

            for row in rows:
                sample = str(row.get("k_sample", "")).strip().upper()

                if not sample:
                    continue

                if sample == "*":
                    continue

                samples.add(sample)

            self.required_samples = sorted(samples)

        finally:
            session.close()

    def _populate_sample_dropdown(self):
        self.sample_name.clear()
        self.sample_name.addItem("", "")

        for sample in self.required_samples:
            self.sample_name.addItem(sample, sample)

    def _current_sample_name(self) -> str:
        return str(self.sample_name.currentData() or "").strip().upper()

    # =========================================================================
    # Table / Averages
    # =========================================================================

    def _get_page4_rows(self) -> list:
        session = get_session()

        try:
            group = session.get(AnalyticalGroup, self.group_id)
            page4 = group.page_04_drift if group else None
            if isinstance(page4, dict) and isinstance(page4.get("rows"), list):
                return page4["rows"]
            return []

        finally:
            session.close()

    def _visible_channels(self) -> list:
        """Manual 9.5 step 6: only the elements that use the selected K sample."""
        wanted = set()
        rows = rows_matching_sample(
            self._get_page4_rows(),
            self._current_sample_name(),
            roles=("k_sample",),
        )
        for row in rows:
            try:
                wanted.add(int(str(row.get("ar_no", "")).strip()))
            except ValueError:
                continue
        return [ch for ch in self.channels if ch["ar_no"] in wanted]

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
                "No elements configured. Complete Page 3 before running Job 2."
            )
            return

        headers, rows = self._table_data(self._visible_channels())

        self.table.setRowCount(len(rows))
        self.table.setColumnCount(len(headers))
        self.table.setHorizontalHeaderLabels(headers)
        for col in range(len(headers)):
            self.table.setColumnWidth(col, 90)

        for row_index, cells in enumerate(rows):
            for col, text in enumerate(cells):
                item = QTableWidgetItem(text)
                item.setTextAlignment(
                    Qt.AlignmentFlag.AlignCenter if col == 0
                    else Qt.AlignmentFlag.AlignRight
                )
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

    def _update_summary(self):
        measured = sorted(self.sample_results.keys())
        missing = [s for s in self.required_samples if s not in self.sample_results]
        self.summary_label.setText(
            f"K samples from Page 4: "
            f"{', '.join(self.required_samples) if self.required_samples else 'None'}"
            f"   |   Measured: {', '.join(measured) if measured else 'None'}"
            f"   |   Missing: {', '.join(missing) if missing else 'None'}"
        )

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
                "Please complete Page 3 before running Job 2."
            )
            return

        sample = self._current_sample_name()

        if not sample:
            QMessageBox.warning(
                self,
                "Sample Required",
                "Please select a K sample from Page 4."
            )
            return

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
                "job_type": "2"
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
            self._store_current_sample()
        else:
            self.status_label.setText(
                f"Burn {len(self.results)} of {total} complete for sample {sample}. "
                "Move to a new spot and press Start."
            )

    def _store_current_sample(self):
        """Manual 9.5 step 7: after the Nth burn keep the average, ask for the next sample."""
        sample = self._current_sample_name()
        averages = self._calculate_averages()

        if not sample or not averages:
            return

        # Measuring a sample again replaces its earlier stored average.
        self.sample_results[sample] = averages

        self.sample_name.setEnabled(True)
        self.n_spin.setEnabled(True)
        self.index_edit.setEnabled(True)
        self._update_summary()

        missing = [s for s in self.required_samples if s not in self.sample_results]
        if missing:
            self.status_label.setText(
                f"Sample {sample} stored. Set next Sample: {', '.join(missing)}."
            )
        else:
            self.status_label.setText(
                f"Sample {sample} stored. All K samples measured - press Cal / File."
            )

    def _on_sample_changed(self, _index):
        """A different sample starts a fresh set of burns."""
        if self.worker and self.worker.isRunning():
            return
        self.results = []
        self.st_counter.setText("Burn: \u2014")
        self._update_table()

    def _on_error(self, error_msg: str):
        QMessageBox.critical(self, "Analysis Error", error_msg)

        self.status_label.setText(f"Error: {error_msg}")
        self.btn_start.setEnabled(True)
        self.btn_stop.setEnabled(False)
        self.sample_name.setEnabled(True)
        self.n_spin.setEnabled(True)
        self.index_edit.setEnabled(True)
        self.progress_bar.setValue(0)

    def _on_finished(self):
        self.worker = None

        self.btn_start.setEnabled(True)
        self.btn_stop.setEnabled(False)

        if self.status_label.text() == "Stopping...":
            self.status_label.setText("Stopped")

    def _on_reset_current(self):
        if self.results:
            reply = QMessageBox.question(
                self,
                "Reset Current Sample",
                "Clear burns for the currently selected K sample?",
                QMessageBox.StandardButton.Yes |
                QMessageBox.StandardButton.No
            )

            if reply != QMessageBox.StandardButton.Yes:
                return

        self.results = []
        self.st_counter.setText("Burn: \u2014")
        self.sample_name.setEnabled(True)
        self.n_spin.setEnabled(True)
        self.index_edit.setEnabled(True)
        self._update_table()
        self.status_label.setText("Current K sample reset.")

    def _on_reset_session(self):
        reply = QMessageBox.question(
            self,
            "Reset Session",
            "Clear all stored K sample measurements in this Job 2 session?",
            QMessageBox.StandardButton.Yes |
            QMessageBox.StandardButton.No
        )

        if reply != QMessageBox.StandardButton.Yes:
            return

        self.results = []
        self.sample_results = {}
        self.result_table.hide()
        self.st_counter.setText("Burn: \u2014")
        self.sample_name.setEnabled(True)
        self.n_spin.setEnabled(True)
        self.index_edit.setEnabled(True)
        self._update_table()
        self._update_summary()
        self.status_label.setText("Session reset.")

    # =========================================================================
    # Cal / File
    # =========================================================================

    def _on_cal_file(self):
        if not self.sample_results:
            QMessageBox.warning(
                self,
                "No Stored Samples",
                "No sample averages are stored. Measure the K samples first."
            )
            return

        summary = self._calculate_and_file_k()
        updated = summary["updated"]

        self._show_k_results(summary["details"])

        # Rows with no K sample registered (for example the internal standard)
        # are normal, so they are not listed as problems.
        problems = {
            reason: count for reason, count in summary["skipped"].items()
            if reason != "not_registered"
        }
        problem_text = "\n".join(
            f"  {count} row(s): {ONE_POINT_SKIP_REASONS[reason]}"
            for reason, count in problems.items()
        )

        if updated == 0:
            QMessageBox.warning(
                self,
                "No Rows Updated",
                "No Page 4 row could be calculated."
                + (f"\n\n{problem_text}" if problem_text else "")
            )
            return

        QMessageBox.information(
            self,
            "1-Point Recalibration Completed",
            f"1-point recalibration completed.\n\n"
            f"Rows updated: {updated} (k filed; alpha and beta unchanged)"
            + (f"\n\nNot calculated (previous k kept):\n{problem_text}"
               if problem_text else "")
        )

        self.status_label.setText(
            f"Cal / File completed. Updated k for {updated} rows."
        )

    def _show_k_results(self, details: list):
        """Manual 9.5 step 9: show k with the current alpha and beta on screen."""
        headers = ["AR-No.", "Element", "K", "I(K)", "alpha", "beta", "k", "Result"]
        self.result_table.setColumnCount(len(headers))
        self.result_table.setHorizontalHeaderLabels(headers)
        shown = [d for d in details if d["status"] != "not_registered"]
        self.result_table.setRowCount(len(shown))

        def number(value, places):
            return "" if value is None else f"{value:.{places}f}"

        for row_index, detail in enumerate(shown):
            cells = [
                str(detail["ar_no"] or ""),
                detail["name"],
                detail["k_sample"],
                number(detail["i_k"], 5),
                number(detail["alpha"], 4),
                number(detail["beta"], 5),
                number(detail["k"], 4),
                "OK" if detail["status"] == "ok"
                else ONE_POINT_SKIP_REASONS.get(detail["status"], detail["status"]),
            ]
            for col, text in enumerate(cells):
                item = QTableWidgetItem(text)
                item.setTextAlignment(
                    Qt.AlignmentFlag.AlignCenter if col < 3
                    else Qt.AlignmentFlag.AlignRight
                )
                self.result_table.setItem(row_index, col, item)

        self.result_table.resizeColumnsToContents()
        self.result_table.setVisible(bool(shown))

    def _calculate_and_file_k(self) -> dict:
        """Calculate k for the stored K samples and file it into Page 4."""
        session = get_session()

        try:
            group = session.get(AnalyticalGroup, self.group_id)
            page4 = group.page_04_drift if group else None

            if not isinstance(page4, dict) or not isinstance(page4.get("rows"), list):
                return {"updated": 0, "skipped": {}, "details": []}

            summary = recalibrate_one_point(page4["rows"], self.sample_results)

            group.page_04_drift = page4
            # The rows were changed in place, which SQLAlchemy cannot see by itself.
            flag_modified(group, "page_04_drift")
            session.commit()

            return summary

        finally:
            session.close()

    # =========================================================================
    # Export / Print
    # =========================================================================

    def _on_export(self):
        if not self.results and not self.sample_results:
            QMessageBox.warning(self, "No Data", "No data to export.")
            return

        path, _ = QFileDialog.getSaveFileName(
            self,
            "Export Job 2 Results",
            "job2_recalibration_results.csv",
            "CSV Files (*.csv)"
        )

        if not path:
            return

        try:
            with open(path, "w", newline="") as f:
                writer = csv.writer(f)

                writer.writerow(["Stored Sample Measurements"])
                writer.writerow(["Sample"] + [ch["label"] for ch in self.channels])

                for sample, values in self.sample_results.items():
                    row = [sample]

                    for channel in self.channels:
                        val = values.get(channel["ar_no"], "")
                        row.append(f"{float(val):.5f}" if val != "" else "")

                    writer.writerow(row)

                writer.writerow([])
                writer.writerow(["Current Sample Table"])

                headers, data_rows = self._table_data(self._visible_channels())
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
        timestamp = QDate.currentDate().toString("dd-MM-yyyy")
        sample = self._current_sample_name() or "Unknown"

        # Manual 9.5 step 7: values of elements not registered for this sample
        # are printed as well, so the report covers every channel.
        header_texts, data_rows = self._table_data(self.channels)
        rows = [
            "<tr>" + "".join(f"<td>{val}</td>" for val in cells) + "</tr>"
            for cells in data_rows
        ]
        headers = "".join(f"<th>{text}</th>" for text in header_texts)
        index_text = self.index_edit.text().strip() or "-"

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
            <h1>SpectraSoft Job 2 Recalibration Report - {self.group_name}</h1>
            <p><b>Date:</b> {timestamp}</p>
            <p><b>K Sample:</b> {sample} &nbsp;&nbsp; <b>Index:</b> {index_text}</p>
            <p><b>Burns:</b> {len(self.results)}</p>

            <table>
                <tr>{headers}</tr>
                {''.join(rows)}
            </table>
        </body>
        </html>
        """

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
