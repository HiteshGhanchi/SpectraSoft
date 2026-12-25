"""
SpectraSoft — Chemical Standards Page (manual 7.1)

Registers the certified chemical contents of the working-curve standards. The
Regression page pairs them, by sample name, with the intensities of Job 7.

Table: one row per Page 3 channel (AR-No. | ITG | ELE | NAME, as in every job)
and one column per standard, in the order they were registered. The first row
holds the sample names.

Rules:
- Sample names are uppercase, unique and at most 10 characters.
- A blank content is not used by Regression; 0 is a real content.
- A content may exceed 100 only as a "100% corrected content" (manual 5.1 step 13), so
  the page asks before saving it.
- Name, contents and Job 7 intensities are one record (manual 7.1 Note 3): a
  rename keeps the intensities, a delete removes them.
- Two channels with one NAME (channel skip) measure one content: typing the
  first fills the second, which can still be changed.

Saved to the working_standards tables, and as JSON (in registration order) to
    AnalyticalGroup.page_05_chemical_standards
"""

import csv
import math
from decimal import Decimal

from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel,
    QPushButton, QFrame, QMessageBox, QTableWidget,
    QTableWidgetItem, QAbstractItemView, QHeaderView,
    QFileDialog
)
from PyQt6.QtCore import Qt
from sqlalchemy.exc import SQLAlchemyError

from core.analysis.channel_identity import channel_keys
from core.analysis.job_channels import (
    CHANNEL_COLUMNS,
    channel_cells,
    job_channel_rows,
    load_master_names,
)
from core.persistence.database import get_session
from core.persistence.models import AnalyticalGroup
from core.persistence.working_curve_repository import list_standards, sync_standards

MAX_NAME_LENGTH = 10


def content_text(value) -> str:
    """At least 5 decimals, and more when needed so that nothing is rounded."""
    number = float(value)
    text = f"{number:.5f}"
    return text if float(text) == number else format(Decimal(repr(number)), "f")


def parse_content(text: str) -> float:
    """A certified content in percent; ValueError when it cannot be one."""
    number = float(text)
    if not math.isfinite(number) or number < 0:
        raise ValueError(text)
    return number


