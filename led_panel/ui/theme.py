"""Modern dark professional QSS stylesheet for LED Panel Controller."""

DARK_THEME_QSS = """
QWidget {
    background-color: #1b1b1c;
    color: #e8e8ea;
    font-family: "Segoe UI", "Inter", sans-serif;
    font-size: 13px;
}

QMainWindow {
    background-color: #1b1b1c;
}

QFrame#Sidebar {
    background-color: #222223;
    border-right: 1px solid #363638;
}

QLabel#BrandTitle {
    color: #f5f5f4;
    font-size: 15px;
    font-weight: 700;
    letter-spacing: 0px;
    background: transparent;
}

QLabel#BrandSubtitle {
    color: #bbbbbb;
    font-size: 11px;
    font-weight: 600;
    background: transparent;
}

QPushButton#NavButton {
    background-color: transparent;
    color: #b6b6b9;
    border: none;
    border-radius: 4px;
    text-align: left;
    padding: 9px 12px;
    font-size: 13px;
    font-weight: 500;
}

QPushButton#NavButton:hover {
    background-color: #303031;
    color: #f5f5f4;
}

QPushButton#NavButton[active="true"] {
    background-color: #414143;
    color: #e6e6e6;
    border-left: 2px solid #e6e6e6;
    font-weight: 600;
}

QFrame#TopBar {
    background-color: #222223;
    border-bottom: 1px solid #363638;
}

QFrame#PreviewStrip {
    background-color: #161617;
    border-bottom: 1px solid #363638;
}

QFrame#Card {
    background-color: #272728;
    border: 1px solid #39393b;
    border-radius: 4px;
}

QLabel#CardTitle {
    color: #f5f5f4;
    font-size: 13px;
    font-weight: 600;
    background: transparent;
}

QLabel#PageTitle {
    color: #f5f5f4;
    font-size: 19px;
    font-weight: 700;
    background: transparent;
}

QLabel#PageSubtitle {
    color: #b6b6b9;
    font-size: 12px;
    background: transparent;
}

QLabel#MutedLabel {
    color: #b6b6b9;
    background: transparent;
}

QLabel {
    background: transparent;
}

QPushButton {
    background-color: #363638;
    color: #e8e8ea;
    border: 1px solid #49494b;
    border-radius: 4px;
    padding: 6px 13px;
    font-weight: 500;
}

QPushButton:hover {
    background-color: #434345;
    border-color: #808085;
}

QPushButton:pressed {
    background-color: #202021;
}

QPushButton:disabled {
    background-color: #272728;
    color: #808085;
    border-color: #363638;
}

QPushButton#PrimaryButton {
    background-color: #dededf;
    color: #19191a;
    border: 1px solid #e6e6e7;
    font-weight: 600;
}

QPushButton#PrimaryButton:hover {
    background-color: #bcbcc0;
}

QPushButton#PrimaryButton:disabled {
    background-color: #343436;
    color: #969699;
    border-color: #424245;
}

QPushButton#SuccessButton {
    background-color: #238636;
    color: #ffffff;
    border: 1px solid #2ea043;
    font-weight: 600;
}

QPushButton#SuccessButton:hover {
    background-color: #2ea043;
}

QPushButton#DangerButton {
    background-color: #6e2226;
    color: #ffdcd7;
    border: 1px solid #a4353b;
}

QPushButton#DangerButton:hover {
    background-color: #8f2d32;
}

QPushButton#ToolButton {
    background-color: #303032;
    border: 1px solid #49494b;
    padding: 5px 9px;
    border-radius: 4px;
}

QPushButton#ToolButton:checked {
    background-color: #414143;
    border-color: #e6e6e6;
    color: #e6e6e6;
    font-weight: 600;
}

QLineEdit, QPlainTextEdit, QTextEdit, QSpinBox, QComboBox, QTimeEdit {
    background-color: #1b1b1c;
    color: #f5f5f4;
    border: 1px solid #49494b;
    border-radius: 4px;
    padding: 5px 8px;
    selection-background-color: #57575c;
}

QLineEdit:focus, QPlainTextEdit:focus, QSpinBox:focus, QComboBox:focus, QTimeEdit:focus {
    border-color: #e6e6e6;
}

QComboBox::drop-down {
    border: none;
    width: 22px;
}

QComboBox QAbstractItemView {
    background-color: #272728;
    color: #f5f5f4;
    border: 1px solid #49494b;
    selection-background-color: #414143;
    selection-color: #e6e6e6;
}

QSlider::groove:horizontal {
    height: 5px;
    background: #39393b;
    border-radius: 3px;
}

QSlider::sub-page:horizontal {
    background: #bcbcc0;
    border-radius: 3px;
}

QSlider::handle:horizontal {
    background: #e8e8ea;
    border: 2px solid #e6e6e6;
    width: 14px;
    height: 14px;
    margin: -5px 0;
    border-radius: 8px;
}

QCheckBox, QRadioButton {
    spacing: 7px;
    background: transparent;
}

QCheckBox::indicator, QRadioButton::indicator {
    width: 16px;
    height: 16px;
    border-radius: 4px;
    border: 1px solid #808085;
    background: #1b1b1c;
}

QRadioButton::indicator {
    border-radius: 8px;
}

QCheckBox::indicator:checked, QRadioButton::indicator:checked {
    background-color: #bcbcc0;
    border-color: #e6e6e6;
}

QListWidget, QTableWidget {
    background-color: #1b1b1c;
    border: 1px solid #39393b;
    border-radius: 4px;
    alternate-background-color: #232324;
    outline: none;
}

QListWidget::item {
    padding: 7px 9px;
    border-radius: 5px;
}

QListWidget::item:selected {
    background-color: #414143;
    color: #e6e6e6;
}

QListWidget::item:hover {
    background-color: #303031;
}

QScrollArea {
    border: none;
    background: transparent;
}

QScrollBar:vertical {
    background: #1b1b1c;
    width: 9px;
    margin: 0;
}

QScrollBar::handle:vertical {
    background: #49494b;
    min-height: 24px;
    border-radius: 4px;
}

QScrollBar::handle:vertical:hover {
    background: #808085;
}

QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical,
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {
    height: 0px;
    width: 0px;
}

QTabWidget::pane {
    border: 1px solid #39393b;
    border-radius: 8px;
    background: #272728;
}

QTabBar::tab {
    background: #222223;
    color: #b6b6b9;
    padding: 7px 14px;
    border-top-left-radius: 6px;
    border-top-right-radius: 6px;
    margin-right: 3px;
}

QTabBar::tab:selected {
    background: #272728;
    color: #e6e6e6;
    border-bottom: 2px solid #e6e6e6;
}

QStatusBar {
    background-color: #222223;
    border-top: 1px solid #363638;
    color: #b6b6b9;
}
"""
