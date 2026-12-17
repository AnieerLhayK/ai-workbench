"""Shared design tokens: off-white Swiss light and Gruvbox Material dark.

`theme(mode)` is the one Interface every native screen uses; the web UI of
e-Chatter mirrors the same values as CSS variables (frontend/e-chatter/src/style.css).
"""
from dataclasses import dataclass

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication

FONT_FAMILIES = ("Helvetica Neue", "Arial", "Segoe UI", "Microsoft YaHei UI")


def is_dark(mode):
    return mode == "dark" or (mode == "system" and QGuiApplication.styleHints().colorScheme() == Qt.ColorScheme.Dark)


@dataclass(frozen=True)
class Tokens:
    """Single source of colour for every native screen, delegate and chart."""
    dark: bool
    bg: str
    rail: str
    text: str
    muted: str
    border: str
    selected: str
    accent: str
    on_accent: str
    warn: str
    ok: str
    press: str
    accent_hover: str
    accent_press: str

    @property
    def icon_color(self):
        return self.text


LIGHT = dict(bg="#f4f0e6", rail="#ebe6d8", text="#1c1b18", muted="#6f6a5e", border="#cfc8b6",
             selected="#e3ddcb", accent="#d6402b", on_accent="#f4f0e6", warn="#93602d", ok="#4f6b2c",
             press="#d6cfba", accent_hover="#e0553f", accent_press="#b83522")
DARK = dict(bg="#282828", rail="#32302f", text="#d4be98", muted="#a89984", border="#504945",
            selected="#3c3836", accent="#d8734f", on_accent="#282828", warn="#d8a657", ok="#a9b665",
            press="#504945", accent_hover="#e1865f", accent_press="#c0623f")


def theme(mode):
    dark = is_dark(mode)
    return Tokens(dark=dark, **(DARK if dark else LIGHT))
