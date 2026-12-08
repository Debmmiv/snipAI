"""Settings, storage locations and API key lookup."""

from __future__ import annotations

import json
import logging
import os
import sys
from dataclasses import dataclass, fields, replace
from pathlib import Path

from platformdirs import user_config_dir, user_data_dir, user_log_dir

from .prompts import DEFAULT_MODE, MODES

log = logging.getLogger(__name__)

APP_NAME = "SnipAI"
DEFAULT_MODEL = "gemini-3.8-flash"
OCR_ENGINES = ("auto", "windows", "tesseract")
ENV_KEY_NAME = "GEMINI_API_KEY"
KEYRING_SERVICE = "SnipAI"
KEYRING_USERNAME = "gemini-api-key"


def config_dir() -> Path:
    return Path(user_config_dir(APP_NAME, appauthor=False))


def data_dir() -> Path:
    return Path(user_data_dir(APP_NAME, appauthor=False))


def log_dir() -> Path:
    return Path(user_log_dir(APP_NAME, appauthor=False))


def settings_path() -> Path:
    return config_dir() / "settings.json"


def history_path() -> Path:
    return data_dir() / "history.db"


def _clamp(value: int, low: int, high: int) -> int:
    return max(low, min(high, int(value)))


@dataclass(frozen=True)
class Settings:
    model: str = DEFAULT_MODEL
    hotkey: str = "ctrl+alt+s"
    direct_hotkey: str = "ctrl+alt+e"  # empty string disables it
    direct_mode: str = "extract"
    mode: str = DEFAULT_MODE
    language: str = "same"
    ocr_engine: str = "auto"
    fallback_to_image: bool = True
    min_ocr_chars: int = 20
    max_image_side: int = 1600
    request_timeout: int = 30
    history_enabled: bool = True
    history_max_entries: int = 200
    history_max_days: int = 30
    history_store_source_text: bool = False
    start_with_windows: bool = False
    privacy_acknowledged: bool = False

    def sanitized(self) -> "Settings":
        """Return a copy with out-of-range or unknown values replaced by safe ones."""
        defaults = Settings()
        return replace(
            self,
            model=self.model.strip() or defaults.model,
            hotkey=self.hotkey.strip().lower() or defaults.hotkey,
            direct_hotkey=self.direct_hotkey.strip().lower(),
            direct_mode=self.direct_mode if self.direct_mode in MODES else defaults.direct_mode,
            mode=self.mode if self.mode in MODES else defaults.mode,
            language=self.language.strip() or defaults.language,
            ocr_engine=self.ocr_engine if self.ocr_engine in OCR_ENGINES else defaults.ocr_engine,
            min_ocr_chars=_clamp(self.min_ocr_chars, 1, 500),
            max_image_side=_clamp(self.max_image_side, 400, 4000),
            request_timeout=_clamp(self.request_timeout, 5, 120),
            history_max_entries=_clamp(self.history_max_entries, 1, 10000),
            history_max_days=_clamp(self.history_max_days, 1, 3650),
        )

    @classmethod
    def load(cls, path: Path | str | None = None) -> "Settings":
        path = Path(path) if path else settings_path()
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return cls()
        except (OSError, ValueError) as exc:
            log.warning("Could not read settings (%s); using defaults", exc)
            return cls()
        if not isinstance(raw, dict):
            return cls()
        defaults = cls()
        kwargs = {}
        for f in fields(cls):
            if f.name in raw and type(raw[f.name]) is type(getattr(defaults, f.name)):
                kwargs[f.name] = raw[f.name]
        return cls(**kwargs).sanitized()

    def save(self, path: Path | str | None = None) -> None:
        path = Path(path) if path else settings_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        data = {f.name: getattr(self, f.name) for f in fields(self)}
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
        os.replace(tmp, path)


# ---------------------------------------------------------------- API key


class KeyStoreError(Exception):
    """The API key could not be stored or removed."""


_dotenv_loaded = False


def _load_dotenv_once() -> None:
    """Development convenience only: read a .env file when running from source."""
    global _dotenv_loaded
    if _dotenv_loaded or getattr(sys, "frozen", False):
        return
    _dotenv_loaded = True
    try:
        from dotenv import load_dotenv

        load_dotenv()
    except Exception:  # noqa: BLE001 - optional convenience
        pass


def _keyring():
    try:
        import keyring

        return keyring
    except Exception:  # noqa: BLE001 - keyring is optional at import time
        return None


def api_key_source() -> str | None:
    """Return 'env', 'keyring' or None, depending on where a key was found."""
    _load_dotenv_once()
    if os.environ.get(ENV_KEY_NAME, "").strip():
        return "env"
    kr = _keyring()
    if kr is not None:
        try:
            if (kr.get_password(KEYRING_SERVICE, KEYRING_USERNAME) or "").strip():
                return "keyring"
        except Exception as exc:  # noqa: BLE001
            log.warning("Could not read the saved API key: %s", exc)
    return None


def get_api_key() -> str:
    _load_dotenv_once()
    env = os.environ.get(ENV_KEY_NAME, "").strip()
    if env:
        return env
    kr = _keyring()
    if kr is None:
        return ""
    try:
        return (kr.get_password(KEYRING_SERVICE, KEYRING_USERNAME) or "").strip()
    except Exception as exc:  # noqa: BLE001
        log.warning("Could not read the saved API key: %s", exc)
        return ""


def set_api_key(key: str) -> None:
    """Save the key in the OS credential store, or remove it when `key` is empty."""
    kr = _keyring()
    if kr is None:
        raise KeyStoreError("The 'keyring' package is not installed, so the key cannot be saved.")
    try:
        if key.strip():
            kr.set_password(KEYRING_SERVICE, KEYRING_USERNAME, key.strip())
        else:
            try:
                kr.delete_password(KEYRING_SERVICE, KEYRING_USERNAME)
            except Exception:  # noqa: BLE001 - nothing stored is fine
                pass
    except KeyStoreError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise KeyStoreError(f"Could not update the saved API key: {exc}") from exc
