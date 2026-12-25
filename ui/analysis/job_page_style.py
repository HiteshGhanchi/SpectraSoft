"""Shared look for the drift job pages (Jobs 2, 3 and 8).

The pages are built by hand in each job file; ``restyle_job_page`` is called once
at the end of each page's ``__init__`` so all three share one professional layout
and the colours of the rest of the application.
"""

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QFrame,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QWidget,
)

from core.maintenance.emission_counter import read_counts
from ui.theme import COLORS

CONTROL_HEIGHT = 32

START = ("#16803c", "#106030")
STOP = ("#c73535", "#9b2626")
PRIMARY = (COLORS["teal"], COLORS["teal_dark"])


def _filled_button(fill: str, border: str) -> str:
    return (
        f"QPushButton{{background:{fill};color:white;border:1px solid {border};"
        "border-radius:6px;padding:0 18px;font-weight:700;}"
        f"QPushButton:hover{{background:{border};}}"
        f"QPushButton:disabled{{background:{COLORS['surface_alt']};"
        f"color:{COLORS['muted']};border:1px solid {COLORS['border']};}}"
    )


SECONDARY_BUTTON = (
    f"QPushButton{{background:{COLORS['surface']};color:{COLORS['shell']};"
    f"border:1px solid {COLORS['border_strong']};border-radius:6px;padding:0 16px;}}"
    f"QPushButton:hover{{background:{COLORS['surface_alt']};border-color:{COLORS['teal']};}}"
    f"QPushButton:disabled{{background:{COLORS['surface_alt']};"
    f"color:{COLORS['muted']};border:1px solid {COLORS['border']};}}"
)

TABLE_STYLE = (
    f"QTableWidget{{background:{COLORS['surface']};alternate-background-color:{COLORS['canvas']};"
    f"color:{COLORS['text']};border:1px solid {COLORS['border']};border-radius:6px;"
    f"gridline-color:{COLORS['border']};font-size:10pt;}}"
    "QTableWidget::item{padding:0 8px;}"
    f"QTableWidget::item:selected{{background:{COLORS['teal_soft']};color:{COLORS['text']};}}"
    f"QHeaderView::section{{background:{COLORS['shell']};color:{COLORS['shell_text']};"
    f"font-weight:700;border:none;border-right:1px solid {COLORS['shell_alt']};padding:7px 8px;}}"
)

INFO_STYLE = (
    f"QLabel{{background:{COLORS['blue_soft']};color:{COLORS['shell']};"
    f"border:1px solid {COLORS['border']};border-radius:6px;padding:8px 12px;font-size:10pt;}}"
)
SUMMARY_STYLE = (
    f"QLabel{{background:{COLORS['surface_alt']};color:{COLORS['text']};"
    f"border:1px solid {COLORS['border']};border-radius:6px;padding:6px 12px;font-size:9pt;}}"
)
INPUT_STYLE = (
    f"QComboBox,QSpinBox,QLineEdit{{background:{COLORS['surface']};color:{COLORS['text']};"
    f"border:1px solid {COLORS['border_strong']};border-radius:5px;padding:0 8px;"
    "font-size:10pt;}"
    f"QComboBox:focus,QSpinBox:focus,QLineEdit:focus{{border-color:{COLORS['teal']};}}"
    f"QComboBox QAbstractItemView{{background:{COLORS['surface']};color:{COLORS['text']};"
    f"selection-background-color:{COLORS['teal']};selection-color:white;}}"
)
PROGRESS_STYLE = (
    f"QProgressBar{{background:{COLORS['surface_alt']};border:1px solid {COLORS['border']};"
    f"border-radius:5px;color:{COLORS['shell']};text-align:center;height:16px;font-size:9pt;}}"
    f"QProgressBar::chunk{{background:{COLORS['teal']};border-radius:4px;}}"
)


def style_table(table: QTableWidget) -> None:
    table.setStyleSheet(TABLE_STYLE)
    table.setAlternatingRowColors(True)
    table.setShowGrid(False)
    table.setFrameShape(QFrame.Shape.NoFrame)
    table.verticalHeader().setVisible(False)
    table.verticalHeader().setDefaultSectionSize(32)
    table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
    table.horizontalHeader().setMinimumHeight(34)
    table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)


def _role(button: QPushButton) -> str:
    text = button.text().lower()
    if text.startswith("start"):
        return "start"
    if text.startswith("stop"):
        return "stop"
    if text.startswith("cal"):
        return "primary"
    return "secondary"


