"""System tray icon and menu (Qt's own tray, so no extra thread or library)."""

from __future__ import annotations

from PyQt6.QtCore import QObject, pyqtSignal
from PyQt6.QtGui import QAction
from PyQt6.QtWidgets import QMenu, QSystemTrayIcon

from .ui.icons import make_app_icon


class Tray(QObject):
    show_panel = pyqtSignal()
    snip_now = pyqtSignal()
    pause_toggled = pyqtSignal(bool)
    history = pyqtSignal()
    settings = pyqtSignal()
    quit = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.available = QSystemTrayIcon.isSystemTrayAvailable()
        self._icon = QSystemTrayIcon(make_app_icon(), self)
        self._icon.setToolTip("SnipAI")

        menu = QMenu()
        self._menu = menu  # keep a reference so it is not garbage collected
        for text, signal in (
            ("Show panel", self.show_panel),
            ("Snip now", self.snip_now),
        ):
            action = QAction(text, menu)
            action.triggered.connect(signal)
            menu.addAction(action)
        self._pause = QAction("Pause hotkeys", menu)
        self._pause.setCheckable(True)
        self._pause.toggled.connect(self._on_pause)
        menu.addAction(self._pause)
        menu.addSeparator()
        for text, signal in (("History", self.history), ("Settings", self.settings)):
            action = QAction(text, menu)
            action.triggered.connect(signal)
            menu.addAction(action)
        menu.addSeparator()
        quit_action = QAction("Quit", menu)
        quit_action.triggered.connect(self.quit)
        menu.addAction(quit_action)

        self._icon.setContextMenu(menu)
        self._icon.activated.connect(self._on_activated)

    def show(self) -> None:
        if self.available:
            self._icon.show()

    def hide(self) -> None:
        self._icon.hide()

    def notify(self, title: str, message: str) -> None:
        if self.available:
            self._icon.showMessage(title, message, QSystemTrayIcon.MessageIcon.Information, 4000)

    def set_paused(self, paused: bool) -> None:
        self._pause.blockSignals(True)
        self._pause.setChecked(paused)
        self._pause.setText("Resume hotkeys" if paused else "Pause hotkeys")
        self._pause.blockSignals(False)

    def _on_pause(self, checked: bool) -> None:
        self._pause.setText("Resume hotkeys" if checked else "Pause hotkeys")
        self.pause_toggled.emit(checked)

    def _on_activated(self, reason) -> None:
        if reason == QSystemTrayIcon.ActivationReason.Trigger:
            self.show_panel.emit()
