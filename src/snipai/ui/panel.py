"""The always-on-top side panel: mode picker, streaming answer, follow-ups and actions."""

from __future__ import annotations

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QGuiApplication
from PyQt6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from . import styles


class SidePanel(QWidget):
    snip_clicked = pyqtSignal()
    history_clicked = pyqtSignal()
    settings_clicked = pyqtSignal()
    quit_clicked = pyqtSignal()
    mode_changed = pyqtSignal(str)
    rerun_requested = pyqtSignal(str)  # mode id
    cancel_requested = pyqtSignal()
    followup_submitted = pyqtSignal(str)

    def __init__(self, modes: list[tuple[str, str]], current_mode: str):
        super().__init__()
        self.setWindowTitle("SnipAI")
        self.setObjectName("Panel")
        self.setWindowFlags(Qt.WindowType.Tool | Qt.WindowType.WindowStaysOnTopHint)
        self.setStyleSheet(styles.APP_QSS)
        self.setMinimumSize(340, 480)
        self.resize(390, 640)

        self._busy = False
        self._has_session = False
        self._has_capture = False  # the controller still holds the last capture
        self._base = ""  # rendered text from earlier turns of this conversation
        self._latest = ""  # the answer currently being received
        self._source_text = ""

        root = QVBoxLayout(self)
        root.setContentsMargins(12, 12, 12, 12)
        root.setSpacing(8)

        title = QLabel("SnipAI")
        title.setObjectName("title")
        self.snip_btn = QPushButton("Snip")
        self.snip_btn.setObjectName("primary")
        self.history_btn = QPushButton("History")
        self.settings_btn = QPushButton("Settings")
        self.hide_btn = QPushButton("Hide")
        self.quit_btn = QPushButton("Quit")
        top = QHBoxLayout()
        top.addWidget(title)
        top.addStretch(1)
        for b in (self.snip_btn, self.history_btn, self.settings_btn, self.hide_btn, self.quit_btn):
            top.addWidget(b)
        root.addLayout(top)

        self.mode_box = QComboBox()
        for mode_id, label in modes:
            self.mode_box.addItem(label, mode_id)
        self._select_mode(current_mode)
        self.rerun_btn = QPushButton("Re-run")
        self.rerun_btn.setEnabled(False)
        mode_row = QHBoxLayout()
        mode_row.addWidget(QLabel("Mode"))
        mode_row.addWidget(self.mode_box, 1)
        mode_row.addWidget(self.rerun_btn)
        root.addLayout(mode_row)

        self.status = QLabel("")
        self.status.setObjectName("status")
        self.status.setWordWrap(True)
        self.cancel_btn = QPushButton("Cancel")
        self.cancel_btn.setObjectName("danger")
        self.cancel_btn.hide()
        status_row = QHBoxLayout()
        status_row.addWidget(self.status, 1)
        status_row.addWidget(self.cancel_btn)
        root.addLayout(status_row)

        self.view = QTextBrowser()
        self.view.setOpenExternalLinks(True)
        root.addWidget(self.view, 1)

        self.followup = QLineEdit()
        self.followup.setPlaceholderText("Ask a follow-up…")
        self.followup.setEnabled(False)
        self.send_btn = QPushButton("Send")
        self.send_btn.setEnabled(False)
        follow_row = QHBoxLayout()
        follow_row.addWidget(self.followup, 1)
        follow_row.addWidget(self.send_btn)
        root.addLayout(follow_row)

        self.copy_answer_btn = QPushButton("Copy answer")
        self.copy_text_btn = QPushButton("Copy extracted text")
        self.copy_answer_btn.setEnabled(False)
        self.copy_text_btn.setEnabled(False)
        bottom = QHBoxLayout()
        bottom.addWidget(self.copy_answer_btn)
        bottom.addWidget(self.copy_text_btn)
        root.addLayout(bottom)

        self.snip_btn.clicked.connect(self.snip_clicked)
        self.history_btn.clicked.connect(self.history_clicked)
        self.settings_btn.clicked.connect(self.settings_clicked)
        self.hide_btn.clicked.connect(self.hide)
        self.quit_btn.clicked.connect(self.quit_clicked)
        self.cancel_btn.clicked.connect(self.cancel_requested)
        self.rerun_btn.clicked.connect(lambda: self.rerun_requested.emit(self.current_mode()))
        self.mode_box.currentIndexChanged.connect(lambda _: self.mode_changed.emit(self.current_mode()))
        self.send_btn.clicked.connect(self._submit_followup)
        self.followup.returnPressed.connect(self._submit_followup)
        self.copy_answer_btn.clicked.connect(lambda: self._copy(self._latest))
        self.copy_text_btn.clicked.connect(lambda: self._copy(self._source_text))

    # ---- public API used by the controller

    def current_mode(self) -> str:
        return str(self.mode_box.currentData())

    def set_mode(self, mode_id: str) -> None:
        self._select_mode(mode_id)

    def set_idle_hint(self, text: str) -> None:
        if not self._busy:
            self.status.setObjectName("status")
            self.status.setStyleSheet("")
            self.status.setText(text)

    def show_and_raise(self) -> None:
        screen = QGuiApplication.primaryScreen()
        if screen is not None and not self.isVisible():
            area = screen.availableGeometry()
            self.resize(self.width(), min(self.height(), max(480, area.height() - 80)))
            self.move(area.right() - self.width() - 12, area.top() + 40)
        self.show()
        self.raise_()

    def begin_request(self, status: str = "Working…") -> None:
        """A fresh snip: clears the previous conversation."""
        self._base = ""
        self._latest = ""
        self._source_text = ""
        self.view.clear()
        self.copy_text_btn.setEnabled(False)
        self._set_busy(True, status)
        self._set_session(False)

    def begin_followup(self, question: str) -> None:
        self._base = self._base + self._latest
        self._base += f"\n\n---\n\n**You:** {question}\n\n"
        self._latest = ""
        self._render()
        self._set_busy(True, "Asking Gemini…")

    def set_status(self, text: str) -> None:
        self._set_text_status(text, error=False)

    def set_source_text(self, text: str) -> None:
        self._source_text = text
        self.copy_text_btn.setEnabled(bool(text))

    def append_chunk(self, text: str) -> None:
        self._latest += text
        self._render()

    def finish(self, status: str = "Done") -> None:
        self._set_busy(False, status)
        self._set_session(True)
        self.copy_answer_btn.setEnabled(True)

    def show_error(self, message: str, keep_session: bool = False) -> None:
        self._set_busy(False, "")
        self._set_text_status(message, error=True)
        self._set_session(keep_session or self._has_session)

    def cancelled(self) -> None:
        self._set_busy(False, "Cancelled")
        self._set_session(self._has_session)

    # ---- internals

    def _select_mode(self, mode_id: str) -> None:
        idx = self.mode_box.findData(mode_id)
        if idx >= 0:
            self.mode_box.blockSignals(True)
            self.mode_box.setCurrentIndex(idx)
            self.mode_box.blockSignals(False)

    def _render(self) -> None:
        self.view.setMarkdown(self._base + self._latest)
        bar = self.view.verticalScrollBar()
        bar.setValue(bar.maximum())

    def _set_text_status(self, text: str, error: bool) -> None:
        self.status.setObjectName("error" if error else "status")
        self.status.setStyleSheet(f"color: {styles.DANGER if error else styles.MUTED};")
        self.status.setText(text)

    def _set_busy(self, busy: bool, status: str) -> None:
        self._busy = busy
        self.cancel_btn.setVisible(busy)
        self.snip_btn.setEnabled(True)
        self.rerun_btn.setEnabled(not busy and self._has_capture)
        self.followup.setEnabled(not busy and self._has_session)
        self.send_btn.setEnabled(not busy and self._has_session)
        self._set_text_status(status, error=False)

    def mark_capture_available(self, available: bool) -> None:
        """The controller still holds the last capture, so Re-run / Retry make sense."""
        self._has_capture = available
        self.rerun_btn.setEnabled(available and not self._busy)

    def _set_session(self, has_session: bool) -> None:
        self._has_session = has_session
        self.followup.setEnabled(has_session and not self._busy)
        self.send_btn.setEnabled(has_session and not self._busy)

    def _submit_followup(self) -> None:
        text = self.followup.text().strip()
        if not text or self._busy or not self._has_session:
            return
        self.followup.clear()
        self.followup_submitted.emit(text)

    @staticmethod
    def _copy(text: str) -> None:
        if text:
            QGuiApplication.clipboard().setText(text)

    def closeEvent(self, event):
        event.ignore()  # closing the window hides it; the app keeps running in the tray
        self.hide()
