"""Smoke test of the controller using the Qt stub. Skipped when real PyQt6 is installed."""

import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import _bootstrap  # noqa: F401
import qt_stub

REAL_QT = qt_stub.real_qt_available()
if not REAL_QT:
    qt_stub.install()

from PIL import Image  # noqa: E402

if not REAL_QT:
    from PyQt6.QtCore import pyqtSignal  # noqa: E402
    from PyQt6.QtWidgets import QApplication  # noqa: E402

    from snipai import app as app_module  # noqa: E402
    from snipai import config  # noqa: E402
    from snipai.capture import MonitorShot  # noqa: E402
    from snipai.config import Settings  # noqa: E402
    from snipai.pipeline import NoTextError, SnipSession  # noqa: E402


class FakeRect:
    def __init__(self, x, y, w, h):
        self._v = (x, y, w, h)

    def x(self): return self._v[0]
    def y(self): return self._v[1]
    def width(self): return self._v[2]
    def height(self): return self._v[3]
    def left(self): return self._v[0]
    def top(self): return self._v[1]
    def right(self): return self._v[0] + self._v[2] - 1
    def bottom(self): return self._v[1] + self._v[3] - 1


class FakeSize:
    def __init__(self, w, h):
        self._w, self._h = w, h

    def width(self): return self._w
    def height(self): return self._h


class FakeScreen:
    def geometry(self): return FakeRect(0, 0, 200, 100)
    def devicePixelRatio(self): return 1.0


if not REAL_QT:
    class FakeOverlay:
        instances = []

        selection_made = pyqtSignal(int, object, object)
        cancelled = pyqtSignal()

        def __init__(self, index, screen, image):
            self.index, self.closed, self.presented = index, False, False
            FakeOverlay.instances.append(self)

        def present(self): self.presented = True
        def close(self): self.closed = True

    class FakePipeline:
        """Stands in for Pipeline; behavior is set per test."""
        start_impl = None
        follow_impl = None

        def __init__(self, settings, client_factory): self.settings = settings

        def start(self, image, mode, cancel=None, on_status=None, on_source=None, on_chunk=None):
            return FakePipeline.start_impl(image, mode, cancel, on_status, on_source, on_chunk)

        def follow_up(self, session, question, cancel=None, on_status=None, on_chunk=None):
            return FakePipeline.follow_impl(session, question, cancel, on_status, on_chunk)

    class FakeHotkeys:
        def __init__(self): self.paused = False; self.cleared = False; self.bindings = {}
        def set_bindings(self, b): self.bindings = b; return []
        def pause(self): self.paused = True
        def resume(self): self.paused = False; return []
        def clear(self): self.cleared = True


def ok_start(image, mode, cancel, on_status, on_source, on_chunk):
    on_status("Reading text…")
    on_source("captured text here")
    on_chunk("Summary ")
    on_chunk("text")
    return SnipSession(mode=mode, source_text="captured text here", answer="Summary text")


def wait_idle(app, timeout=3.0):
    """Wait for the request to finish and for every worker thread to exit."""
    import threading

    end = time.time() + timeout
    while time.time() < end:
        workers = [t for t in threading.enumerate() if t.name.startswith("snip-") and t.is_alive()]
        if not app.state.busy and not workers:
            return
        time.sleep(0.01)


