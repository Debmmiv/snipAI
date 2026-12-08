"""Application controller: wires the hotkey, tray, overlay, panel and background worker together.

All Qt objects live on the main thread. Work that can block (OCR, network) runs on a worker
thread and reports back through `_Bridge` signals, each tagged with a request id so answers to
superseded requests are dropped.
"""

from __future__ import annotations

import logging
import logging.handlers
import os
import sys
import threading
from dataclasses import replace
from typing import Callable

from PIL import Image
from PyQt6.QtCore import QObject, QTimer, pyqtSignal
from PyQt6.QtGui import QGuiApplication
from PyQt6.QtWidgets import QApplication, QDialog, QMessageBox

from . import autostart, capture, config
from .ai.client import Cancelled, GeminiClient, GeminiError
from .capture import MonitorRect, ScreenSpec
from .config import Settings
from .history import HistoryStore
from .hotkey import HotkeyManager
from .pipeline import NoTextError, Pipeline, SnipSession
from .prompts import MODES
from .state import Request, SnipState
from .tray import Tray
from .ui import styles
from .ui.history_dialog import HistoryDialog
from .ui.icons import make_app_icon
from .ui.overlay import SnipOverlay
from .ui.panel import SidePanel
from .ui.settings_dialog import SettingsDialog

log = logging.getLogger("snipai")

PANEL_HIDE_DELAY_MS = 180  # give Windows time to repaint without the panel before grabbing
TRAY_MENU_DELAY_MS = 220

PRIVACY_TEXT = (
    "SnipAI reads the text inside the area you select on this PC (OCR) and sends only that "
    "text to Google's Gemini API to be summarized. If no text is found, it sends the image of "
    "your selection instead. The 'Extract text' mode stays on your PC.\n\n"
    "On the free Gemini tier, Google may use what you send to improve its products. Avoid "
    "snipping passwords, private messages or confidential documents unless you are on a paid "
    "tier.\n\n"
    "SnipAI never saves screenshots. History keeps summaries only, on this PC, and can be turned "
    "off in Settings."
)


class _Bridge(QObject):
    """Carries results from the worker thread to the main thread."""

    status = pyqtSignal(int, str)
    source = pyqtSignal(int, str)
    chunk = pyqtSignal(int, str)
    done = pyqtSignal(int, object, str)  # request id, SnipSession, "first" | "followup"
    failed = pyqtSignal(int, str)


def format_hotkey(combo: str) -> str:
    return "+".join(part.strip().capitalize() for part in combo.split("+") if part.strip())


