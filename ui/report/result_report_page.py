"""Reports of the filed Job X and Job Y results (manual chapter 10)."""

from __future__ import annotations

from datetime import datetime
from html import escape

from PyQt6.QtCore import QUrl, Qt
from PyQt6.QtGui import QColor, QPageLayout, QTextDocument
from PyQt6.QtPrintSupport import QPrintPreviewDialog, QPrinter
from PyQt6.QtWidgets import (
    QAbstractItemView, QComboBox, QFileDialog, QFrame, QGridLayout, QHBoxLayout,
    QHeaderView, QLabel, QLineEdit, QMessageBox, QPushButton, QTableWidget,
    QTableWidgetItem, QVBoxLayout, QWidget,
)

from core.analysis.report_service import (
    CORRECTION_NOTE,
    ReportFilters,
    analytical_frequency,
    build_histogram,
    content_texts,
    daily_report,
    element_names,
    export_results_csv,
    filter_results,
    finite_number,
    local_time,
    product_name,
    stability_report,
    x_r_report,
)
from core.persistence.database import get_session
from core.persistence.models import ProductSpecification
from core.persistence.result_repository import list_analysis_results
from ui.analysis.job_page_style import INFO_STYLE, INPUT_STYLE, SECONDARY_BUTTON, style_table
from ui.report.report_charts import HistogramChart, TrendChart
from ui.theme import COLORS

DAILY_MODES = {
    "Daily by group": "group",
    "Daily by product": "product",
    "Daily by sample": "sample",
}
ELEMENT_MODES = ("Long-term X-R", "Stability", "Histogram")
MARKED = QColor(COLORS["red"])


def _time_text(result) -> str:
    when = local_time(result)
    return when.strftime("%Y-%m-%d %H:%M") if when else ""


def _number(value) -> str:
    return "-" if value is None else f"{value:.6g}"


