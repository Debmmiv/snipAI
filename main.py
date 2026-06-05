import sys
import threading
import keyboard
import pystray
from PIL import Image, ImageDraw
from PyQt6.QtWidgets import QApplication
from PyQt6.QtCore import QObject, pyqtSignal

from config import HOTKEY
from overlay import SnipOverlay
from capture import capture_region
from ai import ask_claude
from popup import SidePanel

app = QApplication(sys.argv)
app.setQuitOnLastWindowClosed(False)

panel = SidePanel()

class Bridge(QObject):
    snip_signal = pyqtSignal()
    answer_signal = pyqtSignal(str)
    loading_signal = pyqtSignal()
    error_signal = pyqtSignal(str)
    show_signal = pyqtSignal()

bridge = Bridge()
bridge.snip_signal.connect(lambda: open_overlay())
bridge.loading_signal.connect(panel.set_loading)
bridge.answer_signal.connect(panel.set_answer)
bridge.error_signal.connect(panel.set_error)
bridge.show_signal.connect(panel.show)

current_overlay = None
is_snipping = False

def open_overlay():
    global current_overlay, is_snipping
    if is_snipping:
        return
    is_snipping = True
    current_overlay = SnipOverlay(on_snip_complete)

def on_snip_complete(x1, y1, x2, y2):
    global is_snipping
    is_snipping = False
    def process():
        try:
            bridge.loading_signal.emit()
            image_base64 = capture_region(x1, y1, x2, y2)
            answer = ask_claude(image_base64)
            bridge.answer_signal.emit(answer)
        except Exception as e:
            bridge.error_signal.emit(str(e))
    threading.Thread(target=process, daemon=True).start()

def trigger_snip():
    bridge.snip_signal.emit()

def create_tray_image():
    img = Image.new("RGB", (64, 64), color="#1e1e2e")
    draw = ImageDraw.Draw(img)
    draw.rectangle([12, 12, 52, 52], fill="#cba6f7")
    draw.text((20, 20), "S", fill="white")
    return img

def show_panel(icon, item):
    bridge.show_signal.emit()

def quit_app(icon, item):
    icon.stop()
    keyboard.unhook_all()
    app.quit()

def start_tray():
    menu = pystray.Menu(
        pystray.MenuItem("Show Panel", show_panel),
        pystray.MenuItem("Quit", quit_app)
    )
    icon = pystray.Icon("SnipAI", create_tray_image(), "Snip AI", menu)
    icon.run()

threading.Thread(target=start_tray, daemon=True).start()

keyboard.add_hotkey(HOTKEY, trigger_snip, suppress=True)

print(f"Snip-AI running. Press {HOTKEY} to snip.")

sys.exit(app.exec())