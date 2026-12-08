import json
import threading
import unittest

import _bootstrap  # noqa: F401
import requests

from snipai.ai import client as c


class FakeResponse:
    def __init__(self, status=200, lines=None, body=None, headers=None):
        self.status_code = status
        self._lines = lines or []
        self._body = body
        self.headers = headers or {}
        self.closed = False
        self.encoding = None

    def iter_lines(self, **_):
        yield from self._lines

    def json(self):
        if self._body is None:
            raise ValueError("no json")
        return self._body

    def close(self):
        self.closed = True


class FakeSession:
    def __init__(self, *responses):
        self.responses = list(responses)
        self.calls = []

    def request(self, method, url, **kwargs):
        self.calls.append((method, url, kwargs))
        item = self.responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


def sse(*texts, finish=None):
    lines = []
    for t in texts:
        cand = {"content": {"parts": [{"text": t}]}}
        if finish:
            cand["finishReason"] = finish
        lines.append(("data: " + json.dumps({"candidates": [cand]})).encode())
        lines.append(b"")
    return lines


def make(*responses, **kw):
    sleeps = []
    session = FakeSession(*responses)
    client = c.GeminiClient("key", "gemini-test", session=session, sleep=sleeps.append, **kw)
    return client, session, sleeps


CONTENTS = [c.user_turn(c.text_part("hi"))]


class SuccessTests(unittest.TestCase):
    def test_streams_pieces_in_order(self):
        client, session, _ = make(FakeResponse(lines=sse("Hel", "lo")))
        self.assertEqual(list(client.stream(CONTENTS)), ["Hel", "lo"])

    def test_generate_joins(self):
        client, _, _ = make(FakeResponse(lines=sse("a", "b ")))
        self.assertEqual(client.generate(CONTENTS), "ab")

    def test_request_shape(self):
        client, session, _ = make(FakeResponse(lines=sse("x")))
        client.generate(CONTENTS, system="be brief")
        method, url, kw = session.calls[0]
        self.assertEqual(method, "post")
        self.assertTrue(url.endswith("/models/gemini-test:streamGenerateContent"))
        self.assertEqual(kw["params"], {"alt": "sse"})
        self.assertEqual(kw["headers"]["x-goog-api-key"], "key")
        self.assertEqual(kw["json"]["system_instruction"]["parts"][0]["text"], "be brief")
        self.assertEqual(kw["json"]["contents"], CONTENTS)
        self.assertEqual(kw["timeout"], (10, 30))
        self.assertNotIn("key", url)  # never in the URL

    def test_thought_parts_are_skipped(self):
        line = ("data: " + json.dumps({"candidates": [{"content": {"parts": [
            {"text": "secret reasoning", "thought": True}, {"text": "answer"}]}}]})).encode()
        client, _, _ = make(FakeResponse(lines=[line]))
        self.assertEqual(client.generate(CONTENTS), "answer")

    def test_str_lines_also_work(self):
        client, _, _ = make(FakeResponse(lines=["data: " + json.dumps({"candidates": [{"content": {"parts": [{"text": "ok"}]}}]})]))
        self.assertEqual(client.generate(CONTENTS), "ok")

    def test_response_is_closed(self):
        resp = FakeResponse(lines=sse("x"))
        client, _, _ = make(resp)
        client.generate(CONTENTS)
        self.assertTrue(resp.closed)

    def test_image_part_is_base64(self):
        part = c.image_part(b"\x00\x01", "image/png")
        self.assertEqual(part["inline_data"]["mime_type"], "image/png")
        self.assertEqual(part["inline_data"]["data"], "AAE=")


