"""Gemini API client (REST, streaming) with typed errors.

Only `requests` is used, so the HTTP layer is easy to replace in tests via the `session` argument.
"""

from __future__ import annotations

import base64
import json
import logging
import threading
import time
from typing import Any, Callable, Iterator

import requests

log = logging.getLogger(__name__)

BASE_URL = "https://generativelanguage.googleapis.com/v1beta"
MAX_RETRY_WAIT = 15.0  # seconds; a longer wait is reported to the user instead of blocking

_BLOCK_REASONS = {"SAFETY", "RECITATION", "PROHIBITED_CONTENT", "BLOCKLIST", "SPII", "IMAGE_SAFETY"}


# ------------------------------------------------------------------ errors


class GeminiError(Exception):
    """Base class. `user_message` is safe to show in the UI."""

    def __init__(self, user_message: str, *, status: int | None = None):
        super().__init__(user_message)
        self.user_message = user_message
        self.status = status


class AuthError(GeminiError):
    pass


class RateLimitError(GeminiError):
    def __init__(self, user_message: str, *, retry_after: float | None = None, status: int = 429):
        super().__init__(user_message, status=status)
        self.retry_after = retry_after


class ModelNotFoundError(GeminiError):
    pass


class BadRequestError(GeminiError):
    pass


class ServerError(GeminiError):
    pass


class NetworkError(GeminiError):
    pass


class BlockedError(GeminiError):
    pass


class EmptyResponseError(GeminiError):
    pass


class ApiFormatError(GeminiError):
    pass


class Cancelled(Exception):
    """The request was cancelled by the user or superseded by a newer one."""


# ---------------------------------------------------------- request helpers


def text_part(text: str) -> dict[str, Any]:
    return {"text": text}


def image_part(data: bytes, mime_type: str) -> dict[str, Any]:
    return {"inline_data": {"mime_type": mime_type, "data": base64.b64encode(data).decode("ascii")}}


def user_turn(*parts: dict[str, Any]) -> dict[str, Any]:
    return {"role": "user", "parts": list(parts)}


def model_turn(text: str) -> dict[str, Any]:
    return {"role": "model", "parts": [{"text": text}]}


# ------------------------------------------------------------------- client


