"""Read text from a cropped screenshot.

Engines:
- "windows": the OCR engine built into Windows 10/11 (via the WinRT projection).
- "tesseract": Tesseract through pytesseract (needs the Tesseract program installed).
- "auto": Windows first, Tesseract if Windows OCR is unavailable.
"""

from __future__ import annotations

import asyncio
import io
import logging
import os
import re
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout

from PIL import Image

log = logging.getLogger(__name__)

SMALL_IMAGE_PIXELS = 500_000  # upscale small captures: OCR is much more accurate on larger text
OCR_TIMEOUT_SECONDS = 25


class OcrError(Exception):
    """OCR ran but failed."""


class OcrUnavailable(OcrError):
    """The requested OCR engine is not installed or not usable on this machine."""


def normalize_text(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = "\n".join(line.rstrip() for line in text.split("\n"))
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


# --------------------------------------------------------------- Windows OCR

# All WinRT calls run on one dedicated thread. That keeps COM initialization out of Qt's UI
# thread and out of the per-request worker threads.
_winrt_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="winrt-ocr")


def _windows_ocr_job(png_bytes: bytes, upscale: bool) -> str:
    try:
        from winrt.windows.graphics.imaging import BitmapDecoder
        from winrt.windows.media.ocr import OcrEngine
        from winrt.windows.storage.streams import DataWriter, InMemoryRandomAccessStream
    except ImportError as exc:
        raise OcrUnavailable(
            "Windows OCR needs the winrt packages. Run: pip install -r requirements.txt"
        ) from exc

    async def run() -> str:
        engine = OcrEngine.try_create_from_user_profile_languages()
        if engine is None:
            raise OcrUnavailable(
                "Windows has no OCR language installed. Add a language with OCR support under "
                "Settings > Time & language > Language & region."
            )
        data = png_bytes
        if upscale:
            img = Image.open(io.BytesIO(png_bytes)).convert("RGB")
            limit = int(OcrEngine.max_image_dimension)
            factor = min(2.0, limit / max(img.size))
            if factor > 1.0:
                img = img.resize(
                    (round(img.width * factor), round(img.height * factor)),
                    Image.Resampling.LANCZOS,
                )
                buf = io.BytesIO()
                img.save(buf, format="PNG")
                data = buf.getvalue()

        stream = InMemoryRandomAccessStream()
        writer = DataWriter(stream)
        writer.write_bytes(data)
        await writer.store_async()
        writer.detach_stream()
        stream.seek(0)
        decoder = await BitmapDecoder.create_async(stream)
        bitmap = await decoder.get_software_bitmap_async()
        result = await engine.recognize_async(bitmap)
        return result.text

    try:
        return asyncio.run(run())
    except OcrError:
        raise
    except Exception as exc:  # noqa: BLE001 - WinRT raises assorted exception types
        raise OcrError(f"Windows OCR failed: {exc}") from exc


def windows_ocr(image: Image.Image) -> str:
    buf = io.BytesIO()
    image.convert("RGB").save(buf, format="PNG")
    upscale = image.width * image.height < SMALL_IMAGE_PIXELS
    future = _winrt_executor.submit(_windows_ocr_job, buf.getvalue(), upscale)
    try:
        return future.result(timeout=OCR_TIMEOUT_SECONDS)
    except FutureTimeout as exc:
        raise OcrError("Windows OCR timed out.") from exc


# ----------------------------------------------------------------- Tesseract

_TESSERACT_DEFAULT_PATH = r"C:\Program Files\Tesseract-OCR\tesseract.exe"


def tesseract_ocr(image: Image.Image, lang: str = "eng") -> str:
    try:
        import pytesseract
    except ImportError as exc:
        raise OcrUnavailable("pytesseract is not installed. Run: pip install pytesseract") from exc
    if os.path.exists(_TESSERACT_DEFAULT_PATH):
        pytesseract.pytesseract.tesseract_cmd = _TESSERACT_DEFAULT_PATH
    try:
        return pytesseract.image_to_string(image.convert("RGB"), lang=lang)
    except pytesseract.TesseractNotFoundError as exc:
        raise OcrUnavailable(
            "The Tesseract program was not found. Install it from "
            "https://github.com/UB-Mannheim/tesseract/wiki"
        ) from exc
    except Exception as exc:  # noqa: BLE001
        raise OcrError(f"Tesseract failed: {exc}") from exc


# ------------------------------------------------------------------ dispatch


def read_text(image: Image.Image, engine: str = "auto") -> str:
    """Return the text found in `image`, normalized. Raises OcrError / OcrUnavailable."""
    if engine == "windows":
        return normalize_text(windows_ocr(image))
    if engine == "tesseract":
        return normalize_text(tesseract_ocr(image))

    problems: list[str] = []
    for name, fn in (("Windows OCR", windows_ocr), ("Tesseract", tesseract_ocr)):
        try:
            return normalize_text(fn(image))
        except OcrError as exc:
            log.info("%s unavailable or failed: %s", name, exc)
            problems.append(str(exc))
    raise OcrUnavailable(" ".join(problems))
