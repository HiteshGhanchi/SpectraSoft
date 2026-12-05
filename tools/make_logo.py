"""Draw the SpectraSoft logo and write assets/logo.png and assets/spectrasoft.ico.

A white light beam enters a prism and leaves as a spectrum: the instrument in one
picture. Run:  python tools/make_logo.py
"""

import struct
import sys
from pathlib import Path

from PyQt6.QtCore import QBuffer, QByteArray, QIODevice, QPointF, QRectF, Qt
from PyQt6.QtGui import (
    QBrush, QColor, QGuiApplication, QImage, QLinearGradient, QPainter, QPainterPath, QPen,
    QPolygonF,
)

ASSETS = Path(__file__).resolve().parents[1] / "assets"
SIZES = (16, 24, 32, 48, 64, 128, 256)
SPECTRUM = ("#ef4444", "#f59e0b", "#facc15", "#22c55e", "#0f9f9a", "#3b82f6", "#8b5cf6")


def draw(size: int) -> QImage:
    image = QImage(size, size, QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    s = size / 256.0
    painter.scale(s, s)

    # Rounded navy tile.
    tile = QPainterPath()
    tile.addRoundedRect(QRectF(8, 8, 240, 240), 52, 52)
    gradient = QLinearGradient(0, 0, 0, 256)
    gradient.setColorAt(0, QColor("#2d3d55"))
    gradient.setColorAt(1, QColor("#16222f"))
    painter.fillPath(tile, QBrush(gradient))

    # Incoming white beam.
    beam = QPen(QColor("#f8fafc"), 9, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
    painter.setPen(beam)
    painter.drawLine(QPointF(32, 156), QPointF(80, 142))

    # Prism.
    prism = QPolygonF([QPointF(96, 70), QPointF(176, 196), QPointF(66, 196)])
    painter.setPen(QPen(QColor("#e2e8f0"), 6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                        Qt.PenJoinStyle.RoundJoin))
    painter.setBrush(QColor(255, 255, 255, 38))
    painter.drawPolygon(prism)

    # Spectrum fan leaving the prism.
    for index, colour in enumerate(SPECTRUM):
        y_end = 78 + index * 17
        painter.setPen(QPen(QColor(colour), 8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.drawLine(QPointF(149, 150), QPointF(226, y_end))

    painter.end()
    return image


def png_bytes(image: QImage) -> bytes:
    data = QByteArray()
    buffer = QBuffer(data)
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    image.save(buffer, "PNG")
    return bytes(data)


def write_ico(path: Path, images: dict[int, bytes]) -> None:
    count = len(images)
    header = struct.pack("<HHH", 0, 1, count)
    offset = 6 + 16 * count
    entries, blobs = b"", b""
    for size, blob in images.items():
        dim = 0 if size >= 256 else size
        entries += struct.pack("<BBBBHHII", dim, dim, 0, 0, 1, 32, len(blob), offset)
        blobs += blob
        offset += len(blob)
    path.write_bytes(header + entries + blobs)


def main() -> None:
    app = QGuiApplication(sys.argv[:1] + ["-platform", "offscreen"])
    ASSETS.mkdir(exist_ok=True)
    pngs = {size: png_bytes(draw(size)) for size in SIZES}
    (ASSETS / "logo.png").write_bytes(pngs[256])
    write_ico(ASSETS / "spectrasoft.ico", pngs)
    print("wrote", ASSETS / "logo.png", "and", ASSETS / "spectrasoft.ico")
    del app


if __name__ == "__main__":
    main()