class SnipAIApp(QObject):
    hotkey_pressed = pyqtSignal(str)  # emitted from the keyboard thread; "" = use current mode

    def __init__(self, qt_app: QApplication):
        super().__init__()
        self.qt = qt_app
        self.settings = Settings.load()
        self.history = HistoryStore(config.history_path())
        self.state = SnipState()
        self.hotkeys = HotkeyManager()
        self.bridge = _Bridge()

        self.session: SnipSession | None = None
        self.last_capture: Image.Image | None = None

        self._overlays: list[SnipOverlay] = []
        self._shots: list[capture.MonitorShot] = []
        self._mapping: dict[int, int] = {}
        self._pending_mode = self.settings.mode
        self._panel_was_visible = False
        self._modal_open = False
        self._quitting = False

        self.panel = SidePanel([(m.id, m.label) for m in MODES.values()], self.settings.mode)
        self.tray = Tray(self)

        self.hotkey_pressed.connect(self.request_snip)
        self.bridge.status.connect(self._on_status)
        self.bridge.source.connect(self._on_source)
        self.bridge.chunk.connect(self._on_chunk)
        self.bridge.done.connect(self._on_done)
        self.bridge.failed.connect(self._on_failed)

        self.panel.snip_clicked.connect(lambda: self._delayed_snip(PANEL_HIDE_DELAY_MS))
        self.panel.history_clicked.connect(self.open_history)
        self.panel.settings_clicked.connect(self.open_settings)
        self.panel.quit_clicked.connect(self.quit_app)
        self.panel.mode_changed.connect(self._on_mode_changed)
        self.panel.rerun_requested.connect(self._on_rerun)
        self.panel.cancel_requested.connect(self._on_cancel_clicked)
        self.panel.followup_submitted.connect(self._on_followup)

        self.tray.show_panel.connect(self.panel.show_and_raise)
        self.tray.snip_now.connect(lambda: self._delayed_snip(TRAY_MENU_DELAY_MS))
        self.tray.pause_toggled.connect(self._on_pause)
        self.tray.history.connect(self.open_history)
        self.tray.settings.connect(self.open_settings)
        self.tray.quit.connect(self.quit_app)

    # ------------------------------------------------------------------ startup / shutdown

    def start(self) -> bool:
        if not self.settings.privacy_acknowledged and not self._show_privacy_notice():
            return False
        if not self.tray.available:
            log.warning("No system tray available; use the panel's Quit button")
        self.tray.show()
        self._apply_hotkeys()
        self._prune_history()
        self.panel.mark_capture_available(False)
        self._update_hint()
        self.panel.show_and_raise()
        if not config.get_api_key():
            QTimer.singleShot(
                300,
                lambda: self.open_settings(
                    "Welcome! Paste a Gemini API key to get started. It is saved in Windows "
                    "Credential Manager, not in a file."
                ),
            )
        return True

    def quit_app(self) -> None:
        if self._quitting:
            return
        self._quitting = True
        self.state.shutdown()
        self._close_overlays()
        self.hotkeys.clear()
        self.tray.hide()
        self.panel.hide()
        self.qt.quit()

    # ------------------------------------------------------------------ snipping

    def _delayed_snip(self, delay_ms: int) -> None:
        QTimer.singleShot(delay_ms, self.request_snip)

    def request_snip(self, mode_override: str = "") -> None:
        if self._quitting or self._modal_open:
            return
        if not self._ensure_ready():
            return
        if not self.state.begin_selection():
            return  # a selection is already open (double trigger)
        self._pending_mode = mode_override if mode_override in MODES else self.settings.mode
        self._panel_was_visible = self.panel.isVisible()
        if self._panel_was_visible:
            self.panel.hide()  # so the panel cannot end up in the frozen screenshot
            QTimer.singleShot(PANEL_HIDE_DELAY_MS, self._begin_capture)
        else:
            self._begin_capture()

    def _ensure_ready(self) -> bool:
        if not config.get_api_key():
            self.open_settings("Add your Gemini API key to start snipping.")
            return bool(config.get_api_key())
        return True

    def _begin_capture(self) -> None:
        try:
            self._shots = capture.grab_monitors()
            screens = QGuiApplication.screens()
            specs = [
                ScreenSpec(s.geometry().x(), s.geometry().y(), s.geometry().width(),
                           s.geometry().height(), s.devicePixelRatio())
                for s in screens
            ]
            rects = [MonitorRect(m.left, m.top, m.width, m.height) for m in self._shots]
            matches = capture.match_screens_to_monitors(specs, rects)
            for i, screen in enumerate(screens):
                j = matches[i]
                if j is None:
                    continue
                overlay = SnipOverlay(i, screen, self._shots[j].image)
                overlay.selection_made.connect(self._on_selection)
                overlay.cancelled.connect(self._on_selection_cancelled)
                self._mapping[i] = j
                self._overlays.append(overlay)
            if not self._overlays:
                raise RuntimeError("No screen could be matched for capture")
            for overlay in self._overlays:
                overlay.present()
        except Exception as exc:  # noqa: BLE001 - never leave the app stuck in "selecting"
            log.exception("Could not start the selection")
            self._finish_selection()
            self._restore_panel()
            self.panel.show_and_raise()
            self.panel.show_error(f"Could not capture the screen: {exc}")

    def _on_selection(self, index: int, rect, size) -> None:
        if not self.state.selecting:
            return
        image = None
        try:
            shot = self._shots[self._mapping[index]]
            image = capture.crop_logical(
                shot.image,
                (rect.left(), rect.top(), rect.right() + 1, rect.bottom() + 1),
                (size.width(), size.height()),
            )
            if image is not None:
                image = image.copy()  # detach from the full-monitor picture so that can be freed
        except Exception:  # noqa: BLE001
            log.exception("Cropping the selection failed")
        self._finish_selection()
        if image is None:
            self._restore_panel()
            return
        self._start_request(image, self._pending_mode)

    def _on_selection_cancelled(self) -> None:
        if not self.state.selecting:
            return
        self._finish_selection()
        self._restore_panel()

    def _finish_selection(self) -> None:
        """Runs on every exit path (done, cancelled, failed) so the hotkey always works again."""
        self._close_overlays()
        self._shots = []
        self._mapping = {}
        self.state.end_selection()

    def _close_overlays(self) -> None:
        overlays, self._overlays = self._overlays, []
        for overlay in overlays:
            overlay.close()

    def _restore_panel(self) -> None:
        if self._panel_was_visible:
            self.panel.show_and_raise()

    # ------------------------------------------------------------------ requests

    def _pipeline(self) -> Pipeline:
        settings = self.settings

        def make_client() -> GeminiClient:
            return GeminiClient(config.get_api_key(), settings.model, timeout=settings.request_timeout)

        return Pipeline(settings, make_client)

    def _start_request(self, image: Image.Image, mode: str) -> None:
        self.last_capture = image
        self.session = None
        req = self.state.new_request()
        self.panel.mark_capture_available(True)
        self.panel.begin_request("Working…")
        self.panel.show_and_raise()
        pipeline = self._pipeline()

        def target(r: Request) -> None:
            session = pipeline.start(
                image,
                mode,
                cancel=r.cancel,
                on_status=lambda t: self.bridge.status.emit(r.id, t),
                on_source=lambda t: self.bridge.source.emit(r.id, t),
                on_chunk=lambda t: self.bridge.chunk.emit(r.id, t),
            )
            self.bridge.done.emit(r.id, session, "first")

        self._run_worker(req, target)

    def _on_followup(self, question: str) -> None:
        session = self.session
        if session is None:
            return
        req = self.state.new_request()
        self.panel.begin_followup(question)
        pipeline = self._pipeline()

        def target(r: Request) -> None:
            pipeline.follow_up(
                session,
                question,
                cancel=r.cancel,
                on_status=lambda t: self.bridge.status.emit(r.id, t),
                on_chunk=lambda t: self.bridge.chunk.emit(r.id, t),
            )
            self.bridge.done.emit(r.id, session, "followup")

        self._run_worker(req, target)

    def _on_rerun(self, mode: str) -> None:
        if self.last_capture is not None:
            self._start_request(self.last_capture, mode)

    def _on_cancel_clicked(self) -> None:
        self.state.cancel_request()
        self.panel.cancelled()

    def _run_worker(self, req: Request, target: Callable[[Request], None]) -> None:
        def work() -> None:
            try:
                target(req)
            except Cancelled:
                log.info("Request %s cancelled", req.id)
            except NoTextError as exc:
                self.bridge.failed.emit(req.id, str(exc))
            except GeminiError as exc:
                log.warning("Gemini error: %s", exc)
                self.bridge.failed.emit(req.id, exc.user_message)
            except Exception as exc:  # noqa: BLE001
                log.exception("Unexpected error in request %s", req.id)
                self.bridge.failed.emit(req.id, f"Something went wrong: {exc}")

        threading.Thread(target=work, daemon=True, name=f"snip-{req.id}").start()

    # ---- results (main thread; stale request ids are ignored)

    def _on_status(self, rid: int, text: str) -> None:
        if self.state.is_current(rid):
            self.panel.set_status(text)

    def _on_source(self, rid: int, text: str) -> None:
        if self.state.is_current(rid):
            self.panel.set_source_text(text)

    def _on_chunk(self, rid: int, text: str) -> None:
        if self.state.is_current(rid):
            self.panel.append_chunk(text)

    def _on_done(self, rid: int, session: SnipSession, kind: str) -> None:
        if not self.state.finish(rid):
            return
        self.session = session
        local_only = kind == "first" and session.mode == "extract" and not session.used_image
        self.panel.finish("Extracted on this PC. Nothing was sent." if local_only else "Done")
        if kind == "first" and self.settings.history_enabled and session.answer:
            try:
                source = session.source_text if self.settings.history_store_source_text else None
                self.history.add(session.mode, session.answer, source)
                self._prune_history()
            except Exception:  # noqa: BLE001
                log.exception("Could not save to history")

    def _on_failed(self, rid: int, message: str) -> None:
        if self.state.finish(rid):
            self.panel.show_error(message)

    # ------------------------------------------------------------------ settings & dialogs

    def _on_mode_changed(self, mode: str) -> None:
        if mode in MODES and mode != self.settings.mode:
            self.settings = replace(self.settings, mode=mode)
            self._save_settings()

    def _save_settings(self) -> None:
        try:
            self.settings.save()
        except OSError:
            log.exception("Could not save settings")

    def open_settings(self, message: str = "") -> None:
        if self._modal_open:
            return
        self._modal_open = True
        try:
            dialog = SettingsDialog(self.settings, config.api_key_source(), message)
            if dialog.exec() != QDialog.DialogCode.Accepted:
                return
            new, key_action = dialog.values()
            if key_action is not None:
                try:
                    config.set_api_key(key_action)
                except config.KeyStoreError as exc:
                    QMessageBox.warning(None, "API key not saved", str(exc))
            old, self.settings = self.settings, new
            self._save_settings()
            if new.start_with_windows != old.start_with_windows:
                try:
                    autostart.set_enabled(new.start_with_windows)
                except Exception as exc:  # noqa: BLE001
                    log.exception("Could not change start-with-Windows")
                    QMessageBox.warning(None, "Startup setting not changed", str(exc))
            self.panel.set_mode(new.mode)
            self._apply_hotkeys()
            self._prune_history()
            self._update_hint()
        finally:
            self._modal_open = False

    def open_history(self) -> None:
        if self._modal_open:
            return
        self._modal_open = True
        try:
            HistoryDialog(self.history, self.settings.history_enabled).exec()
        finally:
            self._modal_open = False

    def _show_privacy_notice(self) -> bool:
        self._modal_open = True
        try:
            box = QMessageBox()
            box.setWindowTitle("Before you start")
            box.setIcon(QMessageBox.Icon.Information)
            box.setText(PRIVACY_TEXT)
            box.setStandardButtons(QMessageBox.StandardButton.Ok | QMessageBox.StandardButton.Cancel)
            box.button(QMessageBox.StandardButton.Ok).setText("I understand")
            box.button(QMessageBox.StandardButton.Cancel).setText("Quit")
            if box.exec() != QMessageBox.StandardButton.Ok:
                return False
        finally:
            self._modal_open = False
        self.settings = replace(self.settings, privacy_acknowledged=True)
        self._save_settings()
        return True

    # ------------------------------------------------------------------ hotkeys

    def _apply_hotkeys(self) -> None:
        s = self.settings
        bindings: dict[str, Callable[[], None]] = {s.hotkey: lambda: self.hotkey_pressed.emit("")}
        if s.direct_hotkey:
            bindings[s.direct_hotkey] = lambda mode=s.direct_mode: self.hotkey_pressed.emit(mode)
        failed = self.hotkeys.set_bindings(bindings)
        if failed:
            self.tray.notify("SnipAI", f"Could not register: {', '.join(failed)}. Change it in Settings.")

    def _on_pause(self, paused: bool) -> None:
        if paused:
            self.hotkeys.pause()
        else:
            failed = self.hotkeys.resume()
            if failed:
                self.tray.notify("SnipAI", f"Could not register: {', '.join(failed)}.")
        self._update_hint()

    def _update_hint(self) -> None:
        if self.hotkeys.paused:
            self.panel.set_idle_hint("Hotkeys are paused. Resume them from the tray menu.")
        else:
            self.panel.set_idle_hint(f"Press {format_hotkey(self.settings.hotkey)} to snip")

    def _prune_history(self) -> None:
        try:
            self.history.prune(self.settings.history_max_entries, self.settings.history_max_days)
        except Exception:  # noqa: BLE001
            log.exception("History cleanup failed")


