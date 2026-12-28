"""Dark theme (Saleae Logic 2 style)."""
import sys

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont, QPalette

# Surfaces
BG0 = "#141414"      # deepest (gaps between panels)
BG1 = "#1c1c1c"      # plot / lanes
BG2 = "#232323"      # side panels, bars
BG3 = "#2c2c2c"      # inputs, buttons
BG4 = "#363636"      # hover
BORDER = "#383838"
GRID = "#2f2f2f"
TEXT = "#d4d4d4"
TEXT_HI = "#f0f0f0"
MUTED = "#8a8a8a"
DIM = "#5f5f5f"
ACCENT = "#2a9be6"
ACCENT_HI = "#45adf0"
REC = "#e5484d"
SEL = (42, 155, 230, 38)          # selection fill rgba
SEL_EDGE = (42, 155, 230, 160)
MEAS = (255, 255, 255, 14)

# Channel colours: resistor colour code, the same order Logic 2 uses
CHANNEL_COLORS = ["#c9c9c9", "#b97a5e", "#e8495e", "#f29b38",
                  "#efd34a", "#4cbf6a", "#3d8fe0", "#9a6ae0"]

MARKER_COLORS = ["#4cc9f0", "#f72585", "#b5e48c", "#ffb703"]


def channel_color(i):
    return CHANNEL_COLORS[i % len(CHANNEL_COLORS)]


def ui_font(size=9, bold=False):
    fam = "Segoe UI" if sys.platform == "win32" else "Inter"
    f = QFont(fam)
    f.setPointSizeF(size)
    if bold:
        f.setWeight(QFont.Weight.DemiBold)
    return f


def mono_font(size=9):
    fam = "Consolas" if sys.platform == "win32" else "DejaVu Sans Mono"
    f = QFont(fam)
    f.setPointSizeF(size)
    return f


def apply_palette(app):
    p = QPalette()
    c = QColor
    p.setColor(QPalette.Window, c(BG2))
    p.setColor(QPalette.WindowText, c(TEXT))
    p.setColor(QPalette.Base, c(BG3))
    p.setColor(QPalette.AlternateBase, c(BG2))
    p.setColor(QPalette.Text, c(TEXT))
    p.setColor(QPalette.Button, c(BG3))
    p.setColor(QPalette.ButtonText, c(TEXT))
    p.setColor(QPalette.Highlight, c(ACCENT))
    p.setColor(QPalette.HighlightedText, c("#ffffff"))
    p.setColor(QPalette.ToolTipBase, c(BG3))
    p.setColor(QPalette.ToolTipText, c(TEXT))
    p.setColor(QPalette.PlaceholderText, c(DIM))
    p.setColor(QPalette.Disabled, QPalette.Text, c(DIM))
    p.setColor(QPalette.Disabled, QPalette.ButtonText, c(DIM))
    p.setColor(QPalette.Disabled, QPalette.WindowText, c(DIM))
    app.setPalette(p)
    app.setFont(ui_font(9))
    app.setStyleSheet(QSS)


