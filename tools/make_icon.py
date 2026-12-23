"""Generate HanLaser's PNG and multi-resolution ICO using Qt."""
import struct
from pathlib import Path

from PySide6.QtCore import QBuffer, QIODevice, QPoint, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPen, QPolygon


def draw():
    image = QImage(1024, 1024, QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.transparent)
    with QPainter(image) as painter:
        painter.scale(4, 4)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#102740"))
        painter.drawRoundedRect(4, 4, 248, 248, 48, 48)
        painter.setBrush(QColor("#bcecff"))
        painter.drawRoundedRect(36, 192, 184, 25, 8, 8)
        painter.drawPolygon(QPolygon([QPoint(x, y) for x, y in
                                      [(148, 36), (220, 88), (166, 125), (130, 99)]]))
        painter.setPen(QPen(QColor("#ff475e"), 15))
        painter.drawLine(148, 112, 97, 186)
        painter.setPen(QPen(QColor("#ffcf58"), 10))
        for x, y in [(42, 158), (70, 128), (150, 163)]:
            painter.drawLine(x, y, (x + 97) // 2, (y + 186) // 2)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#fff7d7"))
        painter.drawEllipse(QPoint(97, 186), 15, 15)
    return image


def main():
    out = Path(__file__).resolve().parents[1] / "assets"
    out.mkdir(exist_ok=True)
    image = draw()
    sizes = (16, 20, 24, 32, 40, 48, 64, 128, 256)
    # ICO directory followed by one PNG payload per size.
    directory = bytearray(struct.pack("<HHH", 0, 1, len(sizes)))
    payload = bytearray()
    for size in sizes:
        buffer = QBuffer()
        buffer.open(QIODevice.OpenModeFlag.WriteOnly)
        icon = image.scaledToWidth(size, Qt.TransformationMode.SmoothTransformation)
        if not icon.save(buffer, "PNG"):
            raise OSError("PNG encoding failed")
        offset = 6 + 16 * len(sizes) + len(payload)
        directory.extend(struct.pack("<BBBBHHII", size % 256, size % 256, 0, 0,
                                     1, 32, buffer.size(), offset))
        payload.extend(bytes(buffer.data()))
    (out / "han-laser.png").write_bytes(bytes(buffer.data()))
    (out / "han-laser.ico").write_bytes(directory + payload)


if __name__ == "__main__":
    main()
