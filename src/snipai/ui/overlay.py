"""Full-screen selection overlay, one per monitor.

The overlay paints a frozen picture of its monitor (taken before any SnipAI window was shown),
so it can never appear in the capture. Selection coordinates are in logical pixels; the
controller converts them with `capture.crop_logical`.
"""

from __future__ import annotations

from PIL import Image
from PyQt6.QtCore import QPoint, QRect, QRectF, QSize, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QImage, QPainter, QPen, QScreen
from PyQt6.QtWidgets import QWidget

from ..capture import MIN_SELECTION_PX
from . import styles

HELP_TEXT = "Drag over the text to capture   ·   Esc or right-click to cancel"


def pil_to_qimage(img: Image.Image) -> QImage:
    rgba = img.convert("RGBA")
    data = rgba.tobytes("raw", "RGBA")
    qimg = QImage(data, rgba.width, rgba.height, rgba.width * 4, QImage.Format.Format_RGBA8888)
    return qimg.copy()  # detach from the Python bytes buffer


class SnipOverlay(QWidget):
    # screen index, selection (logical, screen-local), logical size of this screen
    selection_made = pyqtSignal(int, QRect, QSize)
    cancelled = pyqtSignal()

    def __init__(self, index: int, screen: QScreen, image: Image.Image):
        super().__init__(None)
        self._index = index
        self._screen = screen
        self._qimage = pil_to_qimage(image)
        self._start: QPoint | None = None
        self._end: QPoint | None = None

        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMouseTracking(True)

    def present(self) -> None:
        """Show full screen on the monitor this overlay belongs to."""
        self.create()  # make sure a native window exists so it can be moved to the screen
        handle = self.windowHandle()
        if handle is not None:
            handle.setScreen(self._screen)
        self.setGeometry(self._screen.geometry())
        self.showFullScreen()
        self.raise_()
        self.activateWindow()
        self.setFocus()

    # ---- selection

    def _selection(self) -> QRect | None:
        if self._start is None or self._end is None:
            return None
        return QRect(self._start, self._end).normalized()

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.RightButton:
            self.cancelled.emit()
            return
        if event.button() == Qt.MouseButton.LeftButton:
            self._start = event.position().toPoint()
            self._end = self._start
            self.update()

    def mouseMoveEvent(self, event):
        if self._start is not None:
            self._end = event.position().toPoint()
            self.update()

    def mouseReleaseEvent(self, event):
        if event.button() != Qt.MouseButton.LeftButton or self._start is None:
            return
        self._end = event.position().toPoint()
        rect = self._selection()
        self._start = self._end = None
        self.update()
        if rect is None or rect.width() < MIN_SELECTION_PX or rect.height() < MIN_SELECTION_PX:
            return  # a click or tiny drag: stay open so the user can try again
        self.selection_made.emit(self._index, rect, self.size())

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:
            self.cancelled.emit()
        else:
            super().keyPressEvent(event)

    # ---- painting

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.drawImage(self.rect(), self._qimage)
        painter.fillRect(self.rect(), QColor(0, 0, 0, 120))
        sel = self._selection()
        if sel is not None and sel.width() > 0 and sel.height() > 0:
            sx = self._qimage.width() / max(1, self.width())
            sy = self._qimage.height() / max(1, self.height())
            source = QRectF(sel.x() * sx, sel.y() * sy, sel.width() * sx, sel.height() * sy)
            painter.drawImage(QRectF(sel), self._qimage, source)  # selection at full brightness
            painter.setPen(QPen(QColor(styles.ACCENT), 2))
            painter.drawRect(sel)
            label = f"{round(sel.width() * sx)} × {round(sel.height() * sy)} px"
            painter.setPen(QColor(styles.TEXT))
            painter.drawText(sel.left() + 4, max(14, sel.top() - 6), label)
        else:
            painter.setPen(QColor(styles.TEXT))
            painter.drawText(self.rect().adjusted(0, 24, 0, 0), Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop, HELP_TEXT)
        painter.end()

