"""Fills the result table of an analysis job in the shared column convention."""

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QTableWidget, QTableWidgetItem

from core.analysis.job_channels import (
    CHANNEL_COLUMNS,
    average,
    channel_cells,
    format_intensity,
)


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