class ResultReportPage(QWidget):
    def __init__(self, main_window, group_id: int, group_name: str):
        super().__init__()
        self.main_window = main_window
        self.group_id = group_id
        self.group_name = group_name
        self._rows = []
        self._shown = []  # the result behind each table row, or None
        self._specs = {}
        self._build_ui()
        self._load()

    # =========================================================================
    # UI
    # =========================================================================

    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        title = QLabel(f"Reports - {self.group_name}")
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

        card = QFrame()
        card.setObjectName("filterCard")
        card.setStyleSheet(
            f"#filterCard{{background:{COLORS['surface']};border:1px solid {COLORS['border']};"
            f"border-radius:8px;}}QLabel{{color:{COLORS['muted']};font-weight:700;"
            "background:transparent;}" + INPUT_STYLE
        )
        grid = QGridLayout(card)
        grid.setContentsMargins(14, 10, 14, 10)
        self.mode_combo = QComboBox()
        self.mode_combo.addItems([
            *DAILY_MODES, "Long-term X-R", "Analytical frequency", "Stability", "Histogram",
        ])
        self.element_combo = QComboBox()
        self.job_combo = QComboBox()
        self.job_combo.addItems(["All", "X", "Y"])
        self.product_combo = QComboBox()
        self.product_combo.addItem("All", "")
        self.sample_edit = QLineEdit()
        self.sample_edit.setPlaceholderText("part of the name, or A??? = starts with A")
        self.start_date_edit = QLineEdit()
        self.end_date_edit = QLineEdit()
        for edit in (self.start_date_edit, self.end_date_edit):
            edit.setPlaceholderText("YYYY-MM-DD")
        self.start_date_edit.setToolTip(
            "A day runs from 7:00 to 7:00 the next morning. A From date alone means that one day."
        )
        self.lower_limit_edit = QLineEdit()
        self.upper_limit_edit = QLineEdit()
        for edit in (self.lower_limit_edit, self.upper_limit_edit):
            edit.setToolTip("Used when no product is chosen; a product brings its own limits.")
        fields = (
            ("Report", self.mode_combo), ("Element", self.element_combo),
            ("Job", self.job_combo), ("Product", self.product_combo),
            ("Sample", self.sample_edit), ("From", self.start_date_edit),
            ("To", self.end_date_edit),
            ("Lower limit", self.lower_limit_edit), ("Upper limit", self.upper_limit_edit),
        )
        for index, (text, widget) in enumerate(fields):
            row, column = divmod(index, 3)
            widget.setFixedHeight(30)
            grid.addWidget(QLabel(text), row, column * 2)
            grid.addWidget(widget, row, column * 2 + 1)
            grid.setColumnStretch(column * 2 + 1, 1)
        for combo in (self.mode_combo, self.element_combo, self.job_combo, self.product_combo):
            combo.currentIndexChanged.connect(self._load)
        for edit in (self.sample_edit, self.start_date_edit, self.end_date_edit,
                     self.lower_limit_edit, self.upper_limit_edit):
            edit.returnPressed.connect(self._load)
        layout.addWidget(card)

        actions = QHBoxLayout()
        self.refresh_button = QPushButton("Refresh")
        self.export_button = QPushButton("Export CSV")
        self.print_button = QPushButton("Print preview")
        for button, slot in (
            (self.refresh_button, self._load),
            (self.export_button, self._export_csv),
            (self.print_button, self._on_print_preview),
        ):
            button.setProperty("keepStyle", True)
            button.setStyleSheet(SECONDARY_BUTTON)
            button.setFixedHeight(32)
            button.clicked.connect(slot)
            actions.addWidget(button)
        self.modification_note = QLabel(CORRECTION_NOTE)
        self.modification_note.setStyleSheet(f"color:{COLORS['muted']};")
        actions.addWidget(self.modification_note)
        actions.addStretch()
        layout.addLayout(actions)

        self.summary_label = QLabel()
        self.summary_label.setWordWrap(True)
        self.summary_label.setStyleSheet(INFO_STYLE)
        layout.addWidget(self.summary_label)

        self.histogram_chart = HistogramChart()
        self.trend_chart = TrendChart()
        for chart in (self.histogram_chart, self.trend_chart):
            chart.hide()
            layout.addWidget(chart, stretch=2)

        self.table = QTableWidget()
        style_table(self.table)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.itemSelectionChanged.connect(self._show_selected_detail)
        layout.addWidget(self.table, stretch=1)

        self.detail_label = QLabel()
        self.detail_label.setWordWrap(True)
        self.detail_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(self.detail_label)

    # =========================================================================
    # Input
    # =========================================================================

    @staticmethod
    def _parse_date(text: str, name: str):
        text = text.strip()
        if not text:
            return None
        for pattern in ("%Y-%m-%d", "%m/%d/%Y"):
            try:
                return datetime.strptime(text, pattern).date()
            except ValueError:
                pass
        raise ValueError(f"{name}: '{text}' is not a date. Use YYYY-MM-DD.")

    def _limits(self):
        """(lower, upper) of the chosen product (manual 10.6, note 7), else as typed."""
        product = self.product_combo.currentData()
        if product in self._specs:
            return self._specs[product].get(self.element_combo.currentText().upper(), (None, None))
        limits = []
        for name, edit in (("Lower", self.lower_limit_edit), ("Upper", self.upper_limit_edit)):
            text = edit.text().strip()
            number = finite_number(text) if text else None
            if text and number is None:
                raise ValueError(f"{name} limit: '{text}' is not a number.")
            limits.append(number)
        if None not in limits and limits[0] >= limits[1]:
            raise ValueError("The lower limit must be below the upper limit.")
        return tuple(limits)

    def _load(self):
        session = get_session()
        try:
            everything = list_analysis_results(session, self.group_id)
            self._specs = {}
            for spec in session.query(ProductSpecification).filter_by(
                analytical_group_id=self.group_id
            ):
                self._specs.setdefault(spec.product_name, {})[spec.element_key.upper()] = (
                    spec.lower_limit, spec.upper_limit
                )
        finally:
            session.close()
        products = sorted(set(self._specs) | {product_name(r) for r in everything} - {""})
        self._refill(self.product_combo, [("All", ""), *((name, name) for name in products)])

        problem = ""
        try:
            self._rows = filter_results(everything, ReportFilters(
                start=self._parse_date(self.start_date_edit.text(), "From"),
                end=self._parse_date(self.end_date_edit.text(), "To"),
                sample_name=self.sample_edit.text(),
                job="" if self.job_combo.currentText() == "All" else self.job_combo.currentText(),
                product_name=self.product_combo.currentData() or "",
            ))
            self._refill(
                self.element_combo, [(name, name) for name in element_names(everything)]
            )
            limits = self._limits() if self.mode_combo.currentText() in ELEMENT_MODES else None
        except ValueError as error:
            self._rows, limits, problem = [], None, str(error)
        self._render(limits, problem)

    @staticmethod
    def _refill(combo, items):
        chosen = combo.currentData()
        combo.blockSignals(True)
        combo.clear()
        for text, data in items:
            combo.addItem(text, data)
        combo.setCurrentIndex(max(0, combo.findData(chosen)))
        combo.blockSignals(False)

    # =========================================================================
    # Reports
    # =========================================================================

    def _render(self, limits, problem=""):
        mode = self.mode_combo.currentText()
        self.histogram_chart.hide()
        self.trend_chart.hide()
        self.element_combo.setEnabled(mode in ELEMENT_MODES)
        own_limits = self.product_combo.currentData() in self._specs
        for edit in (self.lower_limit_edit, self.upper_limit_edit):
            edit.setEnabled(mode in ELEMENT_MODES and not own_limits)
        for button in (self.export_button, self.print_button):
            button.setEnabled(bool(self._rows))
        if not self._rows:
            self._set_table([], [], [])
            self.summary_label.setText(problem or "No data in the period.")
        elif mode in DAILY_MODES:
            self._render_daily(DAILY_MODES[mode])
        elif mode == "Analytical frequency":
            self._render_frequency()
        elif mode == "Histogram":
            self._render_histogram(self.element_combo.currentText(), *limits)
        else:
            self._render_trend(mode, self.element_combo.currentText(), *limits)
        self._show_selected_detail()

    def _set_table(self, headers, rows, results):
        self._shown = results
        self.table.clearSelection()
        self.table.setCurrentCell(-1, -1)
        self.table.setColumnCount(len(headers))
        self.table.setHorizontalHeaderLabels(headers)
        self.table.setRowCount(len(rows))
        for row, values in enumerate(rows):
            for column, value in enumerate(values):
                self.table.setItem(row, column, QTableWidgetItem(str(value)))
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(
            QHeaderView.ResizeMode.Stretch if len(headers) <= 6
            else QHeaderView.ResizeMode.ResizeToContents
        )

    def _render_daily(self, grouping):
        """All data of the period, one line per result (manual 10.1)."""
        groups = daily_report(self._rows, grouping)
        results = [result for group in groups for result in group["results"]]
        elements = element_names(results)
        rows = []
        for result in results:
            texts = content_texts(result)
            rows.append([
                _time_text(result), result.job, result.sample_name, product_name(result) or "-",
                *(texts.get(name, "") for name in elements),
            ])
        self._set_table(["Date", "Job", "Sample", "Product", *elements], rows, results)
        for row in range(len(rows)):
            for column in range(4, self.table.columnCount()):
                item = self.table.item(row, column)
                if item.text() == "Tr" or " " in item.text():
                    item.setForeground(MARKED)
        word = {"group": "day", "product": "product", "sample": "sample"}[grouping]
        counts = ", ".join(f"{group['key']}: {group['count']}" for group in groups[:8])
        more = f", and {len(groups) - 8} more" if len(groups) > 8 else ""
        self.summary_label.setText(
            f"{len(results)} filed results. Per {word} - {counts}{more}"
        )

    def _render_frequency(self):
        report = analytical_frequency(self._rows)
        rows = [
            (kind, name, count)
            for kind, key in (("Day", "by_day"), ("Job", "by_job"),
                              ("Product", "by_product"), ("Sample", "by_sample"))
            for name, count in report[key].items()
        ]
        self._set_table(["Per", "Name", "Analyses"], rows, [None] * len(rows))
        self.summary_label.setText(
            f"{report['total']} analyses, {report['burn_count']} burns in the period."
        )

    def _render_trend(self, mode, element, lower, upper):
        """X-R and stability: one point per result, with the spread of its burns."""
        if mode == "Stability":
            report, key, title = stability_report(self._rows, element), "value", "Content"
        else:
            report, key, title = x_r_report(self._rows, element), "xbar", "X-bar (average of burns)"
        points = [point for point in report["points"] if point[key] is not None]
        self._set_table(
            ["Date", "Sample", "Job", "Burns", title, "R"],
            [(_time_text(p["result"]), p["sample_name"], p["result"].job, p["count"],
              _number(p[key]), _number(p["range"])) for p in points],
            [p["result"] for p in points],
        )
        if len(points) < 2:
            self.summary_label.setText(f"{element}: at least two results are needed for a chart.")
            return
        values = [p[key] for p in points]
        extremes = []
        for name, pick in (("max", max), ("min", min)):
            point = pick(points, key=lambda p: p[key])
            extremes.append(f"{name} {_number(point[key])} ({_time_text(point['result'])})")
        text = (f"{element}: {len(points)} results, average "
                f"{_number(sum(values) / len(values))}, {', '.join(extremes)}")
        ranges = [p["range"] for p in points if p["range"] is not None]
        if ranges:
            text += (f". R: average {_number(sum(ranges) / len(ranges))}, "
                     f"max {_number(max(ranges))}, min {_number(min(ranges))}")
        self.summary_label.setText(text)
        self.trend_chart.set_series(
            f"{element}: {title}", values, [p["range"] for p in points],
            [f"{_time_text(p['result'])} {p['sample_name']}" for p in points],
            [("Upper", upper, "red"), ("Lower", lower, "red")],
        )
        self.trend_chart.show()

    def _render_histogram(self, element, lower, upper):
        values = [
            number for result in self._rows
            if (number := finite_number((result.final_concentrations or {}).get(element)))
            is not None
        ]
        both = lower is not None and upper is not None
        histogram = build_histogram(values, *((lower, upper) if both else (None, None)))
        summary = histogram["summary"]
        average, deviation = summary["average"], summary["stddev"]
        rows = [
            ("Number of data", summary["count"]), ("Average", _number(average)),
            ("Range", _number(summary["range"])), ("Standard deviation", _number(deviation)),
            ("Cp", _number(summary["cp"])), ("Cpk", _number(summary["cpk"])),
            ("Above upper limit", "-" if upper is None else sum(v > upper for v in values)),
            ("Below lower limit", "-" if lower is None else sum(v < lower for v in values)),
        ]
        self._set_table(["Statistic", element], rows, [None] * len(rows))
        if not values:
            self.summary_label.setText(f"No {element} data in the period.")
            return
        lines = [("Upper", upper, "red"), ("Lower", lower, "red"),
                 ("Average", average, "chart_green")]
        if deviation:
            lines += [("-2\u03c3", average - 2 * deviation, "chart_amber"),
                      ("+2\u03c3", average + 2 * deviation, "chart_amber")]
        self.histogram_chart.set_histogram(histogram, lines)
        self.histogram_chart.show()
        note = "" if both else " Cp and Cpk need a lower and an upper limit."
        self.summary_label.setText(f"{element}: {len(values)} results.{note}")

    def _show_selected_detail(self):
        row = self.table.currentRow()
        result = self._shown[row] if 0 <= row < len(self._shown) else None
        self.detail_label.setVisible(any(self._shown))
        if result is None:
            self.detail_label.setText("Select a row to see its burns.")
            return
        texts = content_texts(result)
        lines = [f"<b>{escape(result.sample_name)}</b>, Job {escape(result.job)}, "
                 f"{_time_text(result)}"]
        for element in texts:
            burns = [
                _number(finite_number(burn.get(element)))
                for burn in result.burns or [] if isinstance(burn, dict)
            ]
            lines.append(f"{escape(element)}: burns {', '.join(burns)} "
                         f"\u2192 <b>{escape(texts[element])}</b>")
        self.detail_label.setText(" &nbsp;|&nbsp; ".join(lines))

    # =========================================================================
    # Export and print
    # =========================================================================

    def _export_csv(self):
        path, _ = QFileDialog.getSaveFileName(
            self, "Export filed results", "filed_results.csv", "CSV files (*.csv)"
        )
        if not path:
            return
        try:
            with open(path, "w", encoding="utf-8-sig", newline="") as handle:
                handle.write(export_results_csv(self._rows, include_details=True))
        except OSError as error:
            QMessageBox.warning(self, "Export failed", str(error))
            return
        self.summary_label.setText(f"Exported {len(self._rows)} results to {path}")

    def _on_print_preview(self):
        printer = QPrinter(QPrinter.PrinterMode.HighResolution)
        printer.setPageOrientation(QPageLayout.Orientation.Landscape)
        preview = QPrintPreviewDialog(printer, self)
        preview.paintRequested.connect(lambda target: self._print_document().print(target))
        preview.exec()

    def _print_document(self) -> QTextDocument:
        """The report as shown: summary, chart and every table row."""
        document = QTextDocument()
        document.setDefaultStyleSheet(
            "body{font-family:Arial;font-size:9pt;color:black;}"
            "th{background-color:#e4e9f0;}td,th{padding:3px 6px;}"
        )
        chart = next(
            (c for c in (self.histogram_chart, self.trend_chart) if not c.isHidden()), None
        )
        picture = ""
        if chart is not None:
            image = chart.grab()
            document.addResource(
                QTextDocument.ResourceType.ImageResource.value, QUrl("chart"), image
            )
            picture = '<p><img src="chart" width="640"></p>'
        columns = range(self.table.columnCount())
        head = "".join(
            f"<th>{escape(self.table.horizontalHeaderItem(c).text())}</th>" for c in columns
        )
        body = "".join(
            "<tr>" + "".join(
                f"<td>{escape(self.table.item(row, c).text())}</td>" for c in columns
            ) + "</tr>"
            for row in range(self.table.rowCount())
        )
        document.setHtml(
            f"<body><h2>{escape(self.mode_combo.currentText())} - {escape(self.group_name)}</h2>"
            f"<p>Printed {datetime.now():%Y-%m-%d %H:%M}</p>"
            f"<p>{escape(self.summary_label.text())}</p>{picture}"
            f'<table border="1" cellspacing="0"><thead><tr>{head}</tr></thead>{body}</table></body>'
        )
        return document
