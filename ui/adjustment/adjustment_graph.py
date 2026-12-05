"""Small dependency-free live graph for ATT adjustment readings."""

from PyQt6.QtCore import QRectF, Qt
from PyQt6.QtGui import QColor, QFont, QPainter, QPen
from PyQt6.QtWidgets import QSizePolicy, QWidget

from import_data.constants import ADC_OVERFLOW_RATIO
from ui.theme import COLORS


def normalized_time_positions(history) -> list[float]:
    """Return x-axis positions normalized from the readings' timestamps."""
    if not history:
        return []
    timestamps = [float(item[0]) for item in history]
    start = timestamps[0]
    span = timestamps[-1] - start
    if span <= 0:
        denominator = max(1, len(timestamps) - 1)
        return [index / denominator for index in range(len(timestamps))]
    return [(timestamp - start) / span for timestamp in timestamps]


class AdjustmentGraphWidget(QWidget):
    """Paint intensity history, target band, overflow line and ATT changes."""

    LEFT, TOP, RIGHT, BOTTOM = 40, 12, 14, 26

    def __init__(self, parent=None):
        super().__init__(parent)
        self.target_band = (0.5, 0.6)
        self.overflow_level = ADC_OVERFLOW_RATIO
        self.history = []
        self.setObjectName("chartSurface")
        self.setMinimumHeight(180)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setStyleSheet(
            f"background:{COLORS['surface']};border:1px solid {COLORS['border_strong']};"
        )

    def set_target_band(self, low: float, high: float):
        self.target_band = (float(low), float(high))
        self.update()

    def set_history(self, history):
        self.history = list(history or [])
        self.update()

    def paintEvent(self, event):
        del event
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillRect(self.rect(), QColor(COLORS["surface"]))
        font = QFont(painter.font())
        font.setPointSize(8)
        painter.setFont(font)

        plot = QRectF(
            self.LEFT,
            self.TOP,
            max(1, self.width() - self.LEFT - self.RIGHT),
            max(1, self.height() - self.TOP - self.BOTTOM),
        )

        # Target band first, so grid and data sit on top of it.
        low, high = self.target_band
        y_low = self._y_for_value(low, plot)
        y_high = self._y_for_value(high, plot)
        painter.fillRect(
            QRectF(plot.left(), y_high, plot.width(), y_low - y_high),
            QColor(COLORS["green_soft"]),
        )

        # Y axis: 0.0 - 1.0 grid with labels.
        for step in range(0, 6):
            value = step / 5
            y = self._y_for_value(value, plot)
            painter.setPen(QPen(QColor(COLORS["border"]), 1))
            painter.drawLine(int(plot.left()), int(y), int(plot.right()), int(y))
            painter.setPen(QPen(QColor(COLORS["muted"]), 1))
            painter.drawText(
                QRectF(0, y - 8, self.LEFT - 6, 16),
                Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                f"{value:.1f}",
            )

        painter.setPen(QPen(QColor(COLORS["chart_green"]), 1, Qt.PenStyle.DashLine))
        for y in (y_low, y_high):
            painter.drawLine(int(plot.left()), int(y), int(plot.right()), int(y))
        painter.drawText(
            QRectF(plot.left() + 4, y_high - 14, 120, 14),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            f"target {low:.1f}-{high:.1f}",
        )

        y_over = self._y_for_value(self.overflow_level, plot)
        painter.setPen(QPen(QColor(COLORS["red"]), 1, Qt.PenStyle.DashLine))
        painter.drawLine(int(plot.left()), int(y_over), int(plot.right()), int(y_over))
        painter.drawText(
            QRectF(plot.left() + 4, y_over - 14, 140, 14),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            f"overflow {self.overflow_level:.1f}",
        )

        painter.setPen(QPen(QColor(COLORS["muted"]), 1))
        painter.drawRect(plot)

        if not self.history:
            painter.setPen(QPen(QColor(COLORS["muted"]), 1))
            painter.drawText(
                plot, Qt.AlignmentFlag.AlignCenter, "Press Start to see the intensity"
            )
            painter.end()
            return

        values = [float(item[1]) for item in self.history]
        x_positions = normalized_time_positions(self.history)
        points = [
            (plot.left() + plot.width() * x_positions[i], self._y_for_value(v, plot))
            for i, v in enumerate(values)
        ]

        # ATT change markers, labelled with the new ATT value.
        previous_att = None
        for index, item in enumerate(self.history):
            att = item[2] if len(item) > 2 else None
            if att is not None and att != previous_att:
                x = points[index][0]
                painter.setPen(QPen(QColor(COLORS["chart_amber"]), 1, Qt.PenStyle.DotLine))
                painter.drawLine(int(x), int(plot.top()), int(x), int(plot.bottom()))
                painter.setPen(QPen(QColor(COLORS["chart_amber"]), 1))
                painter.drawText(
                    QRectF(x + 3, plot.bottom() - 16, 60, 14),
                    Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                    f"ATT {att}",
                )
            previous_att = att

        painter.setPen(QPen(QColor(COLORS["chart_blue"]), 2))
        for first, second in zip(points, points[1:]):
            painter.drawLine(int(first[0]), int(first[1]), int(second[0]), int(second[1]))
        painter.setBrush(QColor(COLORS["chart_blue"]))
        for x, y in points:
            painter.drawEllipse(QRectF(x - 3, y - 3, 6, 6))

        # Elapsed time under the plot.
        elapsed = float(self.history[-1][0]) - float(self.history[0][0])
        painter.setPen(QPen(QColor(COLORS["muted"]), 1))
        painter.drawText(
            QRectF(plot.left(), plot.bottom() + 4, 60, 16),
            Qt.AlignmentFlag.AlignLeft,
            "0 s",
        )
        painter.drawText(
            QRectF(plot.right() - 80, plot.bottom() + 4, 80, 16),
            Qt.AlignmentFlag.AlignRight,
            f"{elapsed:.0f} s",
        )
        painter.end()

    @staticmethod
    def _y_for_value(value: float, plot: QRectF) -> float:
        normalized = max(0.0, min(1.0, float(value)))
        return plot.bottom() - normalized * plot.height()
