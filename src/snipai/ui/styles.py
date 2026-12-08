"""Shared colors and one stylesheet for every window."""

BG = "#1e1e2e"
SURFACE = "#313244"
SURFACE_HOVER = "#45475a"
TEXT = "#cdd6f4"
MUTED = "#a6adc8"
ACCENT = "#cba6f7"
DANGER = "#f38ba8"
SUCCESS = "#a6e3a1"

APP_QSS = f"""
QWidget {{
    background-color: {BG};
    color: {TEXT};
    font-family: "Segoe UI", sans-serif;
    font-size: 13px;
}}
QLabel {{ background: transparent; }}
QLabel#title {{ font-size: 16px; font-weight: bold; color: {ACCENT}; }}
QLabel#status {{ color: {MUTED}; }}
QLabel#error {{ color: {DANGER}; }}
QLabel#note {{ color: {MUTED}; font-size: 12px; }}

QPushButton, QToolButton {{
    background-color: {SURFACE};
    color: {TEXT};
    border: none;
    border-radius: 6px;
    padding: 6px 10px;
}}
QPushButton:hover, QToolButton:hover {{ background-color: {SURFACE_HOVER}; }}
QPushButton:disabled {{ color: {MUTED}; background-color: {BG}; border: 1px solid {SURFACE}; }}
QPushButton#primary {{ background-color: {ACCENT}; color: {BG}; font-weight: bold; }}
QPushButton#primary:hover {{ background-color: #d8b9fa; }}
QPushButton#danger {{ color: {DANGER}; }}

QComboBox, QLineEdit, QSpinBox {{
    background-color: {SURFACE};
    border: 1px solid {SURFACE_HOVER};
    border-radius: 6px;
    padding: 5px 8px;
    selection-background-color: {ACCENT};
    selection-color: {BG};
}}
QComboBox QAbstractItemView {{
    background-color: {SURFACE};
    selection-background-color: {SURFACE_HOVER};
}}
QCheckBox {{ spacing: 8px; }}

QTextBrowser, QListWidget {{
    background-color: {SURFACE};
    border: 1px solid {SURFACE_HOVER};
    border-radius: 8px;
    padding: 8px;
}}
QListWidget::item {{ padding: 6px; border-radius: 4px; }}
QListWidget::item:selected {{ background-color: {SURFACE_HOVER}; color: {TEXT}; }}
"""