class ErrorTests(unittest.TestCase):
    def err(self, status, body=None, **kw):
        client, _, _ = make(FakeResponse(status=status, body=body), max_retries=0, **kw)
        with self.assertRaises(c.GeminiError) as ctx:
            list(client.stream(CONTENTS))
        return ctx.exception

    def test_missing_key(self):
        client = c.GeminiClient("", "m", session=FakeSession())
        with self.assertRaises(c.AuthError):
            list(client.stream(CONTENTS))

    def test_401_and_403_are_auth(self):
        self.assertIsInstance(self.err(401, {"error": {"message": "nope"}}), c.AuthError)
        self.assertIsInstance(self.err(403, {"error": {"message": "denied"}}), c.AuthError)

    def test_400_invalid_key_is_auth(self):
        body = {"error": {"code": 400, "message": "API key not valid.", "details": [{"reason": "API_KEY_INVALID"}]}}
        self.assertIsInstance(self.err(400, body), c.AuthError)

    def test_other_400_is_bad_request(self):
        e = self.err(400, {"error": {"message": "bad field"}})
        self.assertIsInstance(e, c.BadRequestError)
        self.assertIn("bad field", e.user_message)

    def test_404_is_model_not_found(self):
        self.assertIsInstance(self.err(404, {"error": {"message": "x"}}), c.ModelNotFoundError)

    def test_429_is_rate_limit(self):
        self.assertIsInstance(self.err(429, {"error": {"message": "quota"}}), c.RateLimitError)

    def test_500_is_server_error(self):
        self.assertIsInstance(self.err(503, None), c.ServerError)

    def test_non_json_error_body(self):
        self.assertIsInstance(self.err(502, None), c.ServerError)

    def test_timeout(self):
        client, _, _ = make(requests.Timeout("slow"))
        with self.assertRaises(c.NetworkError) as ctx:
            list(client.stream(CONTENTS))
        self.assertIn("timed out", ctx.exception.user_message)

    def test_connection_error(self):
        client, _, _ = make(requests.ConnectionError("down"))
        with self.assertRaises(c.NetworkError):
            list(client.stream(CONTENTS))

    def test_malformed_json_in_stream(self):
        client, _, _ = make(FakeResponse(lines=[b"data: {not json"]))
        with self.assertRaises(c.ApiFormatError):
            list(client.stream(CONTENTS))

    def test_error_event_in_stream(self):
        line = ("data: " + json.dumps({"error": {"message": "boom"}})).encode()
        client, _, _ = make(FakeResponse(lines=[line]))
        with self.assertRaises(c.BadRequestError):
            list(client.stream(CONTENTS))

    def test_blocked_prompt(self):
        line = ("data: " + json.dumps({"promptFeedback": {"blockReason": "SAFETY"}})).encode()
        client, _, _ = make(FakeResponse(lines=[line]))
        with self.assertRaises(c.BlockedError):
            list(client.stream(CONTENTS))

    def test_blocked_by_finish_reason(self):
        line = ("data: " + json.dumps({"candidates": [{"finishReason": "SAFETY"}]})).encode()
        client, _, _ = make(FakeResponse(lines=[line]))
        with self.assertRaises(c.BlockedError):
            list(client.stream(CONTENTS))

    def test_empty_answer(self):
        client, _, _ = make(FakeResponse(lines=[b""]))
        with self.assertRaises(c.EmptyResponseError):
            list(client.stream(CONTENTS))

    def test_interrupted_stream(self):
        class Broken(FakeResponse):
            def iter_lines(self, **_):
                yield sse("partial")[0]
                raise requests.ConnectionError("reset")

        client, _, _ = make(Broken())
        it = client.stream(CONTENTS)
        self.assertEqual(next(it), "partial")
        with self.assertRaises(c.NetworkError):
            next(it)


