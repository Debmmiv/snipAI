"""Small state machine for the snip lifecycle, with no Qt in it so it can be tested directly.

Two separate things are tracked:
- whether the selection overlay is open (`selecting`), and
- which request is the current one (`new_request` / `is_current`), so a slow answer to an old
  snip can never overwrite a newer one.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass


@dataclass(frozen=True)
class Request:
    id: int
    cancel: threading.Event


class SnipState:
    def __init__(self) -> None:
        self.selecting = False
        self._next_id = 0
        self._active: Request | None = None

    # ---- selection overlay

    def begin_selection(self) -> bool:
        """Return False if a selection is already in progress (double trigger)."""
        if self.selecting:
            return False
        self.selecting = True
        return True

    def end_selection(self) -> None:
        """Must run on every exit path: completed, cancelled, or failed to start."""
        self.selecting = False

    # ---- requests

    def new_request(self) -> Request:
        """Start a request. Any request still running is cancelled and becomes stale."""
        if self._active is not None:
            self._active.cancel.set()
        self._next_id += 1
        self._active = Request(self._next_id, threading.Event())
        return self._active

    def is_current(self, request_id: int) -> bool:
        return self._active is not None and self._active.id == request_id

    def finish(self, request_id: int) -> bool:
        """Mark the request done. Returns False if it was superseded or cancelled."""
        if not self.is_current(request_id):
            return False
        self._active = None
        return True

    def cancel_request(self) -> None:
        if self._active is not None:
            self._active.cancel.set()
            self._active = None

    @property
    def busy(self) -> bool:
        return self._active is not None

    def shutdown(self) -> None:
        self.cancel_request()
        self.selecting = False
