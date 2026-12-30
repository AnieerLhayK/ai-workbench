import re

import pytest

from ai_workbench.e_diary.style import stylesheet, theme


def luminance(color):
    channels = [int(color[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    linear = [c / 12.92 if c <= .03928 else ((c + .055) / 1.055) ** 2.4 for c in channels]
    return .2126 * linear[0] + .7152 * linear[1] + .0722 * linear[2]


def contrast(a, b):
    high, low = sorted((luminance(a), luminance(b)), reverse=True)
    return (high + .05) / (low + .05)


@pytest.mark.parametrize("mode", ["light", "dark"])
def test_theme_tokens_are_valid_and_readable(mode):
    tokens = theme(mode)
    for name in ("bg", "rail", "text", "muted", "border", "selected", "accent", "on_accent", "warn", "ok", "press", "accent_hover", "accent_press"):
        assert re.fullmatch(r"#[0-9a-f]{6}", getattr(tokens, name)), name
    assert contrast(tokens.text, tokens.bg) >= 4.5
    assert contrast(tokens.text, tokens.selected) >= 4.5
    assert contrast(tokens.on_accent, tokens.accent) >= 3.5
    assert contrast(tokens.warn, tokens.bg) >= 4.5 and contrast(tokens.ok, tokens.bg) >= 4.5


@pytest.mark.parametrize("mode", ["light", "dark"])
def test_stylesheet_uses_tokens_only(mode):
    sheet = stylesheet(mode)
    assert "#397eaf" not in sheet.lower()
    assert theme(mode).accent in sheet
    assert theme(mode).bg in sheet
    allowed = {v.lower() for v in vars(theme(mode)).values() if isinstance(v, str) and v.startswith("#")}
    assert set(re.findall(r"#[0-9a-fA-F]{6}\b", sheet.lower())) <= allowed


@pytest.mark.parametrize("mode", ["light", "dark"])
def test_interactive_states_are_readable(mode):
    t = theme(mode)
    assert contrast(t.muted, t.bg) >= 4.5 and contrast(t.muted, t.rail) >= 4.0
    assert contrast(t.muted, t.selected) >= 3.0
    assert contrast(t.input_border, t.surface) >= 3.0


def test_modes_differ():
    assert theme("light").bg == "#f4f0e6" and theme("dark").bg == "#282828"


def test_reading_column_centers_and_shrinks(qt_app):
    from ai_workbench.e_diary.app import create_window

    window = create_window(demo=True)
    try:
        window.show()
        editor = window.editor
        for width in (1800, 1100):
            window.resize(width, 850)
            qt_app.processEvents()
            column = editor.column.geometry()
            available = editor.width() - 2 * editor.layout().contentsMargins().left()
            assert column.width() == min(720, available)
            assert abs(column.center().x() - editor.rect().center().x()) <= 1
            # Header, title and body share one left edge inside the column.
            assert editor.title.geometry().left() == editor.stack.geometry().left() == editor.date.geometry().left()
    finally:
        window.close()



def test_system_theme_matches_qt(qt_app):
    from PySide6.QtCore import Qt

    dark = qt_app.styleHints().colorScheme() == Qt.ColorScheme.Dark
    assert theme("system") == theme("dark" if dark else "light")
def test_experiment_box_uses_shared_tokens_for_both_modes():
    from ai_workbench.experiment_box.style import stylesheet
    from ai_workbench.theme import theme

    for mode in ("light", "dark"):
        sheet = stylesheet(mode)
        assert theme(mode).accent in sheet and theme(mode).bg in sheet
        assert "#61b9d0" not in sheet and "#101b27" not in sheet


def test_e_diary_style_reexports_shared_theme():
    from ai_workbench import theme as shared
    from ai_workbench.e_diary import style

    assert style.theme is shared.theme and style.Tokens is shared.Tokens


def test_chatter_css_mirrors_native_tokens():
    from pathlib import Path
    from ai_workbench.theme import DARK, LIGHT

    css = (Path(__file__).resolve().parents[1] / "frontend" / "e-chatter" / "src" / "style.css").read_text(encoding="utf-8")
    root, dark = css.split("\n", 2)[0], css.split("\n", 2)[1]
    for tokens, block in ((LIGHT, root), (DARK, dark)):
        for key, var in (("bg", "--bg"), ("rail", "--rail"), ("text", "--text"), ("muted", "--muted"),
                         ("border", "--border"), ("selected", "--selected"), ("accent", "--blue"),
                         ("on_accent", "--on-accent"), ("accent_hover", "--blue-hover"),
                         ("accent_press", "--blue-press"), ("press", "--press")):
            assert f"{var}:{tokens[key]}" in block, (var, tokens[key])
