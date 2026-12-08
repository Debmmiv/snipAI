"""Settings window. Returns a new Settings object plus what to do with the API key."""

from __future__ import annotations

import logging
import threading
from dataclasses import replace

from PyQt6.QtCore import pyqtSignal
from PyQt6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
)

from .. import config
from ..ai.client import GeminiClient, GeminiError
from ..config import OCR_ENGINES, Settings
from ..hotkey import validate_hotkey
from ..prompts import MODES
from . import styles

log = logging.getLogger(__name__)

LANGUAGES = ["Same as source", "English", "Spanish", "French", "German", "Portuguese",
             "Italian", "Japanese", "Korean", "Chinese", "Filipino"]
KEY_HELP = "Free key: https://aistudio.google.com/apikey"


class SettingsDialog(QDialog):
    models_loaded = pyqtSignal(list)
    models_failed = pyqtSignal(str)

    def __init__(self, settings: Settings, key_source: str | None, message: str = "", parent=None):
        super().__init__(parent)
        self.setWindowTitle("SnipAI settings")
        self.setStyleSheet(styles.APP_QSS)
        self.setMinimumWidth(480)
        self._settings = settings
        self._key_source = key_source

        root = QVBoxLayout(self)
        if message:
            banner = QLabel(message)
            banner.setWordWrap(True)
            banner.setStyleSheet(f"color: {styles.ACCENT};")
            root.addWidget(banner)

        form = QFormLayout()
        root.addLayout(form)

        # --- API
        self.key_edit = QLineEdit()
        self.key_edit.setEchoMode(QLineEdit.EchoMode.Password)
        placeholders = {
            "keyring": "A key is saved in Windows Credential Manager (leave blank to keep it)",
            "env": "Using GEMINI_API_KEY from the environment (it takes precedence)",
        }
        self.key_edit.setPlaceholderText(placeholders.get(key_source or "", "Paste your Gemini API key"))
        self.remove_key = QCheckBox("Remove the saved key")
        self.remove_key.setEnabled(key_source == "keyring")
        key_help = QLabel(KEY_HELP)
        key_help.setObjectName("note")
        form.addRow("API key", self.key_edit)
        form.addRow("", self.remove_key)
        form.addRow("", key_help)

        self.model_box = QComboBox()
        self.model_box.setEditable(True)
        self.model_box.addItem(settings.model)
        self.model_box.setCurrentText(settings.model)
        self.fetch_btn = QPushButton("Fetch models")
        model_row = QHBoxLayout()
        model_row.addWidget(self.model_box, 1)
        model_row.addWidget(self.fetch_btn)
        form.addRow("Model", model_row)

        # --- behaviour
        self.mode_box = QComboBox()
        self.direct_mode_box = QComboBox()
        for mode_id, mode in MODES.items():
            self.mode_box.addItem(mode.label, mode_id)
            self.direct_mode_box.addItem(mode.label, mode_id)
        self.mode_box.setCurrentIndex(self.mode_box.findData(settings.mode))
        self.direct_mode_box.setCurrentIndex(self.direct_mode_box.findData(settings.direct_mode))
        self.language_box = QComboBox()
        self.language_box.setEditable(True)
        self.language_box.addItems(LANGUAGES)
        self.language_box.setCurrentText("Same as source" if settings.language.lower() == "same" else settings.language)
        form.addRow("Default mode", self.mode_box)
        form.addRow("Answer language", self.language_box)

        self.hotkey_edit = QLineEdit(settings.hotkey)
        self.direct_hotkey_edit = QLineEdit(settings.direct_hotkey)
        self.direct_hotkey_edit.setPlaceholderText("Leave empty to disable")
        direct_row = QHBoxLayout()
        direct_row.addWidget(self.direct_hotkey_edit, 1)
        direct_row.addWidget(self.direct_mode_box)
        form.addRow("Snip hotkey", self.hotkey_edit)
        form.addRow("Direct hotkey + mode", direct_row)

        # --- OCR
        self.ocr_box = QComboBox()
        for engine in OCR_ENGINES:
            self.ocr_box.addItem(engine, engine)
        self.ocr_box.setCurrentIndex(self.ocr_box.findData(settings.ocr_engine))
        self.fallback_check = QCheckBox("Send the image when no text is found")
        self.fallback_check.setChecked(settings.fallback_to_image)
        form.addRow("OCR engine", self.ocr_box)
        form.addRow("", self.fallback_check)

        # --- history
        self.history_check = QCheckBox("Keep a local history of summaries")
        self.history_check.setChecked(settings.history_enabled)
        self.source_check = QCheckBox("Also store the captured text in history")
        self.source_check.setChecked(settings.history_store_source_text)
        self.max_entries = QSpinBox()
        self.max_entries.setRange(1, 10000)
        self.max_entries.setValue(settings.history_max_entries)
        self.max_days = QSpinBox()
        self.max_days.setRange(1, 3650)
        self.max_days.setValue(settings.history_max_days)
        form.addRow("History", self.history_check)
        form.addRow("", self.source_check)
        form.addRow("Keep at most", self.max_entries)
        form.addRow("Keep for (days)", self.max_days)

        self.startup_check = QCheckBox("Start SnipAI when Windows starts")
        self.startup_check.setChecked(settings.start_with_windows)
        form.addRow("Startup", self.startup_check)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)

        self.fetch_btn.clicked.connect(self._fetch_models)
        self.models_loaded.connect(self._on_models)
        self.models_failed.connect(self._on_models_failed)

    # ---- results

    def values(self) -> tuple[Settings, str | None]:
        """(new settings, key action). Key action: None keep, '' remove, other = save."""
        language = self.language_box.currentText().strip()
        new = replace(
            self._settings,
            model=self.model_box.currentText().strip(),
            mode=str(self.mode_box.currentData()),
            direct_mode=str(self.direct_mode_box.currentData()),
            language="same" if language.lower() in ("", "same as source", "same") else language,
            hotkey=self.hotkey_edit.text(),
            direct_hotkey=self.direct_hotkey_edit.text(),
            ocr_engine=str(self.ocr_box.currentData()),
            fallback_to_image=self.fallback_check.isChecked(),
            history_enabled=self.history_check.isChecked(),
            history_store_source_text=self.source_check.isChecked(),
            history_max_entries=self.max_entries.value(),
            history_max_days=self.max_days.value(),
            start_with_windows=self.startup_check.isChecked(),
        ).sanitized()
        typed = self.key_edit.text().strip()
        if typed:
            return new, typed
        if self.remove_key.isChecked():
            return new, ""
        return new, None

    def accept(self) -> None:
        hotkey = self.hotkey_edit.text().strip().lower()
        direct = self.direct_hotkey_edit.text().strip().lower()
        problem = None
        if not hotkey or not validate_hotkey(hotkey):
            problem = "The snip hotkey is empty or not a valid key combination (example: ctrl+alt+s)."
        elif direct and not validate_hotkey(direct):
            problem = "The direct hotkey is not a valid key combination (example: ctrl+alt+e)."
        elif direct and direct == hotkey:
            problem = "The two hotkeys must be different."
        elif not self.model_box.currentText().strip():
            problem = "Choose a model."
        if problem:
            QMessageBox.warning(self, "Check your settings", problem)
            return
        super().accept()

    # ---- fetch models (runs the network call off the UI thread)

    def _fetch_models(self) -> None:
        key = self.key_edit.text().strip() or config.get_api_key()
        if not key:
            QMessageBox.information(self, "API key needed", "Enter an API key first, then fetch models.")
            return
        self.fetch_btn.setEnabled(False)
        self.fetch_btn.setText("Fetching…")
        model = self.model_box.currentText().strip() or config.DEFAULT_MODEL

        def work() -> None:
            try:
                names = GeminiClient(key, model).list_models()
                self.models_loaded.emit(names)
            except GeminiError as exc:
                self._safe_emit_failed(exc.user_message)
            except RuntimeError:
                pass  # dialog was closed while the request was running
            except Exception as exc:  # noqa: BLE001
                log.exception("Fetching models failed")
                self._safe_emit_failed(str(exc))

        threading.Thread(target=work, daemon=True).start()

    def _safe_emit_failed(self, message: str) -> None:
        try:
            self.models_failed.emit(message)
        except RuntimeError:
            pass

    def _on_models(self, names: list) -> None:
        self.fetch_btn.setEnabled(True)
        self.fetch_btn.setText("Fetch models")
        current = self.model_box.currentText()
        self.model_box.clear()
        self.model_box.addItems([str(n) for n in names])
        self.model_box.setCurrentText(current)

    def _on_models_failed(self, message: str) -> None:
        self.fetch_btn.setEnabled(True)
        self.fetch_btn.setText("Fetch models")
        QMessageBox.warning(self, "Could not fetch models", message)
