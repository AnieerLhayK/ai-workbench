"""Shared desktop tokens. All screen families use the same chrome and typography."""
from PySide6.QtCore import QByteArray, Qt
from PySide6.QtGui import QColor, QGuiApplication, QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer
from pathlib import Path

from ..theme import DARK, FONT_FAMILIES, LIGHT, Tokens, is_dark, theme  # noqa: F401 (re-exported)

PATHS = {
    "diary": '<path d="M6 3h8l4 4v14H6zM14 3v5h4M9 12h6m-6 4h6"/>',
    "development": '<path d="m8 7-5 5 5 5m8-10 5 5-5 5m-3-12-2 18"/>',
    "work": '<rect x="3" y="7" width="18" height="14" rx="2"/><path d="M8 7V4h8v3M3 12h18m-11 0v3h4v-3"/>',
    "personal": '<path d="M5 3h14v18H5zm4 5h6m-6 4h6m-6 4h4"/>',
    "report": '<path d="M4 20V11h4v9m3 0V6h4v14m3 0V3h4v17"/>',
    "sources": '<ellipse cx="12" cy="5" rx="8" ry="3"/><path d="M4 5v14c0 4 16 4 16 0V5M4 12c0 4 16 4 16 0"/>',
    "cycles": '<circle cx="12" cy="12" r="9"/><path d="M12 6v6l4 2"/>',
    "trash": '<path d="M4 6h16M9 6V3h6v3M6 6l1 15h10l1-15M10 10v7m4-7v7"/>',
    "settings": '<path d="m9 3-1 3-3 1 1 3-2 2 2 2-1 3 3 1 1 3h6l1-3 3-1-1-3 2-2-2-2 1-3-3-1-1-3z"/><circle cx="12" cy="12" r="3"/>',
}


def icon(kind, color="#1c1b18"):
    svg = f'<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="{color}" stroke-width="1.5" stroke-linecap="square" stroke-linejoin="miter">{PATHS.get(kind, PATHS["diary"])}</svg>'
    pixmap = QPixmap(28, 28)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    QSvgRenderer(QByteArray(svg.encode())).render(painter)
    painter.end()
    return QIcon(pixmap)


