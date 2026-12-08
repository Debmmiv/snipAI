import threading
import unittest

import _bootstrap  # noqa: F401
from PIL import Image

from snipai import ocr
from snipai.ai.client import Cancelled, GeminiClient
from snipai.config import Settings
from snipai.pipeline import MAX_SOURCE_CHARS, NoTextError, Pipeline


class FakeClient:
    def __init__(self, pieces=("Hello ", "world")):
        self.pieces = pieces
        self.calls = []

    def stream(self, contents, system=None, cancel=None):
        self.calls.append({"contents": contents, "system": system})
        yield from self.pieces


LONG_TEXT = "This is a sufficiently long piece of text from the screen."
IMG = Image.new("RGB", (200, 100), "white")


def make(ocr_result=LONG_TEXT, settings=None, client=None):
    client = client or FakeClient()

    def fake_ocr(image, engine):
        if isinstance(ocr_result, Exception):
            raise ocr_result
        return ocr_result

    return Pipeline(settings or Settings(), lambda: client, ocr_fn=fake_ocr), client


class TextPathTests(unittest.TestCase):
    def test_text_goes_to_the_model_not_the_image(self):
        p, client = make()
        session = p.start(IMG, "summarize")
        parts = client.calls[0]["contents"][0]["parts"]
        self.assertEqual(len(parts), 1)
        self.assertIn(LONG_TEXT, parts[0]["text"])
        self.assertEqual(session.answer, "Hello world")
        self.assertFalse(session.used_image)
        self.assertEqual(session.source_text, LONG_TEXT)

    def test_system_prompt_matches_mode(self):
        p, client = make()
        p.start(IMG, "tldr")
        self.assertIn("TL;DR", client.calls[0]["system"])

    def test_callbacks(self):
        p, _ = make()
        statuses, chunks, sources = [], [], []
        p.start(IMG, "summarize", on_status=statuses.append, on_chunk=chunks.append, on_source=sources.append)
        self.assertEqual(chunks, ["Hello ", "world"])
        self.assertEqual(sources, [LONG_TEXT])
        self.assertEqual(statuses[0], "Reading text…")
        self.assertIn("Asking Gemini…", statuses)

    def test_session_holds_conversation(self):
        p, _ = make()
        s = p.start(IMG, "summarize")
        self.assertEqual([t["role"] for t in s.contents], ["user", "model"])
        self.assertEqual(s.contents[1]["parts"][0]["text"], "Hello world")

    def test_long_text_is_truncated(self):
        p, client = make(ocr_result="x" * (MAX_SOURCE_CHARS + 500))
        p.start(IMG, "summarize")
        sent = client.calls[0]["contents"][0]["parts"][0]["text"]
        self.assertLess(len(sent), MAX_SOURCE_CHARS + 600)

    def test_language_setting_reaches_prompt(self):
        p, client = make(settings=Settings(language="Spanish"))
        p.start(IMG, "summarize")
        self.assertIn("Spanish", client.calls[0]["system"])


class ExtractTests(unittest.TestCase):
    def test_extract_never_calls_the_api(self):
        p, client = make(ocr_result="Short")
        s = p.start(IMG, "extract")
        self.assertEqual(client.calls, [])
        self.assertEqual(s.answer, "Short")

    def test_extract_streams_text_to_callback(self):
        p, _ = make()
        chunks = []
        p.start(IMG, "extract", on_chunk=chunks.append)
        self.assertEqual(chunks, [LONG_TEXT])

    def test_extract_without_text_falls_back_to_image(self):
        p, client = make(ocr_result="")
        s = p.start(IMG, "extract")
        self.assertTrue(s.used_image)
        self.assertEqual(len(client.calls), 1)


