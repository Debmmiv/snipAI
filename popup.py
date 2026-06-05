from PyQt6.QtWidgets import QWidget, QLabel, QVBoxLayout, QPushButton, QScrollArea
from PyQt6.QtCore import Qt

class AnswerPopup(QWidget):
    def __init__(self, answer_text):
        super().__init__()
        self.setWindowTitle("AI Answer")
        self.setWindowFlags(Qt.WindowType.WindowStaysOnTopHint)
        self.setMinimumWidth(400)
        self.setMaximumWidth(600)
        self.setStyleSheet("background-color: #1e1e2e; color: #cdd6f4; font-size: 14px;")

        layout = QVBoxLayout()

        # Label at the top
        title = QLabel("Answer")
        title.setStyleSheet("font-size: 16px; font-weight: bold; color: #cba6f7; padding: 8px;")
        layout.addWidget(title)

        # Scrollable answer area (in case answer is long)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        answer_label = QLabel(answer_text)
        answer_label.setWordWrap(True)
        answer_label.setStyleSheet("padding: 12px;")
        answer_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        scroll.setWidget(answer_label)
        layout.addWidget(scroll)

        # Close button
        close_btn = QPushButton("Close  (Esc)")
        close_btn.setStyleSheet("padding: 8px; background: #313244; border: none; border-radius: 4px;")
        close_btn.clicked.connect(self.close)
        layout.addWidget(close_btn)

        self.setLayout(layout)
        self.show()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:
            self.close()