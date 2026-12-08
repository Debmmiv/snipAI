"""The app icon, drawn in code so no image files need to be bundled."""

from PyQt6.QtCore import QRect, Qt
from PyQt6.QtGui import QColor, QFont, QIcon, QPainter, QPixmap

from . import styles


def make_app_icon() -> QIcon:
    pixmap = QPixmap(64, 64)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(styles.BG))
    painter.drawRoundedRect(0, 0, 64, 64, 14, 14)
    painter.setBrush(QColor(styles.ACCENT))
    painter.drawRoundedRect(12, 12, 40, 40, 9, 9)
    painter.setPen(QColor(styles.BG))
    painter.setFont(QFont("Segoe UI", 22, QFont.Weight.Bold))
    painter.drawText(QRect(12, 12, 40, 40), Qt.AlignmentFlag.AlignCenter, "S")
    painter.end()
    return QIcon(pixmap)
