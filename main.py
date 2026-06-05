import sys
import threading
import keyboard
from PyQt6.QtWidgets import QApplication
from PyQt6.QtCore import QObject, pyqtSignal, QTimer

from config import HOTKEY
from overlay import SnipOverlay
from capture import capture_region
from ai import ask_claude
from popup import AnswerPopup

app = QApplication(sys.argv)
current_overlay = None
current_popup = None

# Bridge to safely send signals from keyboard thread to Qt main thread
class HotkeyBridge(QObject):
    snip_signal = pyqtSignal()
    show_answer_signal = pyqtSignal(str)

bridge = HotkeyBridge()

def on_snip_complete(x1, y1, x2, y2):
    # This runs after user selects region
    # Run in a thread so the UI doesn't freeze while waiting for AI
    def process():
        try:
            print("Capturing region...")
            image_base64 = capture_region(x1, y1, x2, y2)

            print("Asking AI...")
            answer = ask_claude(image_base64)

            # Show popup back on the main thread
            bridge.show_answer_signal.emit(answer)
        except Exception as e:
            print(f"Error: {e}")
            bridge.show_answer_signal.emit(f"Error: {e}")

    threading.Thread(target=process, daemon=True).start()

def show_answer(answer):
    global current_popup
    current_popup = AnswerPopup(answer)

def open_overlay():
    global current_overlay
    print("Opening overlay...")
    current_overlay = SnipOverlay(on_snip_complete)

# Connect signals to slots (thread-safe)
bridge.snip_signal.connect(open_overlay)
bridge.show_answer_signal.connect(show_answer)

def trigger_snip():
    print("Hotkey pressed!")
    bridge.snip_signal.emit()

# Listen for hotkey in background thread
keyboard.add_hotkey(HOTKEY, trigger_snip)
print(f"Snip-AI running. Press {HOTKEY} to snip.")

sys.exit(app.exec())