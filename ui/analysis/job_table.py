"""Fills the result table of an analysis job in the shared column convention."""

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import QTableWidget, QTableWidgetItem

from core.analysis.job_channels import (
    CHANNEL_COLUMNS,
    average,
    channel_cells,
    format_intensity,
)
from core.analysis.result_evaluation import mark_average


def _item(text: str, alignment) -> QTableWidgetItem:
    item = QTableWidgetItem(text)
    item.setTextAlignment(alignment)
    return item


def fill_intensity_table(table: QTableWidget, channel_rows: list, burns: list) -> None:
    """AR-No., ITG, ELE, NAME, AVE, N=1...; one row per channel.

    Each burn is a dict keyed by the channel's result key ("AR:n"). A channel
    without a reading in a burn stays blank and is left out of the average.
    """
    lead = len(CHANNEL_COLUMNS)
    headers = list(CHANNEL_COLUMNS) + ["AVE"]
    headers += [f"N={i + 1}" for i in range(len(burns))]

    table.clearContents()
    table.setRowCount(len(channel_rows))
    table.setColumnCount(len(headers))
    table.setHorizontalHeaderLabels(headers)
    for col in range(len(headers)):
        table.setColumnWidth(col, 90)

    number_alignment = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
    for row, channel in enumerate(channel_rows):
        for col, text in enumerate(channel_cells(channel)):
            table.setItem(row, col, _item(text, Qt.AlignmentFlag.AlignCenter))

        values = [burn.get(channel["result_key"]) for burn in burns]
        for col, value in enumerate([average(values), *values], start=lead):
            text = format_intensity(value)
            if text:
                table.setItem(row, col, _item(text, number_alignment))

    table.resizeRowsToContents()


def fill_content_table(
    table, channels, burns, averages, format_value, flags=None
) -> None:
    """Result table of Jobs X and Y: AR-No., ITG, ELE, NAME, AVE, N=1...

    channels are the rows to show, already in display order. Burns and averages
    are keyed by the content name (NAME, else ELE), so both rows of a channel skip
    show the one merged content. format_value(name, value) gives the text with the
    Page 8 decimals; a missing content stays blank. flags holds the marks of each
    average (H, L, Tr, R): they follow the AVE value, which is then shown in red.
    """
    lead = len(CHANNEL_COLUMNS)
    headers = list(CHANNEL_COLUMNS) + ["AVE"]
    headers += [f"N={i + 1}" for i in range(len(burns))]

    table.clearContents()
    table.setRowCount(len(channels))
    table.setColumnCount(len(headers))
    table.setHorizontalHeaderLabels(headers)
    for col in range(len(headers)):
        table.setColumnWidth(col, 100)

    number_alignment = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
    for row, channel in enumerate(channels):
        name = channel["label"]
        for col, text in enumerate(channel_cells(channel)):
            table.setItem(row, col, _item(text, Qt.AlignmentFlag.AlignCenter))

        values = [averages.get(name)] + [burn.get(name) for burn in burns]
        for col, value in enumerate(values, start=lead):
            text = "" if value is None else format_value(name, value)
            item = _item(text, number_alignment)
            if col == lead and text:
                marked = mark_average(text, (flags or {}).get(name, ""))
                if marked != text:
                    item.setText(marked)
                    item.setForeground(QColor("#c73535"))
            table.setItem(row, col, item)

    table.resizeRowsToContents()
