from PyQt6.QtWidgets import (QWidget, QLabel, QVBoxLayout, 
                              QPushButton, QScrollArea, QFrame)
from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtGui import QFont
from PyQt6.QtWidgets import QApplication

class SidePanel(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Snip AI")
        self.setWindowFlags(
            Qt.WindowType.WindowStaysOnTopHint |
            Qt.WindowType.Tool  
        )
        self.setFixedWidth(350)
        self.setMinimumHeight(500)
        self.setStyleSheet("background-color: #1e1e2e; color: #cdd6f4;")

        # Position it on the right side of the screen
        from PyQt6.QtWidgets import QApplication
        screen = QApplication.primaryScreen().geometry()
        self.move(screen.width() - 360, 100)

        layout = QVBoxLayout()
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(8)

        # Close button
        close_btn = QPushButton("Hide Panel")
        close_btn.setStyleSheet("""
            padding: 8px; 
            background: #313244; 
            border: none; 
            border-radius: 4px;
            color: #cdd6f4;
            font-size: 12px;
        """)
        close_btn.clicked.connect(self.hide)  # hide instead of close
        layout.addWidget(close_btn)

        # Quit button
        quit_btn = QPushButton("Quit App")
        quit_btn.setStyleSheet("""
            padding: 8px; 
            background: #ff5555; 
            border: none; 
            border-radius: 4px;
            color: white;
            font-size: 12px;
        """)
        quit_btn.clicked.connect(lambda: QApplication.quit())
        layout.addWidget(quit_btn)

        # Header
        header = QLabel("Snip AI")
        header.setStyleSheet("font-size: 16px; font-weight: bold; color: #cba6f7; padding: 4px;")
        layout.addWidget(header)

        # Divider
        line = QFrame()
        line.setFrameShape(QFrame.Shape.HLine)
        line.setStyleSheet("color: #313244;")
        layout.addWidget(line)

        # Status label
        self.status_label = QLabel(f"Press Ctrl+Shift+S to snip")
        self.status_label.setStyleSheet("font-size: 11px; color: #6c7086; padding: 2px;")
        self.status_label.setWordWrap(True)
        layout.addWidget(self.status_label)

        # Scrollable answer area
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setStyleSheet("border: none;")

        self.answer_label = QLabel("Waiting for a snip...")
        self.answer_label.setWordWrap(True)
        self.answer_label.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.answer_label.setStyleSheet("""
            font-size: 13px; 
            padding: 10px; 
            color: #cdd6f4;
            line-height: 1.5;
        """)
        self.answer_label.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        scroll.setWidget(self.answer_label)
        layout.addWidget(scroll)

        # Copy button
        self.copy_btn = QPushButton("Copy Answer")
        self.copy_btn.setStyleSheet("""
            padding: 8px; 
            background: #313244; 
            border: none; 
            border-radius: 4px;
            color: #cdd6f4;
            font-size: 12px;
        """)
        self.copy_btn.clicked.connect(self.copy_answer)
        layout.addWidget(self.copy_btn)

        self.setLayout(layout)
        self.show()

    def set_loading(self):
        self.status_label.setText("⏳ Asking AI...")
        self.answer_label.setText("Thinking...")

    def set_answer(self, answer):
        self.status_label.setText("✅ Done — Press Ctrl+Shift+S to snip again")
        self.answer_label.setText(answer)

    def set_error(self, error):
        self.status_label.setText("❌ Error occurred")
        self.answer_label.setText(f"Error: {error}")

    def copy_answer(self):
        from PyQt6.QtWidgets import QApplication
        QApplication.clipboard().setText(self.answer_label.text())
        self.copy_btn.setText("Copied!")
        QTimer.singleShot(2000, lambda: self.copy_btn.setText("Copy Answer"))