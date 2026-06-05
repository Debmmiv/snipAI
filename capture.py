import mss
import mss.tools
from PIL import Image
import base64
import io

def capture_region(x1, y1, x2, y2):
    # Make sure x1 is always the left side
    left = min(x1, x2)
    top = min(y1, y2)
    right = max(x1, x2)
    bottom = max(y1, y2)

    # Take a screenshot of just that region
    with mss.mss() as sct:
        region = {"top": top, "left": left, "width": right - left, "height": bottom - top}
        screenshot = sct.grab(region)

    # Convert it to a Pillow imageSS
    img = Image.frombytes("RGB", screenshot.size, screenshot.bgra, "raw", "BGRX")

    # Convert image to base64 (a text format we can send to the AI)
    buffer = io.BytesIO()
    img.save(buffer, format="PNG")
    img_base64 = base64.b64encode(buffer.getvalue()).decode("utf-8")

    return img_base64