# ---------------------------------------------------------------------- entry point


def configure_logging() -> None:
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    try:
        config.log_dir().mkdir(parents=True, exist_ok=True)
        file_handler = logging.handlers.RotatingFileHandler(
            config.log_dir() / "snipai.log", maxBytes=512_000, backupCount=3, encoding="utf-8"
        )
        file_handler.setFormatter(fmt)
        root.addHandler(file_handler)
    except OSError:
        pass
    if sys.stderr is not None:  # the windowed exe has no console
        stream = logging.StreamHandler()
        stream.setFormatter(fmt)
        root.addHandler(stream)

    def log_uncaught(exc_type, exc, tb):
        logging.getLogger("snipai").critical("Uncaught exception", exc_info=(exc_type, exc, tb))

    sys.excepthook = log_uncaught


def main() -> int:
    configure_logging()
    if sys.platform != "win32" and not os.environ.get("SNIPAI_ALLOW_NON_WINDOWS"):
        message = "SnipAI supports Windows only. Set SNIPAI_ALLOW_NON_WINDOWS=1 to try anyway."
        log.error(message)
        return 1

    qt = QApplication(sys.argv)
    qt.setApplicationName("SnipAI")
    qt.setQuitOnLastWindowClosed(False)  # the app lives in the tray
    qt.setWindowIcon(make_app_icon())
    qt.setStyleSheet(styles.APP_QSS)

    app = SnipAIApp(qt)
    if not app.start():
        return 0
    log.info("SnipAI started")
    code = qt.exec()
    app.hotkeys.clear()
    return code