class FallbackTests(unittest.TestCase):
    def test_too_little_text_sends_image(self):
        p, client = make(ocr_result="hi")
        s = p.start(IMG, "summarize")
        parts = client.calls[0]["contents"][0]["parts"]
        self.assertEqual(len(parts), 2)
        self.assertIn("inline_data", parts[1])
        self.assertTrue(s.used_image)
        self.assertEqual(s.source_text, "")

    def test_ocr_unavailable_still_works_via_image(self):
        p, client = make(ocr_result=ocr.OcrUnavailable("no engine"))
        s = p.start(IMG, "summarize")
        self.assertTrue(s.used_image)

    def test_fallback_disabled_raises(self):
        p, client = make(ocr_result="", settings=Settings(fallback_to_image=False))
        with self.assertRaises(NoTextError) as ctx:
            p.start(IMG, "summarize")
        self.assertIn("No readable text", str(ctx.exception))
        self.assertEqual(client.calls, [])

    def test_fallback_disabled_and_no_ocr_mentions_setting(self):
        p, _ = make(ocr_result=ocr.OcrUnavailable("No engine."), settings=Settings(fallback_to_image=False))
        with self.assertRaises(NoTextError) as ctx:
            p.start(IMG, "summarize")
        self.assertIn("Settings", str(ctx.exception))

    def test_image_is_downscaled(self):
        import base64, io
        big = Image.new("RGB", (4000, 3000), "white")
        p, client = make(ocr_result="", settings=Settings(max_image_side=800))
        p.start(big, "summarize")
        data = client.calls[0]["contents"][0]["parts"][1]["inline_data"]["data"]
        self.assertEqual(max(Image.open(io.BytesIO(base64.b64decode(data))).size), 800)


class FollowUpTests(unittest.TestCase):
    def test_follow_up_appends_turns(self):
        client = FakeClient(("first",))
        p, _ = make(client=client)
        s = p.start(IMG, "summarize")
        client.pieces = ("second",)
        answer = p.follow_up(s, "make it shorter")
        self.assertEqual(answer, "second")
        sent = client.calls[1]["contents"]
        self.assertEqual([t["role"] for t in sent], ["user", "model", "user"])
        self.assertEqual(sent[2]["parts"][0]["text"], "make it shorter")
        self.assertEqual([t["role"] for t in s.contents], ["user", "model", "user", "model"])

    def test_follow_up_keeps_image_in_context(self):
        p, client = make(ocr_result="")
        s = p.start(IMG, "summarize")
        p.follow_up(s, "what colour?")
        first_turn = client.calls[1]["contents"][0]
        self.assertIn("inline_data", first_turn["parts"][1])

    def test_follow_up_after_extract(self):
        client = FakeClient(("explained",))
        p, _ = make(client=client)
        s = p.start(IMG, "extract")
        p.follow_up(s, "explain this")
        self.assertEqual(len(client.calls), 1)
        self.assertEqual(client.calls[0]["contents"][-1]["parts"][0]["text"], "explain this")

    def test_follow_up_uses_follow_up_prompt(self):
        p, client = make()
        s = p.start(IMG, "summarize")
        p.follow_up(s, "why?")
        self.assertIn("follow-up", client.calls[1]["system"])


class CancelTests(unittest.TestCase):
    def test_cancelled_before_ocr_result_is_used(self):
        cancel = threading.Event()
        cancel.set()
        p, client = make()
        with self.assertRaises(Cancelled):
            p.start(IMG, "summarize", cancel=cancel)
        self.assertEqual(client.calls, [])

    def test_cancelled_mid_stream_leaves_session_untouched(self):
        cancel = threading.Event()
        client = FakeClient(("a", "b", "c"))
        p, _ = make(client=client)
        s = p.start(IMG, "summarize")
        before = list(s.contents)
        seen = []

        def on_chunk(piece):
            seen.append(piece)
            cancel.set()

        client.pieces = ("x", "y", "z")
        with self.assertRaises(Cancelled):
            p.follow_up(s, "q", cancel=cancel, on_chunk=on_chunk)
        self.assertEqual(s.contents, before)
        self.assertEqual(s.answer, "abc")

    def test_api_error_propagates(self):
        class Boom:
            def stream(self, *a, **k):
                raise RuntimeError("boom")
                yield

        p = Pipeline(Settings(), lambda: Boom(), ocr_fn=lambda i, e: LONG_TEXT)
        with self.assertRaises(RuntimeError):
            p.start(IMG, "summarize")


if __name__ == "__main__":
    unittest.main()