class ChemicalStandardsPage(QWidget):
    """
    Chemical standards registration page.

    This is a Regression / Working Curve setup page.
    It does not operate hardware.
    """

    NAME_ROW = 0

    # Data kept in the items of the table.
    REGISTERED_ROLE = Qt.ItemDataRole.UserRole        # name row: name in the database
    HIDDEN_ROLE = Qt.ItemDataRole.UserRole + 1        # name row: contents without a row
    LAST_ROLE = Qt.ItemDataRole.UserRole + 2          # content: text before the edit

    def __init__(self, main_window, group_id: int, group_name: str):
        super().__init__()

        self.main_window = main_window
        self.group_id = group_id
        self.group_name = group_name

        self.channels = []
        self._updating_table = False

        self.setAutoFillBackground(True)
        p = self.palette()
        p.setColor(self.backgroundRole(), Qt.GlobalColor.lightGray)
        self.setPalette(p)

        self._load_channels()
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
        bar = QLabel(f"Chemical Standards - {self.group_name}")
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
        title = QLabel("CHEMICAL STANDARD VALUES")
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

        # ── Info Label ───────────────────────────────────────────────────
        self.info_label = QLabel(
            "One column per standard sample: type its name (up to 10 characters) in the "
            "first row and its certified contents (%) below. Leave a content blank if it "
            "is not certified."
        )
        self.info_label.setWordWrap(True)
        self.info_label.setStyleSheet(
            "QLabel{"
            "background:#f0ece4;"
            "color:#555555;"
            "font:9pt Arial;"
            "border:1px solid #888888;"
            "padding:4px 6px;"
            "}"
        )
        outer_layout.addWidget(self.info_label)

        # ── Table ────────────────────────────────────────────────────────
        table_style = (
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

        rows = 1 + len(self.channels)

        # The channel columns stay in place while the standards scroll sideways.
        self.channel_table = QTableWidget(rows, len(CHANNEL_COLUMNS))
        self.channel_table.setHorizontalHeaderLabels(CHANNEL_COLUMNS)
        self.channel_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.channel_table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.channel_table.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.channel_table.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        self.table = QTableWidget(rows, 0)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectItems)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(
            QAbstractItemView.EditTrigger.DoubleClicked |
            QAbstractItemView.EditTrigger.SelectedClicked |
            QAbstractItemView.EditTrigger.AnyKeyPressed |
            QAbstractItemView.EditTrigger.EditKeyPressed
        )

        for table in (self.channel_table, self.table):
            table.setStyleSheet(table_style)
            table.verticalHeader().setVisible(False)
            table.verticalHeader().setDefaultSectionSize(27)
            table.verticalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Fixed)
            table.horizontalHeader().setSectionsClickable(False)
            table.horizontalHeader().setHighlightSections(False)
            table.horizontalHeader().setFixedHeight(28)
            table.horizontalHeader().setDefaultSectionSize(110)
            # Both always reserve the scroll bar, so the rows stay level.
            table.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOn)
            table.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)

        self._fill_channel_table()

        self.table.verticalScrollBar().valueChanged.connect(
            self.channel_table.verticalScrollBar().setValue
        )
        self.channel_table.verticalScrollBar().valueChanged.connect(
            self.table.verticalScrollBar().setValue
        )
        self.table.itemChanged.connect(self._on_item_changed)

        tables = QHBoxLayout()
        tables.setSpacing(0)
        tables.addWidget(self.channel_table)
        tables.addWidget(self.table, stretch=1)
        outer_layout.addLayout(tables, stretch=1)

        # ── Control Buttons ──────────────────────────────────────────────
        ctrl_layout = QHBoxLayout()
        ctrl_layout.setSpacing(6)

        btn_add = QPushButton("Add Standard")
        btn_add.setStyleSheet(self._button_style())
        btn_add.clicked.connect(self._on_add_standard)
        ctrl_layout.addWidget(btn_add)

        btn_delete = QPushButton("Delete Selected")
        btn_delete.setStyleSheet(self._button_style())
        btn_delete.clicked.connect(self._on_delete_selected)
        ctrl_layout.addWidget(btn_delete)

        btn_import_job7 = QPushButton("Import Job 7 Samples")
        btn_import_job7.setStyleSheet(self._button_style())
        btn_import_job7.clicked.connect(self._on_import_job7_samples)
        ctrl_layout.addWidget(btn_import_job7)

        btn_import_csv = QPushButton("Import CSV")
        btn_import_csv.setStyleSheet(self._button_style())
        btn_import_csv.clicked.connect(self._on_import_csv)
        ctrl_layout.addWidget(btn_import_csv)

        btn_export_csv = QPushButton("Export CSV")
        btn_export_csv.setStyleSheet(self._button_style())
        btn_export_csv.clicked.connect(self._on_export_csv)
        ctrl_layout.addWidget(btn_export_csv)

        ctrl_layout.addStretch()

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
            ("Regression", self._on_regression),
            ("Page 5", self._on_page5),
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

    # =========================================================================
    # Page 3 Channels
    # =========================================================================

    def _load_channels(self):
        """The Page 3 channels, each with the key its content is filed under.

        The key is the NAME, or NAME#AR when a channel skip shares the NAME.
        """
        session = get_session()
        try:
            group = session.get(AnalyticalGroup, self.group_id)
            page3 = (group.page_03_channel if group else None) or []
            keys = {c["ar_no"]: c["key"].strip().upper() for c in channel_keys(page3)}
            self.channels = [
                {**channel, "key": keys[channel["ar_no"]]}
                for channel in job_channel_rows(page3, load_master_names(session))
            ]
        finally:
            session.close()

    def _fill_channel_table(self):
        name_cell = QTableWidgetItem("Sample Name")
        name_cell.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.channel_table.setItem(self.NAME_ROW, 0, name_cell)
        self.channel_table.setSpan(self.NAME_ROW, 0, 1, len(CHANNEL_COLUMNS))

        for row, channel in enumerate(self.channels, start=1):
            for col, text in enumerate(channel_cells(channel)):
                item = QTableWidgetItem(text)
                item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                self.channel_table.setItem(row, col, item)

        for col in range(len(CHANNEL_COLUMNS)):
            self.channel_table.setColumnWidth(col, 70)
        self.channel_table.setFixedWidth(
            70 * len(CHANNEL_COLUMNS) + 2 * self.channel_table.frameWidth() + 2
        )

    # =========================================================================
    # Table Helpers
    # =========================================================================

    def _on_item_changed(self, item: QTableWidgetItem):
        if self._updating_table:
            return

        self._updating_table = True
        try:
            if item.row() == self.NAME_ROW:
                item.setText(item.text().strip().upper())
            else:
                self._fill_same_name_rows(item)
        finally:
            self._updating_table = False

    def _fill_same_name_rows(self, item: QTableWidgetItem):
        """A sample has one content per element, so rows sharing a NAME go together.

        A blank row is filled, and a later row follows while it still holds the
        same text. Changing the later row alone keeps the two different.
        """
        text = item.text().strip()
        last = item.data(self.LAST_ROLE) or ""
        item.setData(self.LAST_ROLE, text)
        label = self.channels[item.row() - 1]["label"].strip().upper()

        for row, channel in enumerate(self.channels, start=1):
            if row == item.row() or channel["label"].strip().upper() != label:
                continue
            other = self.table.item(row, item.column())
            current = other.text().strip()
            if current == "" or (row > item.row() and current == last):
                other.setText(text)
                other.setData(self.LAST_ROLE, text)

    def _add_standard(self, sample: str = "", values: dict = None, registered: str = ""):
        """Add a column. values are keyed by the content key in any letter case."""
        values = {str(k).strip().upper(): v for k, v in (values or {}).items()}
        shown = {channel["key"] for channel in self.channels}

        col = self.table.columnCount()
        self._updating_table = True
        try:
            self.table.insertColumn(col)

            name_item = QTableWidgetItem(str(sample or "").strip().upper())
            name_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            font = name_item.font()
            font.setBold(True)
            name_item.setFont(font)
            name_item.setData(self.REGISTERED_ROLE, registered)
            # Contents of channels that Page 3 no longer has: kept, not deleted.
            name_item.setData(
                self.HIDDEN_ROLE, {k: v for k, v in values.items() if k not in shown}
            )
            self.table.setItem(self.NAME_ROW, col, name_item)

            for row, channel in enumerate(self.channels, start=1):
                item = QTableWidgetItem()
                item.setTextAlignment(
                    Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
                )
                self.table.setItem(row, col, item)
                self._set_content(row, col, values.get(channel["key"]))
        finally:
            self._updating_table = False
        self._number_columns()

    def _set_content(self, row: int, col: int, value):
        """Write a stored or imported content without filling the paired row."""
        try:
            text = "" if value is None else content_text(value)
        except (TypeError, ValueError):
            text = ""
        item = self.table.item(row, col)
        updating, self._updating_table = self._updating_table, True
        try:
            item.setText(text)
            item.setData(self.LAST_ROLE, text)
        finally:
            self._updating_table = updating

    def _number_columns(self):
        self.table.setHorizontalHeaderLabels(
            [str(col + 1) for col in range(self.table.columnCount())]
        )

    def _cell_text(self, row: int, col: int) -> str:
        item = self.table.item(row, col)
        return item.text().strip() if item else ""

    def _registered_name(self, col: int) -> str:
        return self.table.item(self.NAME_ROW, col).data(self.REGISTERED_ROLE) or ""

    def _column_is_blank(self, col: int) -> bool:
        return not any(self._cell_text(row, col) for row in range(self.table.rowCount()))

    def _row_text(self, row: int) -> str:
        channel = self.channels[row - 1]
        return f"{channel['label']} (AR {channel['ar_no']})"

    # =========================================================================
    # Data Operations
    # =========================================================================

    def _load(self):
        session = get_session()
        try:
            group = session.get(AnalyticalGroup, self.group_id)
            data = group.page_05_chemical_standards if group else {}
            saved = data.get("standards", []) if isinstance(data, dict) else []
            saved = saved if isinstance(saved, list) else []

            standards = {
                standard.sample_name: {
                    value.element_key: value.known_value for value in standard.values
                }
                for standard in list_standards(session, self.group_id)
            }
            registered = set(standards)
            if not standards:
                standards = {
                    str(entry.get("sample", "")).strip().upper(): entry.get("values") or {}
                    for entry in saved
                }
        finally:
            session.close()

        # The JSON list keeps the order in which the standards were registered.
        order = [str(entry.get("sample", "")).strip().upper() for entry in saved]
        names = [name for name in dict.fromkeys(order) if name in standards]
        names += [name for name in standards if name not in names]

        self.table.setColumnCount(0)
        for name in names:
            if name:
                self._add_standard(
                    name, standards[name], name if name in registered else ""
                )

        if self.table.columnCount() == 0:
            self._add_standard()

    def _problem(self):
        """(title, text) of the first entry that cannot be saved, or None."""
        seen = set()
        for col in range(self.table.columnCount()):
            sample = self._cell_text(self.NAME_ROW, col).upper()
            registered = self._registered_name(col)

            if not sample:
                if registered:
                    return (
                        "Sample Name Missing",
                        f"Standard '{registered}' (No. {col + 1}) has no name any more.\n"
                        "Enter a name, or use Delete Selected to remove it.",
                    )
                if self._column_is_blank(col):
                    continue
                return (
                    "Sample Name Missing",
                    f"Column No. {col + 1} has contents but no sample name.",
                )
            if len(sample) > MAX_NAME_LENGTH and sample != registered:
                return (
                    "Sample Name Too Long",
                    f"'{sample}' has {len(sample)} characters. "
                    f"The limit is {MAX_NAME_LENGTH}.",
                )
            if sample in seen:
                return (
                    "Duplicate Sample",
                    f"Sample '{sample}' is entered more than once.",
                )
            seen.add(sample)

            for row in range(1, self.table.rowCount()):
                text = self._cell_text(row, col)
                if not text:
                    continue
                try:
                    parse_content(text)
                except ValueError:
                    return (
                        "Invalid Value",
                        f"Sample '{sample}', {self._row_text(row)}: '{text}' is not a "
                        "content. Enter a number of 0 or more, or leave it blank.",
                    )
        return None

    def _collect(self) -> list:
        """The named columns; only call it when _problem() found nothing."""
        standards = []
        for col in range(self.table.columnCount()):
            sample = self._cell_text(self.NAME_ROW, col).upper()
            if not sample:
                continue
            values = dict(self.table.item(self.NAME_ROW, col).data(self.HIDDEN_ROLE) or {})
            for row, channel in enumerate(self.channels, start=1):
                text = self._cell_text(row, col)
                if text:
                    values[channel["key"]] = parse_content(text)
            standards.append({
                "sample": sample,
                "previous": self._registered_name(col),
                "values": values,
            })
        return standards

    def _over_100(self) -> list:
        """Texts of the contents above 100 %."""
        found = []
        for col in range(self.table.columnCount()):
            for row in range(1, self.table.rowCount()):
                text = self._cell_text(row, col)
                if text and float(text) > 100:
                    found.append(
                        f"{self._cell_text(self.NAME_ROW, col)}, {self._row_text(row)}: {text}"
                    )
        return found

    def _save(self) -> bool:
        """Check and save the table; False (after a message) when it was not saved."""
        problem = self._problem()
        if problem:
            self._show_msg(*problem, QMessageBox.Icon.Warning)
            return False

        over = self._over_100()
        if over and not self._show_question(
            "Content Above 100 %",
            "\n".join(over[:10])
            + ("\n..." if len(over) > 10 else "")
            + "\n\nThis is only right for 100% corrected contents. Save anyway?",
        ):
            return False

        standards = self._collect()
        session = get_session()
        try:
            group = session.get(AnalyticalGroup, self.group_id)
            if group is None:
                self._show_msg(
                    "Not Saved", "This analytical group no longer exists.",
                    QMessageBox.Icon.Critical
                )
                return False
            group.page_05_chemical_standards = {
                "standards": [
                    {"sample": entry["sample"], "values": entry["values"]}
                    for entry in standards
                ]
            }
            sync_standards(session, self.group_id, standards)
        except SQLAlchemyError as e:
            self._show_msg(
                "Not Saved", f"The standards could not be saved:\n{e}",
                QMessageBox.Icon.Critical
            )
            return False
        finally:
            session.close()

        self._load()
        return True

    # =========================================================================
    # Button Actions
    # =========================================================================

    def _on_add_standard(self):
        self._add_standard()
        self.table.setCurrentCell(self.NAME_ROW, self.table.columnCount() - 1)

    def _on_delete_selected(self):
        col = self.table.currentColumn()

        if col < 0:
            self._show_msg(
                "Delete",
                "Please select a cell of the standard to delete.",
                QMessageBox.Icon.Warning
            )
            return

        sample = self._cell_text(self.NAME_ROW, col) or "(blank)"
        text = f"Delete standard '{sample}' (No. {col + 1})?"
        if self._registered_name(col):
            text += (
                "\n\nIts Job 7 intensities are deleted with it. "
                "Nothing is deleted until you save."
            )
        if not self._show_question("Delete Standard", text):
            return

        self.table.removeColumn(col)
        self._number_columns()

        if self.table.columnCount() == 0:
            self._add_standard()

    def _on_import_job7_samples(self):
        """
        Import sample names from Job 7 working curve measurements.

        This adds only the missing samples.
        It does not overwrite chemical values.
        """
        session = get_session()

        try:
            group = session.get(AnalyticalGroup, self.group_id)

            data = group.page_05_wc_measurements if group else {}

            measurements = []

            if isinstance(data, dict):
                measurements = data.get("measurements", [])

                if not isinstance(measurements, list):
                    measurements = []

        finally:
            session.close()

        if not measurements:
            self._show_msg(
                "No Job 7 Data",
                "No Job 7 working curve measurements are available.",
                QMessageBox.Icon.Warning
            )
            return

        existing = set()

        for col in range(self.table.columnCount()):
            sample = self._cell_text(self.NAME_ROW, col).upper()

            if sample:
                existing.add(sample)

        added = 0

        for entry in measurements:
            sample = str(entry.get("sample", "")).strip().upper()

            if not sample:
                continue

            if sample in existing:
                continue

            self._add_standard(sample)
            existing.add(sample)
            added += 1

        self._drop_blank_columns()
        self._show_msg(
            "Import Complete",
            f"Imported {added} sample name(s) from Job 7 measurements."
        )

    def _drop_blank_columns(self):
        """Remove the unused empty columns after an import added real ones."""
        for col in range(self.table.columnCount() - 1, -1, -1):
            if (
                self.table.columnCount() > 1
                and self._column_is_blank(col)
                and not self._registered_name(col)
            ):
                self.table.removeColumn(col)
        self._number_columns()

    def _read_csv(self, path: str):
        """([(sample, {table row: content})], [ignored headers]) of a CSV file.

        Raises ValueError naming the cell when anything in the file is wrong.
        """
        with open(path, "r", newline="", encoding="utf-8-sig") as f:
            lines = [line for line in csv.reader(f) if any(cell.strip() for cell in line)]

        headers = [cell.strip().upper() for cell in lines[0]] if lines else []
        if "SAMPLE" not in headers:
            raise ValueError("The CSV must have a 'Sample' column.")
        sample_col = headers.index("SAMPLE")

        targets, ignored = {}, []
        for index, header in enumerate(headers):
            if index == sample_col or not header:
                continue
            # NAME#AR is one channel; a plain NAME is every channel of that name.
            rows = [r for r, c in enumerate(self.channels, start=1) if c["key"] == header] or [
                r for r, c in enumerate(self.channels, start=1)
                if c["label"].strip().upper() == header
            ]
            if rows:
                targets[index] = rows
            else:
                ignored.append(lines[0][index].strip())

        entries, seen = [], set()
        for line in lines[1:]:
            sample = line[sample_col].strip().upper() if sample_col < len(line) else ""
            if not sample:
                raise ValueError(f"A line has no sample name: {', '.join(line)}")
            if sample in seen:
                raise ValueError(f"Sample '{sample}' is in the file more than once.")
            seen.add(sample)

            contents = {}
            for index, rows in targets.items():
                text = line[index].strip() if index < len(line) else ""
                if not text:
                    continue
                try:
                    value = parse_content(text)
                except ValueError:
                    raise ValueError(
                        f"Sample '{sample}', {lines[0][index].strip()}: "
                        f"'{text}' is not a content."
                    ) from None
                contents.update({row: value for row in rows})
            entries.append((sample, contents))

        if not entries:
            raise ValueError("The CSV has no samples.")
        if not targets:
            raise ValueError("No CSV column matches an element of this group.")
        return entries, ignored

    def _on_import_csv(self):
        """
        Import a CSV: Sample,C,SI,MN,... with one line per standard.

        The whole file is checked before the table is touched. Samples that are
        already in the table are updated, new ones are added, others stay.
        """
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Import Chemical Standards",
            "",
            "CSV Files (*.csv)"
        )

        if not path:
            return

        try:
            entries, ignored = self._read_csv(path)
        except (OSError, ValueError, csv.Error) as e:
            self._show_msg(
                "Import Failed",
                f"{e}\n\nThe table was not changed.",
                QMessageBox.Icon.Critical
            )
            return

        columns = {
            self._cell_text(self.NAME_ROW, col).upper(): col
            for col in range(self.table.columnCount())
        }
        added = 0
        for sample, contents in entries:
            col = columns.get(sample)
            if col is None:
                self._add_standard(sample)
                col = self.table.columnCount() - 1
                added += 1
            for row, value in contents.items():
                self._set_content(row, col, value)
        self._drop_blank_columns()

        text = (
            f"{added} standard(s) added, {len(entries) - added} updated.\n"
            "Press OK to save them."
        )
        if ignored:
            text += (
                "\n\nThese columns match no element of this group and were ignored:\n"
                + ", ".join(ignored)
            )
        self._show_msg(
            "Imported", text,
            QMessageBox.Icon.Warning if ignored else QMessageBox.Icon.Information
        )

    def _on_export_csv(self):
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Export Chemical Standards",
            "chemical_standards.csv",
            "CSV Files (*.csv)"
        )

        if not path:
            return

        try:
            with open(path, "w", newline="", encoding="utf-8") as f:
                writer = csv.writer(f)
                writer.writerow(["Sample"] + [channel["key"] for channel in self.channels])
                for col in range(self.table.columnCount()):
                    if self._cell_text(self.NAME_ROW, col):
                        writer.writerow(
                            self._cell_text(row, col) for row in range(self.table.rowCount())
                        )
        except OSError as e:
            self._show_msg("Export Failed", str(e), QMessageBox.Icon.Critical)
            return

        self._show_msg("Exported", f"Chemical standards exported to:\n{path}")

    def _on_ok(self):
        if not self._save():
            return

        self._show_msg("Saved", "Chemical standard values saved successfully.")

    def _on_regression(self):
        if not self._save():
            return

        try:
            from ui.regression.regression_calculation_page import RegressionCalculationPage

            self.main_window.set_right_widget(
                RegressionCalculationPage(
                    self.main_window,
                    self.group_id,
                    self.group_name
                )
            )

        except ImportError:
            self._show_msg(
                "Regression",
                "Regression Calculation page is not built yet."
            )

    def _on_page5(self):
        if not self._save():
            return

        try:
            from ui.anainf.page_05_working_curve import WorkingCurvePage

            self.main_window.set_right_widget(
                WorkingCurvePage(
                    self.main_window,
                    self.group_id,
                    self.group_name
                )
            )

        except ImportError:
            self._show_msg(
                "Page 5",
                "Working Curve Coefficients page is not built yet."
            )

    def _on_print(self):
        self._show_msg("Print", "Print coming soon.")

    def _on_cancel(self):
        if self._show_question("Cancel", "Discard changes?"):
            self._load()
            self.main_window._show_home_content()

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
        return msg.exec() == QMessageBox.StandardButton.Yes
