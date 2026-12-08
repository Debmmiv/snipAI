"""Screen capture helpers.

Capture works in three steps so the overlay and the side panel can never appear in the result:
1. `grab_monitors()` takes one frozen picture of every monitor, before any SnipAI window is shown.
2. The overlay paints that frozen picture and lets the user drag a selection on it.
3. `crop_logical()` converts the selection from Qt's logical pixels to the picture's physical
   pixels and crops it.

Everything except `grab_monitors()` is pure image math and runs without a display.
"""

from __future__ import annotations

import io
from dataclasses import dataclass

from PIL import Image

MIN_SELECTION_PX = 10  # logical pixels
_PHOTO_COLOR_THRESHOLD = 3000


@dataclass
class MonitorShot:
    left: int
    top: int
    width: int
    height: int
    image: Image.Image


@dataclass(frozen=True)
class ScreenSpec:
    """A Qt screen: logical position and size, plus its device pixel ratio."""

    x: int
    y: int
    width: int
    height: int
    dpr: float


@dataclass(frozen=True)
class MonitorRect:
    """A monitor as mss reports it, in physical pixels."""

    left: int
    top: int
    width: int
    height: int


def grab_monitors() -> list[MonitorShot]:
    """Capture each physical monitor separately (mss monitor 0 is the combined desktop)."""
    import mss  # imported lazily so the pure helpers stay importable without it

    shots: list[MonitorShot] = []
    with mss.mss() as sct:
        for mon in sct.monitors[1:]:
            raw = sct.grab(mon)
            img = Image.frombytes("RGB", raw.size, raw.bgra, "raw", "BGRX")
            shots.append(MonitorShot(mon["left"], mon["top"], raw.width, raw.height, img))
    return shots


def match_screens_to_monitors(
    screens: list[ScreenSpec], monitors: list[MonitorRect], tolerance: int = 2
) -> list[int | None]:
    """For each Qt screen, return the index of the matching mss monitor (or None).

    Qt and mss list monitors in different orders, so match by physical size first. When several
    monitors have the same size, pair them left to right, then top to bottom.
    """
    result: list[int | None] = [None] * len(screens)
    free = set(range(len(monitors)))
    screen_order = sorted(range(len(screens)), key=lambda i: (screens[i].x, screens[i].y))

    def monitor_order(j: int) -> tuple[int, int]:
        return (monitors[j].left, monitors[j].top)

    for i in screen_order:
        s = screens[i]
        want_w, want_h = round(s.width * s.dpr), round(s.height * s.dpr)
        for j in sorted(free, key=monitor_order):
            m = monitors[j]
            if abs(m.width - want_w) <= tolerance and abs(m.height - want_h) <= tolerance:
                result[i] = j
                free.discard(j)
                break

    for i in screen_order:  # leftovers: pair by position so every screen gets something
        if result[i] is None and free:
            j = min(free, key=monitor_order)
            result[i] = j
            free.discard(j)
    return result


def is_valid_selection(x1: int, y1: int, x2: int, y2: int, min_px: int = MIN_SELECTION_PX) -> bool:
    return abs(x2 - x1) >= min_px and abs(y2 - y1) >= min_px


def crop_logical(
    image: Image.Image,
    rect: tuple[int, int, int, int],
    logical_size: tuple[int, int],
) -> Image.Image | None:
    """Crop `image` using a selection given in logical (Qt) pixels.

    `rect` is (x1, y1, x2, y2) in any corner order. `logical_size` is the logical size of the
    screen the image covers, so the scale is derived from the image itself and stays correct for
    any display scaling. Returns None when the crop would be empty.
    """
    logical_w, logical_h = logical_size
    if logical_w <= 0 or logical_h <= 0:
        return None
    sx = image.width / logical_w
    sy = image.height / logical_h
    x1, y1, x2, y2 = rect
    left = max(0, round(min(x1, x2) * sx))
    top = max(0, round(min(y1, y2) * sy))
    right = min(image.width, round(max(x1, x2) * sx))
    bottom = min(image.height, round(max(y1, y2) * sy))
    if right - left < 1 or bottom - top < 1:
        return None
    return image.crop((left, top, right, bottom))


def downscale(image: Image.Image, max_side: int = 1600) -> Image.Image:
    longest = max(image.size)
    if longest <= max_side:
        return image
    ratio = max_side / longest
    new_size = (max(1, round(image.width * ratio)), max(1, round(image.height * ratio)))
    return image.resize(new_size, Image.Resampling.LANCZOS)


def looks_photographic(image: Image.Image) -> bool:
    """Many distinct colors suggests a photo (JPEG is smaller); few suggests text/UI (use PNG)."""
    sample = image.convert("RGB")
    sample.thumbnail((256, 256))
    return sample.getcolors(maxcolors=_PHOTO_COLOR_THRESHOLD) is None  # None: too many colors


def encode_image(image: Image.Image, max_side: int = 1600) -> tuple[bytes, str]:
    """Downscale and encode for upload. Returns (bytes, mime type)."""
    img = downscale(image.convert("RGB"), max_side)
    buf = io.BytesIO()
    if looks_photographic(img):
        img.save(buf, format="JPEG", quality=85, optimize=True)
        return buf.getvalue(), "image/jpeg"
    img.save(buf, format="PNG", optimize=True)
    return buf.getvalue(), "image/png"
