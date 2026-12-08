import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import _bootstrap  # noqa: F401

from snipai import config
from snipai.config import Settings


class SettingsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "settings.json"

    def tearDown(self):
        self.tmp.cleanup()

    def test_missing_file_gives_defaults(self):
        self.assertEqual(Settings.load(self.path), Settings())

    def test_round_trip(self):
        s = Settings(model="m", hotkey="ctrl+alt+q", mode="tldr", history_max_entries=5)
        s.save(self.path)
        self.assertEqual(Settings.load(self.path), s)

    def test_unknown_keys_and_wrong_types_are_ignored(self):
        self.path.write_text(json.dumps({"model": 5, "bogus": 1, "mode": "tldr"}), encoding="utf-8")
        s = Settings.load(self.path)
        self.assertEqual(s.model, Settings().model)
        self.assertEqual(s.mode, "tldr")

    def test_corrupt_file_gives_defaults(self):
        self.path.write_text("{not json", encoding="utf-8")
        self.assertEqual(Settings.load(self.path), Settings())

    def test_values_are_clamped_and_validated(self):
        raw = {
            "mode": "nope",
            "direct_mode": "nope",
            "ocr_engine": "magic",
            "max_image_side": 99999,
            "request_timeout": 0,
            "history_max_entries": -4,
            "hotkey": "   ",
        }
        self.path.write_text(json.dumps(raw), encoding="utf-8")
        s = Settings.load(self.path)
        d = Settings()
        self.assertEqual(s.mode, d.mode)
        self.assertEqual(s.direct_mode, d.direct_mode)
        self.assertEqual(s.ocr_engine, "auto")
        self.assertEqual(s.max_image_side, 4000)
        self.assertEqual(s.request_timeout, 5)
        self.assertEqual(s.history_max_entries, 1)
        self.assertEqual(s.hotkey, d.hotkey)

    def test_default_hotkey_is_not_ctrl_shift_s(self):
        self.assertNotEqual(Settings().hotkey, "ctrl+shift+s")

    def test_save_is_atomic_no_tmp_left(self):
        Settings().save(self.path)
        self.assertEqual([p.name for p in Path(self.tmp.name).iterdir()], ["settings.json"])


class ApiKeyTests(unittest.TestCase):
    def test_env_var_wins(self):
        with mock.patch.dict(os.environ, {"GEMINI_API_KEY": " abc "}):
            self.assertEqual(config.get_api_key(), "abc")
            self.assertEqual(config.api_key_source(), "env")

    def test_keyring_used_when_no_env(self):
        fake = mock.Mock()
        fake.get_password.return_value = "stored"
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("GEMINI_API_KEY", None)
            with mock.patch.object(config, "_keyring", return_value=fake), \
                 mock.patch.object(config, "_load_dotenv_once"):
                self.assertEqual(config.get_api_key(), "stored")
                self.assertEqual(config.api_key_source(), "keyring")

    def test_no_key_anywhere(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("GEMINI_API_KEY", None)
            with mock.patch.object(config, "_keyring", return_value=None), \
                 mock.patch.object(config, "_load_dotenv_once"):
                self.assertEqual(config.get_api_key(), "")
                self.assertIsNone(config.api_key_source())

    def test_set_without_keyring_raises(self):
        with mock.patch.object(config, "_keyring", return_value=None):
            with self.assertRaises(config.KeyStoreError):
                config.set_api_key("x")

    def test_set_and_remove(self):
        fake = mock.Mock()
        with mock.patch.object(config, "_keyring", return_value=fake):
            config.set_api_key("  key  ")
            fake.set_password.assert_called_once_with(config.KEYRING_SERVICE, config.KEYRING_USERNAME, "key")
            config.set_api_key("")
            fake.delete_password.assert_called_once()

    def test_remove_when_nothing_stored_is_fine(self):
        fake = mock.Mock()
        fake.delete_password.side_effect = RuntimeError("not found")
        with mock.patch.object(config, "_keyring", return_value=fake):
            config.set_api_key("")  # must not raise


if __name__ == "__main__":
    unittest.main()
