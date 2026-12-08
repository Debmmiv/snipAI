import unittest
from unittest import mock

import _bootstrap  # noqa: F401
from PIL import Image

from snipai import ocr


class NormalizeTests(unittest.TestCase):
    def test_normalizes_whitespace(self):
        self.assertEqual(ocr.normalize_text("a  \r\nb\r\n\r\n\r\n\r\nc  \n"), "a\nb\n\nc")

    def test_empty(self):
        self.assertEqual(ocr.normalize_text("  \n "), "")


class DispatchTests(unittest.TestCase):
    img = Image.new("RGB", (10, 10))

    def test_explicit_windows(self):
        with mock.patch.object(ocr, "windows_ocr", return_value=" hi \n") as w, \
             mock.patch.object(ocr, "tesseract_ocr") as t:
            self.assertEqual(ocr.read_text(self.img, "windows"), "hi")
            t.assert_not_called()
            w.assert_called_once()

    def test_explicit_tesseract(self):
        with mock.patch.object(ocr, "tesseract_ocr", return_value="x"):
            self.assertEqual(ocr.read_text(self.img, "tesseract"), "x")

    def test_auto_prefers_windows(self):
        with mock.patch.object(ocr, "windows_ocr", return_value="win"), \
             mock.patch.object(ocr, "tesseract_ocr", return_value="tess") as t:
            self.assertEqual(ocr.read_text(self.img, "auto"), "win")
            t.assert_not_called()

    def test_auto_falls_back_to_tesseract(self):
        with mock.patch.object(ocr, "windows_ocr", side_effect=ocr.OcrUnavailable("no win")), \
             mock.patch.object(ocr, "tesseract_ocr", return_value="tess"):
            self.assertEqual(ocr.read_text(self.img, "auto"), "tess")

    def test_auto_falls_back_when_windows_fails_at_runtime(self):
        with mock.patch.object(ocr, "windows_ocr", side_effect=ocr.OcrError("boom")), \
             mock.patch.object(ocr, "tesseract_ocr", return_value="tess"):
            self.assertEqual(ocr.read_text(self.img, "auto"), "tess")

    def test_auto_both_unavailable(self):
        with mock.patch.object(ocr, "windows_ocr", side_effect=ocr.OcrUnavailable("A.")), \
             mock.patch.object(ocr, "tesseract_ocr", side_effect=ocr.OcrUnavailable("B.")):
            with self.assertRaises(ocr.OcrUnavailable) as ctx:
                ocr.read_text(self.img, "auto")
            self.assertIn("A.", str(ctx.exception))
            self.assertIn("B.", str(ctx.exception))

    def test_windows_ocr_without_winrt_is_unavailable_not_a_crash(self):
        # On any machine without the winrt packages this must raise a clean OcrUnavailable.
        try:
            import winrt  # noqa: F401
            self.skipTest("winrt is installed here")
        except ImportError:
            pass
        with self.assertRaises(ocr.OcrUnavailable):
            ocr.windows_ocr(self.img)

    def test_tesseract_without_pytesseract_is_unavailable(self):
        try:
            import pytesseract  # noqa: F401
            self.skipTest("pytesseract is installed here")
        except ImportError:
            pass
        with self.assertRaises(ocr.OcrUnavailable):
            ocr.tesseract_ocr(self.img)


if __name__ == "__main__":
    unittest.main()
