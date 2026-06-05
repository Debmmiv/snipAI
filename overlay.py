from PyQt6.QtWidgets import QWidget, QApplication
from PyQt6.QtCore import Qt, QRect, QPoint
from PyQt6.QtGui import QPainter, QColor, QPen

class SnipOverlay(QWidget):
    def __init__(self, callback):
        super().__init__()
        # callback is the function we call when user finishes selecting
        self.callback = callback
        self.start_point = None
        self.end_point = None
        self.is_drawing = False

        # Make it transparent and always on top
        # Tool flag prevents it from showing in taskbar and helps it appear above other windows
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint |
            Qt.WindowType.WindowStaysOnTopHint |
            Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)

        # Make the window cover the whole screen (set geometry AFTER flags)
        screen = QApplication.primaryScreen().geometry()
        self.setGeometry(screen)

        # Change cursor to crosshair
        self.setCursor(Qt.CursorShape.CrossCursor)

        self.showFullScreen()
        self.activateWindow()
        self.raise_()

    def mousePressEvent(self, event):
        # Record where the user started clicking
        self.start_point = event.pos()
        self.is_drawing = True

    def mouseMoveEvent(self, event):
        # Update the rectangle as they drag
        if self.is_drawing:
            self.end_point = event.pos()
            self.update()  # redraws the overlay

    def mouseReleaseEvent(self, event):
        # User let go - we have our selection
        self.end_point = event.pos()
        self.is_drawing = False
        self.close()

        # Send the coordinates back to main
        if self.start_point and self.end_point:
            self.callback(
                self.start_point.x(), self.start_point.y(),
                self.end_point.x(), self.end_point.y()
            )

    def paintEvent(self, event):
        painter = QPainter(self)

        # Draw a semi-transparent dark overlay over everything
        painter.fillRect(self.rect(), QColor(0, 0, 0, 80))

        # Draw the selected rectangle in bright red
        if self.start_point and self.end_point:
            rect = QRect(self.start_point, self.end_point)
            pen = QPen(QColor(255, 0, 0), 2)
            painter.setPen(pen)
            painter.fillRect(rect, QColor(255, 255, 255, 30))
            painter.drawRect(rect)

    def keyPressEvent(self, event):
        # Let user press Escape to cancel
        if event.key() == Qt.Key.Key_Escape:
            self.close()