class GeminiClient:
    def __init__(
        self,
        api_key: str,
        model: str,
        timeout: float = 30,
        session: Any | None = None,
        max_retries: int = 1,
        sleep: Callable[[float], None] = time.sleep,
    ):
        self.api_key = (api_key or "").strip()
        self.model = model
        self.timeout = timeout
        self.session = session or requests.Session()
        self.max_retries = max_retries
        self._sleep = sleep

    # ---- public API

    def stream(
        self,
        contents: list[dict[str, Any]],
        system: str | None = None,
        cancel: threading.Event | None = None,
    ) -> Iterator[str]:
        """Yield the answer in pieces as it is generated."""
        self._require_key()
        body: dict[str, Any] = {"contents": contents, "generationConfig": {"temperature": 0.2}}
        if system:
            body["system_instruction"] = {"parts": [{"text": system}]}
        url = f"{BASE_URL}/models/{self.model}:streamGenerateContent"
        resp = self._post_with_retry(url, body, cancel)
        try:
            yield from self._iter_sse(resp, cancel)
        finally:
            resp.close()

    def generate(
        self,
        contents: list[dict[str, Any]],
        system: str | None = None,
        cancel: threading.Event | None = None,
    ) -> str:
        return "".join(self.stream(contents, system, cancel)).strip()

    def list_models(self) -> list[str]:
        """Model ids that support generateContent, Gemini models first."""
        self._require_key()
        names: list[str] = []
        token: str | None = None
        for _ in range(10):  # page limit as a safety net
            params: dict[str, Any] = {"pageSize": 100}
            if token:
                params["pageToken"] = token
            resp = self._request("get", f"{BASE_URL}/models", params=params)
            if resp.status_code != 200:
                raise self._error_from_response(resp)
            try:
                data = resp.json()
            except ValueError as exc:
                raise ApiFormatError("Google returned an unreadable model list.") from exc
            for m in data.get("models", []):
                if "generateContent" in m.get("supportedGenerationMethods", []):
                    names.append(str(m.get("name", "")).removeprefix("models/"))
            token = data.get("nextPageToken")
            if not token:
                break
        return sorted({n for n in names if n}, key=lambda n: (not n.startswith("gemini"), n))

    # ---- internals

    def _require_key(self) -> None:
        if not self.api_key:
            raise AuthError("No Gemini API key is set. Add one in Settings.")

    def _headers(self) -> dict[str, str]:
        return {"x-goog-api-key": self.api_key, "Content-Type": "application/json"}

    def _request(self, method: str, url: str, **kwargs: Any) -> Any:
        try:
            return self.session.request(
                method, url, headers=self._headers(), timeout=(10, self.timeout), **kwargs
            )
        except requests.Timeout as exc:
            raise NetworkError("The request to Gemini timed out. Check your connection and retry.") from exc
        except requests.ConnectionError as exc:
            raise NetworkError("Could not reach Gemini. Check your internet connection.") from exc
        except requests.RequestException as exc:
            raise NetworkError(f"Network error: {exc}") from exc

    def _post_with_retry(self, url: str, body: dict[str, Any], cancel: threading.Event | None) -> Any:
        attempt = 0
        while True:
            resp = self._request("post", url, params={"alt": "sse"}, json=body, stream=True)
            if resp.status_code == 200:
                return resp
            error = self._error_from_response(resp)
            retryable = resp.status_code in (429, 503)
            delay = self._retry_delay(resp, error)
            resp.close()
            if retryable and attempt < self.max_retries and delay is not None and delay <= MAX_RETRY_WAIT:
                attempt += 1
                log.info("Gemini returned %s; retrying in %.1fs", resp.status_code, delay)
                self._wait(delay, cancel)
                continue
            raise error

    def _wait(self, seconds: float, cancel: threading.Event | None) -> None:
        if cancel is not None:
            if cancel.wait(seconds):
                raise Cancelled()
        else:
            self._sleep(seconds)

    @staticmethod
    def _error_body(resp: Any) -> dict[str, Any]:
        try:
            data = resp.json()
        except Exception:  # noqa: BLE001 - body may not be JSON at all
            return {}
        if isinstance(data, list) and data:
            data = data[0]
        err = data.get("error") if isinstance(data, dict) else None
        return err if isinstance(err, dict) else {}

    def _retry_delay(self, resp: Any, error: GeminiError) -> float | None:
        header = getattr(resp, "headers", {}).get("Retry-After")
        if header:
            try:
                return float(header)
            except ValueError:
                pass
        for detail in self._error_body(resp).get("details", []) or []:
            delay = detail.get("retryDelay") if isinstance(detail, dict) else None
            if isinstance(delay, str) and delay.endswith("s"):
                try:
                    return float(delay[:-1])
                except ValueError:
                    pass
        if isinstance(error, RateLimitError) and error.retry_after is not None:
            return error.retry_after
        return 2.0  # short default backoff when the server gives no hint

    def _error_from_response(self, resp: Any) -> GeminiError:
        status = resp.status_code
        err = self._error_body(resp)
        message = str(err.get("message") or "").strip()
        reasons = {
            d.get("reason")
            for d in (err.get("details") or [])
            if isinstance(d, dict) and d.get("reason")
        }
        suffix = f" ({message})" if message else ""
        if status in (401, 403) or "API_KEY_INVALID" in reasons or (
            status == 400 and "api key" in message.lower()
        ):
            return AuthError(
                "Gemini rejected the API key or this project is not allowed to use the model. "
                "Check the key in Settings." + suffix,
                status=status,
            )
        if status == 404:
            return ModelNotFoundError(
                "Gemini cannot find that model for your project. Open Settings, press "
                "'Fetch models', and pick one from the list." + suffix,
                status=status,
            )
        if status == 429:
            return RateLimitError(
                "Gemini rate limit or free-tier quota reached. Wait a minute and retry, or "
                "choose a different model in Settings." + suffix,
                retry_after=None,
            )
        if status >= 500:
            return ServerError("Gemini is temporarily unavailable. Try again shortly." + suffix, status=status)
        return BadRequestError(f"Gemini rejected the request (HTTP {status})." + suffix, status=status)

    def _iter_sse(self, resp: Any, cancel: threading.Event | None) -> Iterator[str]:
        produced = False
        block_reason: str | None = None
        try:
            resp.encoding = "utf-8"
        except Exception:  # noqa: BLE001 - fake responses in tests may not allow it
            pass
        try:
            for raw in resp.iter_lines():
                if cancel is not None and cancel.is_set():
                    raise Cancelled()
                if not raw:
                    continue
                line = raw.decode("utf-8", "replace") if isinstance(raw, bytes) else raw
                if not line.startswith("data:"):
                    continue
                payload = line[5:].strip()
                if not payload or payload == "[DONE]":
                    continue
                try:
                    chunk = json.loads(payload)
                except ValueError as exc:
                    raise ApiFormatError("Gemini sent a response that could not be read.") from exc
                if not isinstance(chunk, dict):
                    raise ApiFormatError("Gemini sent a response in an unexpected format.")
                if "error" in chunk:
                    err = chunk["error"] if isinstance(chunk["error"], dict) else {}
                    raise BadRequestError(f"Gemini reported an error: {err.get('message', 'unknown')}")
                feedback = chunk.get("promptFeedback") or {}
                if feedback.get("blockReason"):
                    block_reason = str(feedback["blockReason"])
                for cand in chunk.get("candidates") or []:
                    parts = (cand.get("content") or {}).get("parts") or []
                    for part in parts:
                        text = part.get("text")
                        if text and not part.get("thought"):
                            produced = True
                            yield text
                    finish = cand.get("finishReason")
                    if finish in _BLOCK_REASONS and not produced:
                        block_reason = block_reason or str(finish)
        except requests.RequestException as exc:
            raise NetworkError(f"The connection to Gemini was interrupted: {exc}") from exc
        if not produced:
            if block_reason:
                raise BlockedError(f"Gemini declined to answer this content ({block_reason}).")
            raise EmptyResponseError("Gemini returned an empty answer. Try again or choose another mode.")