def stylesheet(mode):
    t = theme(mode)
    fonts = ", ".join(f"'{name}'" for name in FONT_FAMILIES)
    check = (Path(__file__).resolve().parents[1] / "assets" / "check.svg").as_posix()
    return f"""
    QWidget {{ background:{t.bg}; color:{t.text}; font-family:{fonts}; font-size:16px; }}
    QMainWindow {{ background:{t.bg}; }}
    #cycleStatus {{ background:{t.bg}; border-bottom:1px solid {t.border}; }}
    QPushButton#statusCapsule {{
        background:{t.surface}; color:{t.text}; border:1px solid {t.border};
        border-radius:16px; padding:6px 14px; font-size:14px; font-weight:600; text-align:left;
    }}
    QPushButton#statusCapsule:hover {{ background:{t.hover}; border-color:{t.input_border}; }}
    QPushButton#statusCapsule:pressed {{ background:{t.press}; }}
    QPushButton#statusCapsule:checked {{ background:{t.selected}; border-color:{t.accent}; }}
    QPushButton#statusCapsule:focus {{ border:1px solid {t.accent}; }}
    #cycleDrawerCard {{
        background:{t.surface}; border:1px solid {t.border}; border-radius:12px;
    }}
    #cycleRow {{
        background:transparent; border-radius:8px;
    }}
    #cycleRow:hover {{ background:{t.hover}; }}
    #cycleRow QLabel {{ background:transparent; font-size:14px; }}
    #cycleRow QPushButton {{
        background:{t.bg}; border:1px solid {t.input_border}; border-radius:6px;
        padding:4px 12px; font-size:13px; font-weight:600;
    }}
    #cycleRow QPushButton:hover {{ background:{t.selected}; border-color:{t.accent}; }}
    #cycleRow QPushButton:pressed {{ background:{t.press}; }}
    #cycleBadge {{
        border-radius:5px; padding:2px 8px; font-size:12px; font-weight:700;
    }}
    #cycleStatus QPushButton#cycleQuickAction {{
        background:transparent; border:1px solid {t.border}; border-radius:6px;
        padding:4px 10px; font-size:13px;
    }}
    #cycleStatus QPushButton#cycleQuickAction:hover {{ background:{t.hover}; border-color:{t.input_border}; }}
    #rail {{ background:{t.rail}; border-right:1px solid {t.border}; }}
    #brand {{ font-size:22px; font-weight:700; background:transparent; padding:14px 0 22px; }}
    #brandMark {{ background:{t.accent}; }}
    #rail QPushButton {{ background:transparent; text-align:left; padding:11px 14px; border:0; font-size:17px; border-radius:8px; }}
    #rail QPushButton:checked {{ background:{t.selected}; font-weight:700; }}
    #rail QPushButton:hover {{ background:{t.selected}; color:{t.text}; }}
    #rail QPushButton:pressed {{ background:{t.press}; color:{t.text}; }}
    #railLine {{ background:{t.border}; border:0; max-height:1px; }}
    QPushButton {{ padding:8px 16px; border:1px solid {t.input_border}; border-radius:8px; background:{t.surface}; }}
    QPushButton:hover {{ background:{t.hover}; border-color:{t.muted}; }}
    QPushButton:pressed {{ background:{t.press}; border-color:{t.muted}; }}
    QPushButton:focus {{ border-color:{t.accent}; }}
    QPushButton#settingsSection {{ background:transparent; border:0; border-radius:8px; text-align:left; font-size:17px; font-weight:700; padding:10px 12px; }}
    QPushButton#settingsSection:hover {{ background:{t.selected}; }}
    QPushButton#settingsSection:pressed {{ background:{t.press}; }}
    QLabel#settingsHeading {{ font-size:24px; font-weight:700; padding:0 0 4px; }}
    QPushButton:disabled {{ color:{t.muted}; border-color:{t.border}; background:{t.rail}; }}
    QPushButton::menu-indicator {{ image:none; width:0; }}
    QPushButton#primary, #rail QPushButton#primary {{ background:{t.accent}; color:{t.on_accent}; border:0; border-radius:8px; font-weight:700; text-align:center; }}
    QPushButton#primary:hover, #rail QPushButton#primary:hover {{ background:{t.accent_hover}; color:{t.on_accent}; }}
    QPushButton#primary:pressed, #rail QPushButton#primary:pressed {{ background:{t.accent_press}; color:{t.on_accent}; }}
    QPushButton#primary:disabled {{ background:{t.border}; color:{t.muted}; }}
    QLineEdit, QDateEdit, QTimeEdit, QSpinBox, QComboBox {{ background:{t.surface}; border:1px solid {t.input_border}; border-radius:8px; padding:8px 10px; selection-background-color:{t.accent}; selection-color:{t.on_accent}; }}
    QLineEdit:focus, QDateEdit:focus, QTimeEdit:focus, QSpinBox:focus, QComboBox:focus {{ border:1px solid {t.accent}; }}
    QLineEdit:hover, QDateEdit:hover, QTimeEdit:hover, QSpinBox:hover, QComboBox:hover {{ border-color:{t.text}; }}
    QComboBox::drop-down, QDateEdit::drop-down {{ border:0; width:22px; }}
    QTextEdit, QTextBrowser {{ border:0; border-radius:0; padding:12px 4px; font-size:17px; selection-background-color:{t.accent}; selection-color:{t.on_accent}; }}
    QTextEdit#settingsInput {{ background:{t.surface}; border:1px solid {t.input_border}; border-radius:8px; padding:6px 10px; font-size:15px; }}
    QTextEdit#settingsInput:hover {{ border-color:{t.text}; }}
    QTextEdit#settingsInput:focus {{ border:1px solid {t.accent}; }}
    QTextEdit#body {{ font-size:22px; }}
    QTextBrowser#reader {{ font-size:20px; padding:12px 4px; }}
    #title {{ font-size:36px; font-weight:700; border:0; border-bottom:1px solid {t.border}; border-radius:0; padding:12px 0; }}
    #title:focus {{ border:0; border-bottom:1px solid {t.accent}; }}
    #heading {{ font-size:30px; font-weight:700; border:0; border-bottom:1px solid {t.border}; padding-bottom:10px; }}
    #muted {{ color:{t.muted}; background:transparent; font-size:14px; }}
    #message {{ color:{t.warn}; padding:8px 0; }}
    QListWidget {{ border:0; outline:0; padding:0; }}
    QListWidget::item {{ padding:16px 10px; border-radius:0; margin:0; }}
    QListWidget::item:selected {{ background:{t.selected}; color:{t.text}; }}
    QTableWidget {{ border:1px solid {t.border}; gridline-color:{t.border}; selection-background-color:{t.selected}; selection-color:{t.text}; }}
    QHeaderView::section {{ background:{t.rail}; border:0; border-bottom:1px solid {t.text}; padding:10px; text-align:left; font-weight:700; }}
    QSplitter::handle {{ background:{t.border}; width:1px; }}
    QScrollArea {{ border:0; }}
    QCheckBox {{ spacing:8px; }}
    QCheckBox::indicator {{ width:18px; height:18px; border:1px solid {t.muted}; border-radius:5px; background:{t.bg}; }}
    QCheckBox::indicator:checked {{ background:{t.accent}; border:1px solid {t.accent}; image:url('{check}'); }}
    QTabWidget::pane {{ border:0; }}
    QTabBar::tab {{ padding:10px 18px; border-bottom:2px solid transparent; }}
    QTabBar::tab:selected {{ border-bottom:2px solid {t.accent}; color:{t.accent}; font-weight:700; }}
    QToolTip {{ background:{t.rail}; color:{t.text}; border:1px solid {t.border}; }}
    QMenu {{ border:1px solid {t.border}; border-radius:8px; padding:4px; }}
    QMenu::item {{ padding:8px 18px; border-radius:6px; }}
    QMenu::item:selected {{ background:{t.selected}; }}
    """
