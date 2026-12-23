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
    surface: str
    text: str
    muted: str
    border: str
    input_border: str
    hover: str
    selected: str
    accent: str
    on_accent: str
    warn: str
    warn_bg: str
    ok: str
    ok_bg: str
    err: str
    err_bg: str
    press: str
    accent_hover: str
    accent_press: str

    @property
    def icon_color(self):
        return self.text


LIGHT = dict(
    bg="#f4f0e6", rail="#ebe6d8", surface="#faf7ef",
    text="#1c1b18", muted="#6f6a5e", border="#cfc8b6", input_border="#8a8272",
    hover="#e8e2d2", selected="#e3ddcb", press="#d6cfba",
    accent="#d6402b", on_accent="#f4f0e6", accent_hover="#e0553f", accent_press="#b83522",
    warn="#93602d", warn_bg="#f1e4cc",
    ok="#4f6b2c", ok_bg="#e3e8cf",
    err="#a1302a", err_bg="#f3dcd3",
)
DARK = dict(
    bg="#282828", rail="#32302f", surface="#32302f",
    text="#d4be98", muted="#a89984", border="#504945", input_border="#86796f",
    hover="#383533", selected="#3c3836", press="#504945",
    accent="#d8734f", on_accent="#282828", accent_hover="#e1865f", accent_press="#c0623f",
    warn="#d8a657", warn_bg="#3e3322",
    ok="#a9b665", ok_bg="#32361a",
    err="#ea6962", err_bg="#442b2a",
)


def theme(mode):
    dark = is_dark(mode)
    return Tokens(dark=dark, **(DARK if dark else LIGHT))