@unittest.skipIf(REAL_QT, "real PyQt6 installed; this smoke test only uses the stub")
class AppFlowTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        FakeOverlay.instances = []
        FakePipeline.start_impl = staticmethod(ok_start)
        patches = [
            mock.patch.object(config, "history_path", lambda: Path(self.tmp.name) / "h.db"),
            mock.patch.object(config, "get_api_key", lambda: "key"),
            mock.patch.object(Settings, "load", classmethod(lambda cls, path=None: Settings(privacy_acknowledged=True))),
            mock.patch.object(Settings, "save", lambda self, path=None: None),
            mock.patch.object(app_module, "SnipOverlay", FakeOverlay),
            mock.patch.object(app_module, "Pipeline", FakePipeline),
            mock.patch.object(app_module, "HotkeyManager", FakeHotkeys),
            mock.patch.object(app_module.QGuiApplication, "screens", staticmethod(lambda: [FakeScreen()]), create=True),
            mock.patch.object(app_module.capture, "grab_monitors",
                              lambda: [MonitorShot(0, 0, 200, 100, Image.new("RGB", (200, 100), "white"))]),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        self.app = app_module.SnipAIApp(QApplication([]))
        self.app.start()

    def tearDown(self):
        self.tmp.cleanup()

    def select(self, overlay=None, rect=(10, 10, 100, 50)):
        overlay = overlay or FakeOverlay.instances[-1]
        overlay.selection_made.emit(overlay.index, FakeRect(*rect), FakeSize(200, 100))

    # ---- the happy path

    def test_full_snip_flow_saves_history_and_resets(self):
        self.app.request_snip()
        self.assertEqual(len(FakeOverlay.instances), 1)
        self.assertTrue(FakeOverlay.instances[0].presented)
        self.assertTrue(self.app.state.selecting)
        self.select()
        wait_idle(self.app)
        self.assertTrue(FakeOverlay.instances[0].closed)
        self.assertFalse(self.app.state.selecting)
        self.assertEqual(self.app.session.answer, "Summary text")
        self.assertEqual(self.app.history.list()[0].summary, "Summary text")
        self.assertIsNone(self.app.history.list()[0].source_text)  # not stored by default
        self.assertIsNotNone(self.app.last_capture)

    def test_cropped_region_has_expected_size(self):
        seen = {}
        def start(image, *a):
            seen["size"] = image.size
            return ok_start(image, *a)
        FakePipeline.start_impl = staticmethod(start)
        self.app.request_snip()
        self.select(rect=(10, 10, 100, 50))
        wait_idle(self.app)
        self.assertEqual(seen["size"], (100, 50))

    # ---- the regression that started this project

    def test_escape_resets_so_the_hotkey_works_again(self):
        self.app.request_snip()
        FakeOverlay.instances[0].cancelled.emit()
        self.assertFalse(self.app.state.selecting)
        self.assertTrue(FakeOverlay.instances[0].closed)
        self.app.request_snip()  # must open a new overlay, not be ignored
        self.assertEqual(len(FakeOverlay.instances), 2)

    def test_double_trigger_opens_only_one_overlay(self):
        self.app.request_snip()
        self.app.request_snip()
        self.assertEqual(len(FakeOverlay.instances), 1)

    def test_stray_signals_after_close_are_ignored(self):
        self.app.request_snip()
        overlay = FakeOverlay.instances[0]
        overlay.cancelled.emit()
        overlay.cancelled.emit()
        self.select(overlay)  # selection arriving after cancel
        self.assertFalse(self.app.state.busy)

    def test_screen_grab_failure_does_not_get_stuck(self):
        with mock.patch.object(app_module.capture, "grab_monitors", side_effect=RuntimeError("boom")):
            self.app.request_snip()
        self.assertFalse(self.app.state.selecting)
        self.app.request_snip()
        self.assertEqual(len(FakeOverlay.instances), 1)  # the retry works

    def test_direct_hotkey_mode_override(self):
        seen = {}
        def start(image, mode, *a):
            seen["mode"] = mode
            return ok_start(image, mode, *a)
        FakePipeline.start_impl = staticmethod(start)
        self.app.request_snip("extract")
        self.select()
        wait_idle(self.app)
        self.assertEqual(seen["mode"], "extract")

    def test_hotkey_signal_reaches_request_snip(self):
        self.app.hotkey_pressed.emit("")
        self.assertEqual(len(FakeOverlay.instances), 1)

    # ---- requests

    def test_stale_result_is_dropped(self):
        self.app.request_snip()
        self.select()
        wait_idle(self.app)
        before = self.app.session
        stale = SnipSession(mode="summarize", answer="OLD")
        self.app._on_done(999, stale, "first")
        self.assertIs(self.app.session, before)

    def test_error_is_shown_and_state_recovers(self):
        def start(*a):
            raise NoTextError("No readable text was found in the selection.")
        FakePipeline.start_impl = staticmethod(start)
        self.app.request_snip()
        self.select()
        wait_idle(self.app)
        self.assertFalse(self.app.state.busy)
        self.assertIsNone(self.app.session)
        self.app.request_snip()  # still usable
        self.assertEqual(len(FakeOverlay.instances), 2)

    def test_unexpected_error_does_not_kill_the_worker(self):
        def start(*a):
            raise ValueError("kaboom")
        FakePipeline.start_impl = staticmethod(start)
        self.app.request_snip()
        self.select()
        wait_idle(self.app)
        self.assertFalse(self.app.state.busy)

    def test_cancel_button(self):
        import threading
        release = threading.Event()
        def start(image, mode, cancel, *a):
            release.wait(2)
            return ok_start(image, mode, cancel, *a)
        FakePipeline.start_impl = staticmethod(start)
        self.app.request_snip()
        self.select()
        self.assertTrue(self.app.state.busy)
        self.app._on_cancel_clicked()
        self.assertFalse(self.app.state.busy)
        release.set()
        time.sleep(0.1)
        self.assertIsNone(self.app.session)  # late result was dropped

    def test_new_snip_supersedes_running_request(self):
        import threading
        gate = threading.Event()
        results = []
        def start(image, mode, cancel, *a):
            if not results:
                results.append("slow")
                gate.wait(2)
                return SnipSession(mode=mode, answer="slow answer")
            return SnipSession(mode=mode, answer="fast answer")
        FakePipeline.start_impl = staticmethod(start)
        self.app.request_snip(); self.select()
        self.app.request_snip(); self.select()
        time.sleep(0.1)
        gate.set()
        time.sleep(0.2)
        self.assertEqual(self.app.session.answer, "fast answer")

    def test_follow_up(self):
        self.app.request_snip(); self.select(); wait_idle(self.app)
        def follow(session, question, cancel, on_status, on_chunk):
            on_chunk("more")
            session.answer = "more"
            return "more"
        FakePipeline.follow_impl = staticmethod(follow)
        self.app._on_followup("why?")
        wait_idle(self.app)
        self.assertEqual(self.app.session.answer, "more")
        self.assertEqual(len(self.app.history.list()), 1)  # follow-ups are not saved separately

    def test_follow_up_without_session_is_ignored(self):
        self.app._on_followup("hello?")
        self.assertFalse(self.app.state.busy)

    def test_rerun_uses_last_capture(self):
        modes = []
        def start(image, mode, *a):
            modes.append(mode)
            return ok_start(image, mode, *a)
        FakePipeline.start_impl = staticmethod(start)
        self.app.request_snip(); self.select(); wait_idle(self.app)
        self.app._on_rerun("tldr")
        wait_idle(self.app)
        self.assertEqual(modes, ["summarize", "tldr"])

    def test_rerun_without_capture_does_nothing(self):
        self.app._on_rerun("tldr")
        self.assertFalse(self.app.state.busy)

    # ---- history setting

    def test_history_can_be_disabled(self):
        self.app.settings = Settings(history_enabled=False, privacy_acknowledged=True)
        self.app.request_snip(); self.select(); wait_idle(self.app)
        self.assertEqual(self.app.history.count(), 0)

    def test_source_text_stored_only_when_enabled(self):
        self.app.settings = Settings(history_store_source_text=True, privacy_acknowledged=True)
        self.app.request_snip(); self.select(); wait_idle(self.app)
        self.assertEqual(self.app.history.list()[0].source_text, "captured text here")

    # ---- readiness, pause, quit

    def test_missing_key_opens_settings_instead_of_snipping(self):
        with mock.patch.object(config, "get_api_key", lambda: ""), \
             mock.patch.object(self.app, "open_settings") as opened:
            self.app.request_snip()
        opened.assert_called_once()
        self.assertFalse(self.app.state.selecting)
        self.assertEqual(FakeOverlay.instances, [])

    def test_pause_and_resume(self):
        self.app._on_pause(True)
        self.assertTrue(self.app.hotkeys.paused)
        self.app._on_pause(False)
        self.assertFalse(self.app.hotkeys.paused)

    def test_default_hotkeys_registered(self):
        self.assertIn("ctrl+alt+s", self.app.hotkeys.bindings)
        self.assertIn("ctrl+alt+e", self.app.hotkeys.bindings)

    def test_quit_cancels_everything_once(self):
        self.app.request_snip()
        self.app.quit_app()
        self.app.quit_app()
        self.assertTrue(self.app.hotkeys.cleared)
        self.assertFalse(self.app.state.selecting)
        self.assertTrue(FakeOverlay.instances[0].closed)
        self.app.request_snip()  # ignored while quitting
        self.assertEqual(len(FakeOverlay.instances), 1)

    def test_snips_ignored_while_a_dialog_is_open(self):
        self.app._modal_open = True
        self.app.request_snip()
        self.assertEqual(FakeOverlay.instances, [])


@unittest.skipIf(REAL_QT, "real PyQt6 installed; this smoke test only uses the stub")
class ImportAndConstructTests(unittest.TestCase):
    def test_every_ui_module_imports_and_constructs(self):
        from snipai.history import HistoryStore
        from snipai.tray import Tray
        from snipai.ui.history_dialog import HistoryDialog
        from snipai.ui.overlay import SnipOverlay
        from snipai.ui.panel import SidePanel
        from snipai.ui.settings_dialog import SettingsDialog

        panel = SidePanel([("summarize", "Summarize")], "summarize")
        panel.begin_request("x")
        panel.append_chunk("hello")
        panel.finish("Done")
        panel.begin_followup("q")
        panel.show_error("bad")
        panel.cancelled()
        with tempfile.TemporaryDirectory() as d:
            HistoryDialog(HistoryStore(Path(d) / "h.db"), True)
        dialog = SettingsDialog(Settings(), None, "hi")
        settings, key = dialog.values()
        self.assertIsNone(key)
        self.assertTrue(settings.model)
        Tray()
        self.assertTrue(callable(SnipOverlay))


class FormatHotkeyTests(unittest.TestCase):
    @unittest.skipIf(REAL_QT, "needs the stub import path")
    def test_format(self):
        self.assertEqual(app_module.format_hotkey("ctrl+alt+s"), "Ctrl+Alt+S")


if __name__ == "__main__":
    unittest.main()
