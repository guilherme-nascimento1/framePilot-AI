"""Design system: paleta, tipografia e folha de estilo (QSS)."""
from __future__ import annotations

from PySide6.QtGui import QFont, QFontDatabase
from PySide6.QtWidgets import QApplication

BG = "#101114"
SIDEBAR = "#17191E"
PANEL = "#1C1F25"
PANEL_ALT = "#21252C"
BORDER = "#30343D"
TEXT = "#F1F2F4"
TEXT_DIM = "#969CA8"
ACCENT = "#D94B4B"
ACCENT_HOVER = "#E45C5C"
BLUE = "#6D8DFF"
GREEN = "#3DBB83"
AMBER = "#E0A33A"
RADIUS = 8

FONT_CANDIDATES = ["Inter", "Segoe UI Variable Text", "Segoe UI", "Arial"]


def pick_font_family() -> str:
    families = set(QFontDatabase.families())
    for name in FONT_CANDIDATES:
        if name in families:
            return name
    return QApplication.font().family()


def apply_theme(app: QApplication) -> None:
    app.setStyle("Fusion")
    family = pick_font_family()
    font = QFont(family)
    font.setPixelSize(13)
    app.setFont(font)
    app.setStyleSheet(build_qss(family))


def build_qss(family: str) -> str:
    return f"""
* {{ font-family: "{family}"; font-size: 13px; color: {TEXT}; outline: 0; }}
QWidget {{ background: transparent; }}
QMainWindow, QDialog, QMessageBox {{ background: {BG}; }}
QToolTip {{ background: {PANEL_ALT}; color: {TEXT}; border: 1px solid {BORDER}; padding: 5px 8px; border-radius: 6px; }}

#Sidebar {{ background: {SIDEBAR}; border-right: 1px solid {BORDER}; }}
#Topbar {{ background: {SIDEBAR}; border-bottom: 1px solid {BORDER}; }}
#Content {{ background: {BG}; }}
#StatusBar {{ background: {SIDEBAR}; border-top: 1px solid {BORDER}; }}
#StatusBar QLabel {{ color: {TEXT_DIM}; font-size: 12px; }}

QLabel#H1 {{ font-size: 26px; font-weight: 700; }}
QLabel#H2 {{ font-size: 17px; font-weight: 600; }}
QLabel#H3 {{ font-size: 13px; font-weight: 600; color: {TEXT_DIM}; }}
QLabel#Dim {{ color: {TEXT_DIM}; }}
QLabel#Small {{ color: {TEXT_DIM}; font-size: 12px; }}
QLabel#Mono {{ font-family: Consolas, "Cascadia Mono", monospace; }}

QFrame#Card, QFrame#Panel {{ background: {PANEL}; border: 1px solid {BORDER}; border-radius: {RADIUS + 2}px; }}
QFrame#Card:hover {{ border-color: #444A56; }}
QFrame#Card[selected="true"] {{ border: 1px solid {BLUE}; }}
QFrame#Banner {{ background: #2A2218; border: 1px solid #5A4720; border-radius: {RADIUS}px; }}
QFrame#BannerInfo {{ background: #1A2236; border: 1px solid #2E3F6B; border-radius: {RADIUS}px; }}
QFrame#Separator {{ background: {BORDER}; max-height: 1px; min-height: 1px; border: 0; }}

QPushButton {{ background: {PANEL_ALT}; border: 1px solid {BORDER}; border-radius: 7px; padding: 7px 14px; font-weight: 500; }}
QPushButton:hover {{ background: #2A2F38; border-color: #444A56; }}
QPushButton:pressed {{ background: #1A1D23; }}
QPushButton:disabled {{ color: #5A606C; background: {PANEL}; border-color: #262A31; }}
QPushButton[primary="true"] {{ background: {ACCENT}; border-color: {ACCENT}; color: white; font-weight: 600; }}
QPushButton[primary="true"]:hover {{ background: {ACCENT_HOVER}; border-color: {ACCENT_HOVER}; }}
QPushButton[primary="true"]:disabled {{ background: #4A2A2C; border-color: #4A2A2C; color: #8C7070; }}
QPushButton[flat="true"] {{ background: transparent; border-color: transparent; }}
QPushButton[flat="true"]:hover {{ background: {PANEL_ALT}; }}
QPushButton[danger="true"]:hover {{ border-color: {ACCENT}; color: #FF8A8A; }}
QPushButton[chip="true"] {{ border-radius: 14px; padding: 4px 12px; background: transparent; color: {TEXT_DIM}; }}
QPushButton[chip="true"]:checked {{ background: #2B2F3A; border-color: {BLUE}; color: {TEXT}; }}

QToolButton#Nav {{ background: transparent; border: 0; border-radius: 8px; padding: 9px 12px; text-align: left; color: {TEXT_DIM}; font-weight: 500; }}
QToolButton#Nav:hover {{ background: #20232A; color: {TEXT}; }}
QToolButton#Nav:checked {{ background: #2A2D36; color: {TEXT}; }}
QToolButton#TopBtn {{ background: transparent; border: 0; border-radius: 7px; padding: 6px; }}
QToolButton#TopBtn:hover {{ background: #262A31; }}
QToolButton#Transport {{ background: {PANEL_ALT}; border: 1px solid {BORDER}; border-radius: 17px; padding: 7px; }}
QToolButton#Transport:hover {{ background: #2A2F38; }}

QLineEdit, QPlainTextEdit, QTextEdit, QSpinBox, QDoubleSpinBox, QComboBox {{
    background: #14161A; border: 1px solid {BORDER}; border-radius: 7px; padding: 6px 9px;
    selection-background-color: {BLUE}; selection-color: white; }}
QLineEdit:focus, QPlainTextEdit:focus, QTextEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus {{ border-color: {BLUE}; }}
QLineEdit:disabled, QSpinBox:disabled, QDoubleSpinBox:disabled, QComboBox:disabled {{ color: #5A606C; }}
QPlainTextEdit#Code {{ font-family: Consolas, "Cascadia Mono", monospace; font-size: 13px; padding: 12px; }}
QComboBox::drop-down {{ border: 0; width: 22px; }}
QComboBox QAbstractItemView {{ background: {PANEL_ALT}; border: 1px solid {BORDER}; selection-background-color: #2F3542; padding: 4px; }}
QSpinBox::up-button, QSpinBox::down-button, QDoubleSpinBox::up-button, QDoubleSpinBox::down-button {{ width: 0; }}

QListWidget, QTreeWidget, QTableWidget {{ background: {PANEL}; border: 1px solid {BORDER}; border-radius: {RADIUS}px; padding: 4px; }}
QListWidget::item {{ border-radius: 7px; padding: 4px; color: {TEXT}; }}
QListWidget::item:hover {{ background: #232730; }}
QListWidget::item:selected {{ background: #2B3245; border: 1px solid {BLUE}; color: {TEXT}; }}
QTreeWidget::item {{ padding: 4px 2px; border-radius: 5px; }}
QTreeWidget::item:hover {{ background: #232730; }}
QTreeWidget::item:selected {{ background: #2B3245; color: {TEXT}; }}
QHeaderView::section {{ background: {PANEL_ALT}; color: {TEXT_DIM}; border: 0; padding: 6px; }}

QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: #3A3F4A; border-radius: 4px; min-height: 30px; }}
QScrollBar::handle:vertical:hover {{ background: #4B5160; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
QScrollBar::handle:horizontal {{ background: #3A3F4A; border-radius: 4px; min-width: 30px; }}
QScrollBar::handle:horizontal:hover {{ background: #4B5160; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}

QSlider::groove:horizontal {{ height: 4px; background: #2D313A; border-radius: 2px; }}
QSlider::sub-page:horizontal {{ background: {ACCENT}; border-radius: 2px; }}
QSlider::handle:horizontal {{ background: {TEXT}; width: 12px; height: 12px; margin: -4px 0; border-radius: 6px; }}

QProgressBar {{ background: #14161A; border: 1px solid {BORDER}; border-radius: 6px; height: 8px; text-align: center; color: transparent; }}
QProgressBar::chunk {{ background: {BLUE}; border-radius: 5px; }}

QTabWidget::pane {{ border: 0; }}
QTabBar::tab {{ background: transparent; color: {TEXT_DIM}; padding: 8px 14px; border-bottom: 2px solid transparent; font-weight: 500; }}
QTabBar::tab:selected {{ color: {TEXT}; border-bottom: 2px solid {ACCENT}; }}
QTabBar::tab:hover {{ color: {TEXT}; }}

QMenu {{ background: {PANEL_ALT}; border: 1px solid {BORDER}; border-radius: 8px; padding: 5px; }}
QMenu::item {{ padding: 7px 22px 7px 14px; border-radius: 5px; }}
QMenu::item:selected {{ background: #313846; }}
QMenu::separator {{ height: 1px; background: {BORDER}; margin: 5px 8px; }}
QMenu::item:disabled {{ color: #5A606C; }}

QCheckBox {{ spacing: 8px; }}
QCheckBox::indicator {{ width: 16px; height: 16px; border-radius: 4px; border: 1px solid {BORDER}; background: #14161A; }}
QCheckBox::indicator:checked {{ background: {ACCENT}; border-color: {ACCENT}; }}
QGroupBox {{ border: 1px solid {BORDER}; border-radius: {RADIUS}px; margin-top: 12px; padding: 14px 12px 10px 12px; font-weight: 600; }}
QGroupBox::title {{ subcontrol-origin: margin; left: 12px; padding: 0 6px; color: {TEXT_DIM}; }}
QSplitter::handle {{ background: {BG}; }}
QSplitter::handle:horizontal {{ width: 6px; }}
QSplitter::handle:vertical {{ height: 6px; }}
"""