class RetryTests(unittest.TestCase):
    def test_429_then_success_retries_once_with_backoff(self):
        client, session, sleeps = make(
            FakeResponse(status=429, body={"error": {"message": "slow down"}}),
            FakeResponse(lines=sse("fine")),
        )
        self.assertEqual(client.generate(CONTENTS), "fine")
        self.assertEqual(len(session.calls), 2)
        self.assertEqual(sleeps, [2.0])

    def test_retry_after_header_is_used(self):
        client, _, sleeps = make(
            FakeResponse(status=429, headers={"Retry-After": "3"}),
            FakeResponse(lines=sse("ok")),
        )
        client.generate(CONTENTS)
        self.assertEqual(sleeps, [3.0])

    def test_retry_delay_from_error_details(self):
        body = {"error": {"details": [{"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": "7s"}]}}
        client, _, sleeps = make(FakeResponse(status=429, body=body), FakeResponse(lines=sse("ok")))
        client.generate(CONTENTS)
        self.assertEqual(sleeps, [7.0])

    def test_persistent_429_raises_after_one_retry(self):
        client, session, _ = make(FakeResponse(status=429), FakeResponse(status=429))
        with self.assertRaises(c.RateLimitError):
            client.generate(CONTENTS)
        self.assertEqual(len(session.calls), 2)

    def test_long_wait_is_not_retried(self):
        body = {"error": {"details": [{"retryDelay": "45s"}]}}
        client, session, sleeps = make(FakeResponse(status=429, body=body))
        with self.assertRaises(c.RateLimitError):
            client.generate(CONTENTS)
        self.assertEqual(len(session.calls), 1)
        self.assertEqual(sleeps, [])

    def test_auth_errors_are_not_retried(self):
        client, session, _ = make(FakeResponse(status=401))
        with self.assertRaises(c.AuthError):
            client.generate(CONTENTS)
        self.assertEqual(len(session.calls), 1)

    def test_503_is_retried(self):
        client, _, sleeps = make(FakeResponse(status=503), FakeResponse(lines=sse("ok")))
        self.assertEqual(client.generate(CONTENTS), "ok")
        self.assertEqual(len(sleeps), 1)


class CancelTests(unittest.TestCase):
    def test_cancel_before_stream_pieces(self):
        cancel = threading.Event()
        cancel.set()
        client, _, _ = make(FakeResponse(lines=sse("a", "b")))
        with self.assertRaises(c.Cancelled):
            list(client.stream(CONTENTS, cancel=cancel))

    def test_cancel_during_stream(self):
        cancel = threading.Event()
        client, _, _ = make(FakeResponse(lines=sse("a", "b", "c")))
        it = client.stream(CONTENTS, cancel=cancel)
        self.assertEqual(next(it), "a")
        cancel.set()
        with self.assertRaises(c.Cancelled):
            next(it)

    def test_cancel_during_retry_wait(self):
        cancel = threading.Event()
        cancel.set()
        client, session, _ = make(FakeResponse(status=429), FakeResponse(lines=sse("x")))
        with self.assertRaises(c.Cancelled):
            list(client.stream(CONTENTS, cancel=cancel))
        self.assertEqual(len(session.calls), 1)


class ListModelsTests(unittest.TestCase):
    def test_filters_and_sorts(self):
        body = {"models": [
            {"name": "models/embedding-001", "supportedGenerationMethods": ["embedContent"]},
            {"name": "models/gemma-4-26b", "supportedGenerationMethods": ["generateContent"]},
            {"name": "models/gemini-b", "supportedGenerationMethods": ["generateContent"]},
            {"name": "models/gemini-a", "supportedGenerationMethods": ["generateContent"]},
        ]}
        client, session, _ = make(FakeResponse(body=body))
        self.assertEqual(client.list_models(), ["gemini-a", "gemini-b", "gemma-4-26b"])
        self.assertEqual(session.calls[0][0], "get")

    def test_pagination(self):
        p1 = {"models": [{"name": "models/gemini-a", "supportedGenerationMethods": ["generateContent"]}], "nextPageToken": "t"}
        p2 = {"models": [{"name": "models/gemini-b", "supportedGenerationMethods": ["generateContent"]}]}
        client, session, _ = make(FakeResponse(body=p1), FakeResponse(body=p2))
        self.assertEqual(client.list_models(), ["gemini-a", "gemini-b"])
        self.assertEqual(session.calls[1][2]["params"]["pageToken"], "t")

    def test_error(self):
        client, _, _ = make(FakeResponse(status=403, body={"error": {"message": "no"}}))
        with self.assertRaises(c.AuthError):
            client.list_models()


if __name__ == "__main__":
    unittest.main()
