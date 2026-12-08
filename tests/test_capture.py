import unittest

import _bootstrap  # noqa: F401
from PIL import Image
import random

from snipai import capture
from snipai.capture import MonitorRect, ScreenSpec


class CropTests(unittest.TestCase):
    def test_scale_one(self):
        img = Image.new("RGB", (1000, 500))
        out = capture.crop_logical(img, (100, 50, 300, 150), (1000, 500))
        self.assertEqual(out.size, (200, 100))

    def test_scaling_150_percent(self):
        # Screen is 1280x720 logical, 1920x1080 physical.
        img = Image.new("RGB", (1920, 1080))
        out = capture.crop_logical(img, (100, 100, 300, 200), (1280, 720))
        self.assertEqual(out.size, (300, 150))

    def test_pixels_come_from_the_right_place(self):
        img = Image.new("RGB", (400, 200), "black")
        for x in range(200, 300):
            for y in range(100, 150):
                img.putpixel((x, y), (255, 0, 0))
        # logical size is half the physical size (200% scaling)
        out = capture.crop_logical(img, (100, 50, 150, 75), (200, 100))
        self.assertEqual(out.getpixel((0, 0)), (255, 0, 0))
        self.assertEqual(out.getpixel((out.width - 1, out.height - 1)), (255, 0, 0))

    def test_reversed_corners(self):
        img = Image.new("RGB", (1000, 500))
        out = capture.crop_logical(img, (300, 150, 100, 50), (1000, 500))
        self.assertEqual(out.size, (200, 100))

    def test_clamped_to_image(self):
        img = Image.new("RGB", (100, 100))
        out = capture.crop_logical(img, (-50, -50, 500, 500), (100, 100))
        self.assertEqual(out.size, (100, 100))

    def test_empty_returns_none(self):
        img = Image.new("RGB", (100, 100))
        self.assertIsNone(capture.crop_logical(img, (10, 10, 10, 50), (100, 100)))
        self.assertIsNone(capture.crop_logical(img, (0, 0, 10, 10), (0, 0)))

    def test_selection_minimum(self):
        self.assertFalse(capture.is_valid_selection(0, 0, 5, 50))
        self.assertFalse(capture.is_valid_selection(0, 0, 50, 9))
        self.assertTrue(capture.is_valid_selection(50, 50, 10, 10))


class EncodeTests(unittest.TestCase):
    def test_large_image_is_downscaled(self):
        img = Image.new("RGB", (4000, 2000), "white")
        data, mime = capture.encode_image(img, max_side=1600)
        import io

        out = Image.open(io.BytesIO(data))
        self.assertEqual(max(out.size), 1600)
        self.assertEqual(out.size, (1600, 800))
        self.assertEqual(mime, "image/png")

    def test_small_image_is_not_resized(self):
        img = Image.new("RGB", (300, 200), "white")
        data, _ = capture.encode_image(img, max_side=1600)
        import io

        self.assertEqual(Image.open(io.BytesIO(data)).size, (300, 200))

    def test_photo_like_uses_jpeg(self):
        rnd = random.Random(1)
        img = Image.new("RGB", (200, 200))
        img.putdata([(rnd.randrange(256), rnd.randrange(256), rnd.randrange(256)) for _ in range(40000)])
        _, mime = capture.encode_image(img)
        self.assertEqual(mime, "image/jpeg")

    def test_output_decodes(self):
        import io

        img = Image.new("RGBA", (50, 50), (10, 20, 30, 255))
        data, mime = capture.encode_image(img)
        self.assertEqual(Image.open(io.BytesIO(data)).mode, "RGB")


class MatchTests(unittest.TestCase):
    def test_single(self):
        r = capture.match_screens_to_monitors(
            [ScreenSpec(0, 0, 1280, 720, 1.5)], [MonitorRect(0, 0, 1920, 1080)]
        )
        self.assertEqual(r, [0])

    def test_equal_size_pairs_left_to_right_regardless_of_order(self):
        screens = [ScreenSpec(1920, 0, 1920, 1080, 1.0), ScreenSpec(0, 0, 1920, 1080, 1.0)]
        monitors = [MonitorRect(1920, 0, 1920, 1080), MonitorRect(0, 0, 1920, 1080)]
        r = capture.match_screens_to_monitors(screens, monitors)
        self.assertEqual(r, [0, 1])  # screen at x=1920 -> monitor at left=1920

    def test_mixed_sizes_and_scaling(self):
        screens = [ScreenSpec(0, 0, 1280, 720, 1.5), ScreenSpec(1280, 0, 2560, 1440, 1.0)]
        monitors = [MonitorRect(1920, 0, 2560, 1440), MonitorRect(0, 0, 1920, 1080)]
        self.assertEqual(capture.match_screens_to_monitors(screens, monitors), [1, 0])

    def test_fractional_rounding_tolerance(self):
        # 1536 x 864 logical at 1.25 -> 1920 x 1080
        r = capture.match_screens_to_monitors(
            [ScreenSpec(0, 0, 1536, 864, 1.25)], [MonitorRect(0, 0, 1919, 1080)]
        )
        self.assertEqual(r, [0])

    def test_leftover_screen_gets_leftover_monitor(self):
        screens = [ScreenSpec(0, 0, 1000, 1000, 1.0), ScreenSpec(1000, 0, 1111, 777, 1.0)]
        monitors = [MonitorRect(0, 0, 1000, 1000), MonitorRect(1000, 0, 1500, 900)]
        self.assertEqual(capture.match_screens_to_monitors(screens, monitors), [0, 1])

    def test_more_screens_than_monitors(self):
        screens = [ScreenSpec(0, 0, 100, 100, 1.0), ScreenSpec(100, 0, 100, 100, 1.0)]
        r = capture.match_screens_to_monitors(screens, [MonitorRect(0, 0, 100, 100)])
        self.assertEqual(r, [0, None])


if __name__ == "__main__":
    unittest.main()
