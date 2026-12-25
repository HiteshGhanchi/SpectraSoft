"""Charts of the report page: histogram (manual 10.6) and X-R / stability (10.2, 10.4)."""

from __future__ import annotations

from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import QColor, QPainter, QPen
from PyQt6.QtWidgets import QFrame, QToolTip

from ui.theme import COLORS

LEFT, RIGHT, TOP, BOTTOM = 70, 130, 24, 24


class _Chart(QFrame):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("chartSurface")
        self.setMinimumHeight(260)
        self.setMouseTracking(True)
        self._targets = []  # (QRectF, tooltip text)

    def mouseMoveEvent(self, event):
        for area, text in self._targets:
            if area.contains(event.position()):
                QToolTip.showText(event.globalPosition().toPoint(), text, self)
                return
        QToolTip.hideText()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillRect(self.rect(), QColor(COLORS["surface"]))
        self._targets = []
        self._draw(painter)
        painter.end()

    @staticmethod
    def _text(painter, rect, text, align):
        painter.setPen(QColor(COLORS["muted"]))
        painter.drawText(rect, int(align | Qt.AlignmentFlag.AlignVCenter), text)

    def _line(self, painter, start, end, color, dashed=False):
        style = Qt.PenStyle.DashLine if dashed else Qt.PenStyle.SolidLine
        painter.setPen(QPen(QColor(COLORS[color]), 1.5, style))
        painter.drawLine(start, end)

    def _draw(self, painter):
        raise NotImplementedError


class HistogramChart(_Chart):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.histogram = None
        self.lines = []

    def set_histogram(self, histogram, lines):
        """lines: (label, value, theme colour) drawn over the bars."""
        self.histogram = histogram
        self.lines = [line for line in lines if line[1] is not None]
        self.update()

    def _draw(self, painter):
        if not self.histogram or not sum(self.histogram["counts"]):
            return
        counts, edges = self.histogram["counts"], self.histogram["edges"]
        # Two rows of labels above the plot keep close lines readable.
        plot = QRectF(LEFT, 44, self.width() - LEFT - 30, self.height() - 44 - BOTTOM)
        values = [edges[0], edges[-1]] + [value for _, value, _ in self.lines]
        low, high = min(values), max(values)

        def x_of(value):
            return plot.left() + (value - low) / (high - low) * plot.width()

        top = max(counts)
        self._text(painter, QRectF(0, plot.top() - 8, LEFT - 8, 16), str(top),
                   Qt.AlignmentFlag.AlignRight)
        self._text(painter, QRectF(0, plot.bottom() - 8, LEFT - 8, 16), "0",
                   Qt.AlignmentFlag.AlignRight)
        for index, count in enumerate(counts):
            left, right = x_of(edges[index]), x_of(edges[index + 1])
            height = plot.height() * count / top
            painter.fillRect(
                QRectF(left + 1, plot.bottom() - height, max(1.0, right - left - 2), height),
                QColor(COLORS["chart_teal"]),
            )
            self._targets.append((
                QRectF(left, plot.top(), right - left, plot.height()),
                f"{edges[index]:.6g} to {edges[index + 1]:.6g}: {count}",
            ))
        self._line(painter, plot.bottomLeft(), plot.bottomRight(), "border_strong")
        for value in (low, high):
            self._text(painter, QRectF(x_of(value) - 60, plot.bottom() + 4, 120, 16),
                       f"{value:.6g}", Qt.AlignmentFlag.AlignHCenter)
        for index, (label, value, color) in enumerate(sorted(self.lines, key=lambda i: i[1])):
            x = x_of(value)
            self._line(painter, QPointF(x, plot.top()), QPointF(x, plot.bottom()), color, True)
            left = min(max(0.0, x - 75), self.width() - 150.0)
            self._text(painter, QRectF(left, 4 + 18 * (index % 2), 150, 16),
                       f"{label} {value:.6g}", Qt.AlignmentFlag.AlignHCenter)


class TrendChart(_Chart):
    """One point per filed result: the content above, the spread of its burns below."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(320)
        self.panels = []
        self.tips = []

    def set_series(self, title, values, ranges, tips, limits):
        self.tips = tips
        self.panels = [(title, values, limits)]
        if any(value is not None for value in ranges):
            self.panels.append(("R (highest - lowest burn)", ranges, []))
        self.update()

    def _draw(self, painter):
        if not self.tips:
            return
        unit = self.height() / (len(self.panels) + 1 if len(self.panels) == 2 else 1)
        top = 0.0
        for index, panel in enumerate(self.panels):
            height = unit * 2 if len(self.panels) == 2 and index == 0 else unit
            self._panel(painter, panel, QRectF(
                LEFT, top + TOP, self.width() - LEFT - RIGHT, height - TOP - BOTTOM
            ))
            top += height

    def _panel(self, painter, panel, plot):
        title, values, limits = panel
        numbers = [value for value in values if value is not None]
        lines = [line for line in limits if line[1] is not None]
        lines.append(("Average", sum(numbers) / len(numbers), "chart_green"))
        bounds = numbers + [line[1] for line in lines]
        low, high = min(bounds), max(bounds)
        margin = (high - low) * 0.08 or abs(high) * 0.05 or 0.5
        low, high = low - margin, high + margin

        def point(index, value):
            x = plot.left() + (index + 0.5) / len(values) * plot.width()
            return QPointF(x, plot.bottom() - (value - low) / (high - low) * plot.height())

        self._text(painter, QRectF(plot.left(), plot.top() - 20, plot.width(), 16), title,
                   Qt.AlignmentFlag.AlignLeft)
        self._line(painter, plot.bottomLeft(), plot.bottomRight(), "border_strong")
        for value in (max(numbers), min(numbers)):
            self._text(painter, QRectF(0, point(0, value).y() - 8, LEFT - 8, 16),
                       f"{value:.6g}", Qt.AlignmentFlag.AlignRight)
            if max(numbers) == min(numbers):
                break
        below = None
        for label, value, color in sorted(lines, key=lambda line: line[1]):
            y = point(0, value).y()
            self._line(painter, QPointF(plot.left(), y), QPointF(plot.right(), y), color, True)
            text_y = y if below is None else min(y, below - 15)  # labels never overlap
            below = text_y
            self._text(painter, QRectF(plot.right() + 6, text_y - 8, RIGHT - 8, 16),
                       f"{label} {value:.6g}", Qt.AlignmentFlag.AlignLeft)

        painter.setPen(QPen(QColor(COLORS["chart_blue"]), 2))
        previous = None
        for index, value in enumerate(values):
            current = None if value is None else point(index, value)
            if previous is not None and current is not None:
                painter.drawLine(previous, current)
            previous = current
        radius = 4 if len(values) <= 80 else 2
        painter.setPen(QPen(QColor(COLORS["surface"]), 1))
        painter.setBrush(QColor(COLORS["chart_blue"]))
        for index, value in enumerate(values):
            if value is None:
                continue
            spot = point(index, value)
            painter.drawEllipse(spot, radius, radius)
            self._targets.append((
                QRectF(spot.x() - 8, spot.y() - 8, 16, 16), f"{self.tips[index]}: {value:.6g}"
            ))
