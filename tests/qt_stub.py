"""A tiny stand-in for PyQt6 so the controller logic can be smoke-tested without Qt or a display.

Signals really work (connect / emit run slots synchronously); widgets are inert mocks. This is
only used when PyQt6 is not installed. It cannot check real Qt behavior (painting, focus, DPI),
only that the Python code wiring everything together is correct.
"""

import sys
import types
from unittest import mock


class Signal:
    def __init__(self):
        self._slots = []

    def connect(self, fn):
        self._slots.append(fn)

    def disconnect(self, fn=None):
        self._slots = [] if fn is None else [s for s in self._slots if s != fn]

    def emit(self, *args):
        for fn in list(self._slots):
            fn(*args)


class pyqtSignal:  # noqa: N801 - mirrors the PyQt name
    def __init__(self, *types_):
        self.name = None

    def __set_name__(self, owner, name):
        self.name = name

    def __get__(self, inst, owner):
        if inst is None:
            return self
        key = "_sig_" + self.name
        if key not in inst.__dict__:
            inst.__dict__[key] = Signal()
        return inst.__dict__[key]


class _Meta(type):
    def __getattr__(cls, name):
        if name.startswith("__"):
            raise AttributeError(name)
        return mock.MagicMock(name=f"{cls.__name__}.{name}")


class _Base(metaclass=_Meta):
    def __init__(self, *args, **kwargs):
        pass

    # Methods whose return values the app code actually compares or formats.
    def findData(self, *args, **kwargs):
        return 0

    def currentData(self, *args, **kwargs):
        return "summarize"

    def currentText(self, *args, **kwargs):
        return ""

    def text(self, *args, **kwargs):
        return ""

    def isVisible(self, *args, **kwargs):
        return True

    def count(self, *args, **kwargs):
        return 0

    def isChecked(self, *args, **kwargs):
        return False

    def __getattr__(self, name):
        if name.startswith("__") or name.startswith("_sig_"):
            raise AttributeError(name)
        value = mock.MagicMock(name=f"{type(self).__name__}.{name}")
        self.__dict__[name] = value
        return value


class _Module(types.ModuleType):
    def __init__(self, name):
        super().__init__(name)
        self._classes = {}

    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)
        if name == "pyqtSignal":
            return pyqtSignal
        if name not in self._classes:
            self._classes[name] = _Meta(name, (_Base,), {})
        return self._classes[name]


class _Timer(_Base):
    @staticmethod
    def singleShot(_ms, fn):
        fn()  # run immediately so tests are deterministic


def install():
    names = ["PyQt6", "PyQt6.QtCore", "PyQt6.QtGui", "PyQt6.QtWidgets"]
    for name in names:
        sys.modules[name] = _Module(name)
    sys.modules["PyQt6.QtCore"]._classes["QTimer"] = _Timer
    sys.modules["PyQt6"].QtCore = sys.modules["PyQt6.QtCore"]
    sys.modules["PyQt6"].QtGui = sys.modules["PyQt6.QtGui"]
    sys.modules["PyQt6"].QtWidgets = sys.modules["PyQt6.QtWidgets"]


def real_qt_available():
    try:
        import PyQt6.QtCore  # noqa: F401

        return not isinstance(sys.modules["PyQt6.QtCore"], _Module)
    except ImportError:
        return False
