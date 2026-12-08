"""Browse, copy and delete past snips."""

from __future__ import annotations

from datetime import datetime

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QGuiApplication
from PyQt6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QTextBrowser,
    QVBoxLayout,
)

from ..history import HistoryStore
from ..prompts import MODES
from . import styles


class HistoryDialog(QDialog):
    def __init__(self, store: HistoryStore, enabled: bool, parent=None):
        super().__init__(parent)
        self.setWindowTitle("SnipAI history")
        self.setStyleSheet(styles.APP_QSS)
        self.resize(720, 460)
        self._store = store

        self.list = QListWidget()
        self.list.setMaximumWidth(280)
        self.detail = QTextBrowser()
        self.copy_btn = QPushButton("Copy")
        self.delete_btn = QPushButton("Delete")
        self.clear_btn = QPushButton("Clear all")
        self.clear_btn.setObjectName("danger")
        close_btn = QPushButton("Close")

        body = QHBoxLayout()
        body.addWidget(self.list)
        body.addWidget(self.detail, 1)
        buttons = QHBoxLayout()
        buttons.addWidget(self.copy_btn)
        buttons.addWidget(self.delete_btn)
        buttons.addWidget(self.clear_btn)
        buttons.addStretch(1)
        buttons.addWidget(close_btn)

        root = QVBoxLayout(self)
        if not enabled:
            note = QLabel("History is turned off in Settings. New snips are not being saved.")
            note.setObjectName("note")
            root.addWidget(note)
        root.addLayout(body, 1)
        root.addLayout(buttons)

        self.list.currentItemChanged.connect(self._show_current)
        self.copy_btn.clicked.connect(self._copy)
        self.delete_btn.clicked.connect(self._delete)
        self.clear_btn.clicked.connect(self._clear)
        close_btn.clicked.connect(self.accept)
        self._reload()

    def _reload(self) -> None:
        self.list.clear()
        for entry in self._store.list(limit=500):
            when = datetime.fromtimestamp(entry.created_at).strftime("%b %d, %H:%M")
            label = MODES[entry.mode].label if entry.mode in MODES else entry.mode
            first_line = entry.summary.strip().splitlines()[0][:48] if entry.summary.strip() else ""
            item = QListWidgetItem(f"{when} · {label}\n{first_line}")
            item.setData(Qt.ItemDataRole.UserRole, entry.id)
            self.list.addItem(item)
        has_items = self.list.count() > 0
        self.copy_btn.setEnabled(has_items)
        self.delete_btn.setEnabled(has_items)
        self.clear_btn.setEnabled(has_items)
        if has_items:
            self.list.setCurrentRow(0)
        else:
            self.detail.setMarkdown("*No saved snips yet.*")

    def _current_entry(self):
        item = self.list.currentItem()
        return self._store.get(item.data(Qt.ItemDataRole.UserRole)) if item else None

    def _show_current(self, *_):
        entry = self._current_entry()
        if entry is None:
            return
        text = entry.summary
        if entry.source_text:
            text += "\n\n---\n\n**Captured text**\n\n" + entry.source_text
        self.detail.setMarkdown(text)

    def _copy(self) -> None:
        entry = self._current_entry()
        if entry:
            QGuiApplication.clipboard().setText(entry.summary)

    def _delete(self) -> None:
        entry = self._current_entry()
        if entry:
            self._store.delete(entry.id)
            self._reload()

    def _clear(self) -> None:
        answer = QMessageBox.question(self, "Clear history", "Delete every saved snip?")
        if answer == QMessageBox.StandardButton.Yes:
            self._store.clear()
            self._reload()
