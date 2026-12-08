"""Global hotkeys through the `keyboard` library (Windows).

Callbacks run on the keyboard library's own thread, so they must only emit a Qt signal.
"""

from __future__ import annotations

import logging
from typing import Callable

log = logging.getLogger(__name__)


def _keyboard():
    import keyboard  # lazy: not needed (or importable) for tests and non-Windows tooling

    return keyboard


def validate_hotkey(combo: str) -> bool:
    """True if `keyboard` can parse the combination (or if keyboard is unavailable)."""
    combo = combo.strip()
    if not combo:
        return False
    try:
        _keyboard().parse_hotkey(combo)
    except ImportError:
        return True
    except Exception:  # noqa: BLE001 - parse_hotkey raises ValueError and friends
        return False
    return True


class HotkeyManager:
    def __init__(self) -> None:
        self._bindings: dict[str, Callable[[], None]] = {}
        self._handles: list[object] = []
        self._paused = False

    @property
    def paused(self) -> bool:
        return self._paused

    def set_bindings(self, bindings: dict[str, Callable[[], None]]) -> list[str]:
        """Replace all hotkeys. Returns the combinations that could not be registered."""
        self._unregister()
        self._bindings = {k: v for k, v in bindings.items() if k}
        return [] if self._paused else self._register()

    def pause(self) -> None:
        self._paused = True
        self._unregister()

    def resume(self) -> list[str]:
        self._paused = False
        return self._register()

    def clear(self) -> None:
        self._unregister()
        self._bindings = {}

    # ---- internals

    def _register(self) -> list[str]:
        failed: list[str] = []
        try:
            kb = _keyboard()
        except ImportError:
            log.error("The 'keyboard' package is not installed; hotkeys are disabled")
            return list(self._bindings)
        for combo, callback in self._bindings.items():
            try:
                # suppress=True keeps the combination from also reaching the focused app.
                self._handles.append(kb.add_hotkey(combo, callback, suppress=True))
            except Exception as exc:  # noqa: BLE001
                log.error("Could not register hotkey %r: %s", combo, exc)
                failed.append(combo)
        return failed

    def _unregister(self) -> None:
        if not self._handles:
            return
        try:
            kb = _keyboard()
        except ImportError:
            self._handles = []
            return
        for handle in self._handles:
            try:
                kb.remove_hotkey(handle)
            except Exception as exc:  # noqa: BLE001
                log.debug("remove_hotkey failed: %s", exc)
        self._handles = []
