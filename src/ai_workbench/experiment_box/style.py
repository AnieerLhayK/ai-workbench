"""Native design tokens for the experiment box; colours come from the shared theme."""
from ..theme import FONT_FAMILIES, theme


def stylesheet(mode="system"):
    t = theme(mode)
    fonts = ", ".join(f"'{name}'" for name in FONT_FAMILIES)
    return f"""
    QWidget {{ background:{t.bg}; color:{t.text}; font-family:{fonts}; font-size:16px; }}
    QMainWindow, QDialog {{ background:{t.bg}; }}
    QWidget#header {{ border-bottom:1px solid {t.border}; }}
    QLabel#brand {{ font-size:22px; font-weight:700; background:transparent; }}
    QLabel#heading {{ font-size:32px; font-weight:700; background:transparent; }}
    QLabel#sectionHeading {{ font-size:22px; font-weight:700; background:transparent; }}
    QLabel#muted, QLabel#hint {{ color:{t.muted}; background:transparent; }}
    QLabel#error {{ color:{t.err}; background:transparent; }}
    QLabel {{ background:transparent; }}
    QWidget#sidebar {{ background:{t.rail}; border-right:1px solid {t.border}; }}
    QWidget#assistantPanel {{ background:{t.rail}; border-left:1px solid {t.border}; }}
    QLabel#bubble {{ background:{t.selected}; border-radius:12px; padding:16px; }}
    QFrame#panel {{ background:{t.surface}; border:1px solid {t.border}; border-radius:12px; }}
    QFrame#panel QLabel {{ background:transparent; }}
    QPushButton {{ background:{t.surface}; border:1px solid {t.input_border}; border-radius:8px; padding:9px 16px; font-size:16px; }}
    QPushButton:hover {{ background:{t.hover}; border-color:{t.text}; }}
    QPushButton:pressed {{ background:{t.press}; border-color:{t.muted}; }}
    QPushButton:focus {{ border:1px solid {t.accent}; }}
    QPushButton:checked {{ background:{t.selected}; color:{t.accent}; border:1px solid {t.accent}; font-weight:700; }}
    QPushButton#primary {{ background:{t.accent}; color:{t.on_accent}; border:0; font-weight:700; }}
    QPushButton#primary:hover {{ background:{t.accent_hover}; }}
    QPushButton#primary:pressed {{ background:{t.accent_press}; }}
    QPushButton:disabled, QPushButton#primary:disabled {{ background:{t.rail}; color:{t.muted}; border:1px solid {t.border}; }}
    QLineEdit, QPlainTextEdit, QComboBox {{ background:{t.surface}; border:1px solid {t.input_border}; border-radius:8px; padding:10px 12px; selection-background-color:{t.accent}; selection-color:{t.on_accent}; }}
    QLineEdit:hover, QPlainTextEdit:hover, QComboBox:hover {{ border-color:{t.text}; }}
    QLineEdit:focus, QPlainTextEdit:focus, QComboBox:focus {{ border:1px solid {t.accent}; }}
    QComboBox::drop-down {{ border:0; width:22px; }}
    QComboBox QAbstractItemView {{ background:{t.surface}; border:1px solid {t.border}; selection-background-color:{t.selected}; selection-color:{t.text}; outline:0; }}
    QListWidget {{ background:{t.rail}; border:none; outline:none; }}
    QListWidget::item {{ border-bottom:1px solid {t.border}; padding:0; }}
    QListWidget::item:selected {{ background:{t.selected}; border:1px solid {t.accent}; border-radius:8px; }}
    QListWidget::item:hover:!selected {{ background:{t.bg}; }}
    QScrollArea {{ border:none; background:{t.bg}; }}
    QScrollBar:vertical {{ background:transparent; width:8px; }}
    QScrollBar::handle:vertical {{ background:{t.border}; border-radius:4px; min-height:30px; }}
    QScrollBar::handle:vertical:hover {{ background:{t.muted}; }}
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height:0; }}
    QDialogButtonBox {{ background:transparent; }}
    QToolTip {{ background:{t.rail}; color:{t.text}; border:1px solid {t.border}; }}
    """