def show_burn_counters(page: QWidget) -> None:
    """The instrument's burn counts at the bottom of a job (manual 9.1)."""
    counts = read_counts()
    page.an_label.setText(f"Burns since waste discharge (AN): {counts.an}")
    page.tan_label.setText(f"Total burns (TAN): {counts.tan}")


def restyle_job_page(page: QWidget) -> None:
    """Give a job page the application's look. Safe to call once after building."""
    page.setStyleSheet("")
    p = page.palette()
    p.setColor(page.backgroundRole(), Qt.GlobalColor.white)
    page.setPalette(p)

    # Title bar: same dark shell colour as the rest of the app.
    title_bar = page.title_label.parentWidget()
    title_bar.setFixedHeight(40)
    title_bar.setStyleSheet(f"background:{COLORS['shell']};")
    page.title_label.setStyleSheet(
        f"color:{COLORS['shell_text']};font-size:12pt;font-weight:700;"
    )

    # Outer frame: flat canvas with room to breathe.
    outer = title_bar.parentWidget().layout().itemAt(1).widget()
    outer.setFrameShape(QFrame.Shape.NoFrame)
    outer.setStyleSheet(f"background:{COLORS['canvas']};")
    outer.layout().setContentsMargins(18, 14, 18, 14)
    outer.layout().setSpacing(10)

    # Sample / N / Index controls on one card.
    card = page.params_area
    card.setObjectName("paramsCard")
    card.setFixedHeight(56)
    card.setStyleSheet(
        f"#paramsCard{{background:{COLORS['surface']};border:1px solid {COLORS['border']};"
        "border-radius:8px;}"
    )
    if card.layout() is not None:
        card.layout().setContentsMargins(14, 0, 14, 0)
    for label in card.findChildren(QLabel):
        label.setStyleSheet(
            f"color:{COLORS['muted']};font-size:10pt;font-weight:700;background:transparent;"
        )
    for widget in card.findChildren((QComboBox, QSpinBox, QLineEdit)):
        widget.setFixedHeight(CONTROL_HEIGHT)
    for combo in card.findChildren(QComboBox):
        combo.setMinimumWidth(240)
    card.setStyleSheet(card.styleSheet() + INPUT_STYLE)
    for spin in card.findChildren(QSpinBox):
        spin.setFixedWidth(76)

    page.progress_bar.setStyleSheet(PROGRESS_STYLE)
    page.progress_bar.setFixedHeight(18)
    page.status_label.setStyleSheet(INFO_STYLE)
    page.status_label.setWordWrap(True)
    summary = getattr(page, "summary_label", None) or getattr(page, "recal_summary_label", None)
    if summary is not None:
        summary.setStyleSheet(SUMMARY_STYLE)
        summary.setFixedHeight(34)
        summary.setWordWrap(True)
    page.st_counter.setStyleSheet(
        f"color:{COLORS['muted']};font-size:9pt;font-weight:700;background:transparent;"
    )

    style_table(page.table)
    result_table = getattr(page, "result_table", None)
    if result_table is not None:
        style_table(result_table)

    # Counters strip.
    footer = page.an_label.parentWidget()
    footer.setStyleSheet(
        f"background:transparent;border:none;"
    )
    footer.setFixedHeight(24)
    show_burn_counters(page)
    for label in (page.an_label, page.tan_label):
        label.setStyleSheet(
            f"color:{COLORS['muted']};font-size:9pt;font-weight:700;background:transparent;"
        )

    # Buttons: Start green, Stop red, Cal teal, the rest quiet; Cancel at the right.
    buttons = page.btn_start.parentWidget().findChildren(QPushButton)
    bar = page.btn_start.parentWidget()
    bar.setStyleSheet("background:transparent;")
    bar.setFixedHeight(CONTROL_HEIGHT + 10)
    if bar.layout() is not None:
        bar.layout().setContentsMargins(0, 4, 0, 4)
        bar.layout().setSpacing(8)
    for button in buttons:
        role = _role(button)
        button.setProperty("keepStyle", True)
        button.setFixedHeight(CONTROL_HEIGHT)
        button.setMinimumWidth(96)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        if role == "start":
            button.setStyleSheet(_filled_button(*START))
        elif role == "stop":
            button.setStyleSheet(_filled_button(*STOP))
        elif role == "primary":
            button.setStyleSheet(_filled_button(*PRIMARY))
        else:
            button.setStyleSheet(SECONDARY_BUTTON)
