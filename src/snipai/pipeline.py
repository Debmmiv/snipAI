"""The snip pipeline: OCR first, then Gemini. No Qt in here.

   cropped image --OCR--> text --Gemini--> answer
                      \\--(little or no text, fallback on)--> image --Gemini--> answer

"Extract text" mode stops after OCR and never calls the API when OCR found text.
"""

from __future__ import annotations

import logging
import threading
from dataclasses import dataclass, field
from typing import Any, Callable

from PIL import Image

from . import capture, ocr, prompts
from .ai.client import (
    Cancelled,
    GeminiClient,
    image_part,
    model_turn,
    text_part,
    user_turn,
)
from .config import Settings

log = logging.getLogger(__name__)

MAX_SOURCE_CHARS = 40_000

StatusCb = Callable[[str], None]
TextCb = Callable[[str], None]


class NoTextError(Exception):
    """OCR found nothing usable and sending the image is disabled."""


@dataclass
class SnipSession:
    """Everything needed to continue a conversation about one snip. Lives in memory only."""

    mode: str
    source_text: str = ""
    used_image: bool = False
    contents: list[dict[str, Any]] = field(default_factory=list)
    answer: str = ""


def _noop(_: str) -> None:
    pass


class Pipeline:
    def __init__(
        self,
        settings: Settings,
        client_factory: Callable[[], GeminiClient],
        ocr_fn: Callable[[Image.Image, str], str] = ocr.read_text,
    ):
        self.settings = settings
        self.client_factory = client_factory
        self.ocr_fn = ocr_fn

    # ---- first turn

    def start(
        self,
        image: Image.Image,
        mode: str,
        cancel: threading.Event | None = None,
        on_status: StatusCb | None = None,
        on_source: TextCb | None = None,
        on_chunk: TextCb | None = None,
    ) -> SnipSession:
        cancel = cancel or threading.Event()
        on_status = on_status or _noop
        on_source = on_source or _noop
        on_chunk = on_chunk or _noop
        lang = self.settings.language

        on_status("Reading text…")
        text = ""
        ocr_problem: ocr.OcrError | None = None
        try:
            text = self.ocr_fn(image, self.settings.ocr_engine)
        except ocr.OcrError as exc:
            log.warning("OCR problem: %s", exc)
            ocr_problem = exc
        self._check(cancel)

        text = (text or "").strip()[:MAX_SOURCE_CHARS]
        threshold = 1 if mode == "extract" else self.settings.min_ocr_chars
        has_text = len(text) >= threshold
        session = SnipSession(mode=mode, source_text=text if has_text else "")
        if has_text:
            on_source(text)

        if has_text and mode == "extract":
            # Local only: nothing is sent anywhere.
            session.contents = [
                user_turn(text_part(prompts.user_prompt_for_text(mode, text, lang))),
                model_turn(text),
            ]
            session.answer = text
            on_chunk(text)
            return session

        if has_text:
            parts = [text_part(prompts.user_prompt_for_text(mode, text, lang))]
        else:
            if not self.settings.fallback_to_image:
                raise NoTextError(self._no_text_message(ocr_problem))
            on_status("No text found. Sending the image instead…")
            data, mime = capture.encode_image(image, self.settings.max_image_side)
            session.used_image = True
            parts = [text_part(prompts.user_prompt_for_image(mode, lang)), image_part(data, mime)]

        self._stream(
            session,
            [user_turn(*parts)],
            prompts.system_prompt(mode, lang),
            cancel,
            on_status,
            on_chunk,
        )
        return session

    # ---- follow-ups

    def follow_up(
        self,
        session: SnipSession,
        question: str,
        cancel: threading.Event | None = None,
        on_status: StatusCb | None = None,
        on_chunk: TextCb | None = None,
    ) -> str:
        contents = session.contents + [user_turn(text_part(question))]
        self._stream(
            session,
            contents,
            prompts.follow_up_system_prompt(self.settings.language),
            cancel or threading.Event(),
            on_status or _noop,
            on_chunk or _noop,
        )
        return session.answer

    # ---- internals

    def _stream(
        self,
        session: SnipSession,
        contents: list[dict[str, Any]],
        system: str,
        cancel: threading.Event,
        on_status: StatusCb,
        on_chunk: TextCb,
    ) -> None:
        on_status("Asking Gemini…")
        client = self.client_factory()
        pieces: list[str] = []
        for piece in client.stream(contents, system=system, cancel=cancel):
            self._check(cancel)
            pieces.append(piece)
            on_chunk(piece)
        answer = "".join(pieces).strip()
        # Only a completed exchange is stored, so a cancelled one leaves the session untouched.
        session.contents = contents + [model_turn(answer)]
        session.answer = answer

    @staticmethod
    def _check(cancel: threading.Event) -> None:
        if cancel.is_set():
            raise Cancelled()

    @staticmethod
    def _no_text_message(problem: ocr.OcrError | None) -> str:
        if isinstance(problem, ocr.OcrUnavailable):
            return (
                f"{problem} You can also turn on 'Send the image when no text is found' in "
                "Settings."
            )
        return "No readable text was found in the selection."