QSS = f"""
QMainWindow, QDialog {{ background: {BG0}; }}
QWidget {{ color: {TEXT}; }}
QToolTip {{ background: {BG3}; color: {TEXT}; border: 1px solid {BORDER}; padding: 4px 6px; }}

QMenuBar {{ background: {BG2}; color: {TEXT}; border-bottom: 1px solid {BG0}; padding: 1px 4px; }}
QMenuBar::item {{ background: transparent; padding: 4px 8px; }}
QMenuBar::item:selected {{ background: {BG4}; border-radius: 3px; }}
QMenu {{ background: {BG3}; border: 1px solid {BORDER}; padding: 4px 0; }}
QMenu::item {{ padding: 5px 28px 5px 22px; }}
QMenu::item:selected {{ background: {ACCENT}; color: white; }}
QMenu::item:disabled {{ color: {DIM}; }}
QMenu::separator {{ height: 1px; background: {BORDER}; margin: 4px 8px; }}
QMenu::indicator {{ width: 12px; height: 12px; left: 6px; }}

QPushButton {{ background: {BG3}; border: 1px solid {BORDER}; border-radius: 3px; padding: 5px 12px; }}
QPushButton:hover {{ background: {BG4}; }}
QPushButton:pressed {{ background: {BG1}; }}
QPushButton:disabled {{ color: {DIM}; border-color: #2e2e2e; background: {BG2}; }}
QPushButton:checked {{ background: {ACCENT}; border-color: {ACCENT}; color: white; }}
QPushButton[flat="true"] {{ background: transparent; border: none; }}
QPushButton[flat="true"]:hover {{ background: {BG4}; }}

QToolButton {{ background: transparent; border: none; border-radius: 3px; padding: 3px; }}
QToolButton:hover {{ background: {BG4}; }}
QToolButton:checked {{ background: {BG4}; }}

QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox, QPlainTextEdit, QTextEdit {{
    background: {BG3}; border: 1px solid {BORDER}; border-radius: 3px; padding: 3px 6px;
    selection-background-color: {ACCENT}; }}
QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus, QPlainTextEdit:focus {{ border-color: {ACCENT}; }}
QLineEdit:disabled, QSpinBox:disabled, QDoubleSpinBox:disabled, QComboBox:disabled {{ color: {DIM}; background: {BG2}; }}
QSpinBox::up-button, QSpinBox::down-button, QDoubleSpinBox::up-button, QDoubleSpinBox::down-button {{ width: 0; border: none; }}
QComboBox::drop-down {{ border: none; width: 18px; }}
QComboBox QAbstractItemView {{ background: {BG3}; border: 1px solid {BORDER}; selection-background-color: {ACCENT}; outline: 0; }}

QCheckBox {{ spacing: 6px; }}
QCheckBox::indicator {{ width: 13px; height: 13px; border: 1px solid #555; border-radius: 2px; background: {BG3}; }}
QCheckBox::indicator:checked {{ background: {ACCENT}; border-color: {ACCENT}; }}

QSlider::groove:horizontal {{ height: 2px; background: #4a4a4a; }}
QSlider::sub-page:horizontal {{ background: {ACCENT}; }}
QSlider::handle:horizontal {{ background: {TEXT_HI}; width: 12px; height: 12px; margin: -5px 0; border-radius: 6px; }}
QSlider::handle:horizontal:disabled {{ background: {DIM}; }}

QScrollBar:vertical {{ background: transparent; width: 10px; margin: 0; }}
QScrollBar::handle:vertical {{ background: #444; border-radius: 4px; min-height: 24px; margin: 2px; }}
QScrollBar::handle:vertical:hover {{ background: #555; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 0; }}
QScrollBar::handle:horizontal {{ background: #444; border-radius: 4px; min-width: 24px; margin: 2px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: none; }}

QSplitter::handle {{ background: {BG0}; }}
QSplitter::handle:vertical {{ height: 1px; }}
QSplitter::handle:horizontal {{ width: 1px; }}

QTabBar {{ background: transparent; }}
QTabBar::tab {{ background: transparent; color: {MUTED}; padding: 6px 12px; border: none; }}
QTabBar::tab:selected {{ background: {BG1}; color: {TEXT_HI}; }}
QTabBar::tab:hover:!selected {{ color: {TEXT}; }}
QTabBar::close-button {{ subcontrol-position: right; }}

QTableWidget, QTreeWidget, QListWidget {{ background: {BG2}; border: none; gridline-color: {BORDER}; outline: 0; }}
QTableWidget::item:selected, QListWidget::item:selected, QTreeWidget::item:selected {{ background: {BG4}; color: {TEXT_HI}; }}
QHeaderView::section {{ background: {BG2}; color: {MUTED}; border: none; border-bottom: 1px solid {BORDER}; padding: 4px; }}

QStatusBar {{ background: {BG2}; border-top: 1px solid {BG0}; }}
QProgressDialog {{ background: {BG2}; }}
QProgressBar {{ background: {BG3}; border: none; border-radius: 2px; height: 6px; text-align: center; }}
QProgressBar::chunk {{ background: {ACCENT}; border-radius: 2px; }}
QScrollArea {{ border: none; background: transparent; }}
"""


_bg_n = [0]


def paint_bg(w, color, extra=""):
    """Background for one container only (stylesheet does not leak to children)."""
    if not w.objectName():
        _bg_n[0] += 1
        w.setObjectName(f"bg{_bg_n[0]}")
    w.setAttribute(Qt.WA_StyledBackground, True)
    w.setStyleSheet(f"#{w.objectName()} {{ background: {color}; {extra} }}")
