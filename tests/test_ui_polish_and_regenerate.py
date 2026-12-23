"""Regression tests for e-Diary regeneration reload/error UX, PullDownDrawer, ToastOverlay, and unified Swiss x Apple tokens."""
from pathlib import Path
import threading
import time

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from ai_workbench import app as muti_ai_app
from ai_workbench.e_diary.app import create_window
from ai_workbench.e_diary.library import DiaryError
from ai_workbench.experiment_box.style import stylesheet as experiment_stylesheet
from ai_workbench.theme import DARK, LIGHT, theme
from ai_workbench.ui_polish import PullDownDrawer, ToastOverlay


def _wait_idle(qt_app, jobs, timeout=5.0):
    deadline = time.monotonic() + timeout
    while jobs.state["pending"] and time.monotonic() < deadline:
        qt_app.processEvents()
        time.sleep(0.01)
    qt_app.processEvents()
    assert not jobs.state["pending"]


def test_e_diary_regenerate_reloads_editor_and_toasts_success(qt_app, tmp_path):
    ready, release = threading.Event(), threading.Event()

    class Adapter:
        def generate(self, *args):
            ready.set()
            release.wait(3)
            return {"title": "重新生成的标题", "body": "这是重新生成后的全新正文。", "files": []}

    window = create_window({"staging_root": str(tmp_path)}, demo=True)
    window.jobs.adapter = Adapter()
    window.navigate("personal")
    old_id = window.editor.record["id"]
    old_hash = window.editor.record["hash"]

    QTest.mouseClick(window.editor.regen, Qt.MouseButton.LeftButton)
    assert ready.wait(3)
    qt_app.processEvents()
    assert not window.editor.regen.isEnabled()
    assert not window.editor.comparison.isEnabled()
    assert not window.generate.isEnabled()

    release.set()
    _wait_idle(qt_app, window.jobs)

    assert window.editor.regen.isEnabled()
    assert window.editor.record["id"] == old_id
    assert window.editor.record["hash"] != old_hash
    assert window.editor.title.text() == "重新生成的标题"
    assert window.editor.body.toPlainText() == "这是重新生成后的全新正文。"
    assert any(card.level == "ok" and "重新生成已完成" in card.title_label.text() for card in window.toast.cards)
    window.close()


def test_e_diary_regenerate_failure_and_busy_show_persistent_error_toast_with_retry(qt_app, tmp_path):
    calls = []
    ready, release = threading.Event(), threading.Event()

    class Adapter:
        def generate(self, *args):
            calls.append(1)
            if len(calls) == 1:
                ready.set()
                release.wait(3)
                raise DiaryError("模拟模型超时")
            return {"title": "重试成功标题", "body": "重试后的新正文。", "files": []}

    window = create_window({"staging_root": str(tmp_path)}, demo=True)
    window.jobs.adapter = Adapter()
    window.navigate("personal")
    original_body = window.editor.body.toPlainText()

    QTest.mouseClick(window.editor.regen, Qt.MouseButton.LeftButton)
    assert ready.wait(3)
    qt_app.processEvents()

    # Submitting a second job while busy must push a persistent error toast.
    window.submit({"kind": "personal", "start": "2026-01-01T00:00:00+08:00", "end": "2026-01-08T00:00:00+08:00"})
    assert any(card.level == "error" and "已有生成任务正在运行" in card.detail_label.text() for card in window.toast.cards)

    release.set()
    _wait_idle(qt_app, window.jobs)
    assert window.editor.body.toPlainText() == original_body
    error_cards = [c for c in window.toast.cards if c.level == "error" and "模拟模型超时" in c.detail_label.text()]
    assert error_cards
    error_card = error_cards[-1]
    assert not error_card.timer.isActive()
    assert error_card.action_button is not None

    # Clicking Retry on the error toast succeeds and reloads the editor.
    QTest.mouseClick(error_card.action_button, Qt.MouseButton.LeftButton)
    _wait_idle(qt_app, window.jobs)
    assert window.editor.title.text() == "重试成功标题"
    assert window.editor.body.toPlainText() == "重试后的新正文。"
    window.close()


def test_cycle_status_drawer_toggle_and_interruptible_reversal(qt_app, tmp_path):
    window = create_window({"staging_root": str(tmp_path)}, demo=True)
    status = window.cycle_status
    assert not status.drawer.is_open
    QTest.mouseClick(status.capsule, Qt.MouseButton.LeftButton)
    qt_app.processEvents()
    assert status.drawer.is_open
    QTest.mouseClick(status.capsule, Qt.MouseButton.LeftButton)
    qt_app.processEvents()
    assert not status.drawer.is_open

    # Deterministic mid-flight reversal test with animations explicitly enabled.
    from PySide6.QtWidgets import QLabel, QWidget
    host = QWidget()
    host.resize(400, 300)
    content = QLabel("Drawer body")
    content.setFixedHeight(120)
    drawer = PullDownDrawer(content, host, reduced=False)
    drawer.set_open(True)
    drawer.group.setCurrentTime(120)
    mid_alpha = drawer.effect.opacity()
    assert 0.0 < mid_alpha < 1.0
    drawer.set_open(False)
    assert drawer.fade_track.startValue() == mid_alpha
    assert drawer.fade_track.endValue() == 0.0
    assert drawer.size_track.duration() == 160
    window.close()
    host.close()


def test_toast_overlay_caps_at_three_and_dismisses_top(qt_app):
    from PySide6.QtWidgets import QMainWindow
    win = QMainWindow()
    win.resize(800, 600)
    overlay = ToastOverlay(win, tokens=theme("light"), reduced=True)
    for i in range(4):
        overlay.push(f"通知 {i}", f"详情 {i}", level="ok")
    assert len(overlay.cards) == 3
    assert overlay.cards[-1].title_label.text() == "通知 3"
    assert overlay.dismiss_top() is True
    assert len(overlay.cards) == 2
    win.close()


def test_all_ai_workbench_apps_share_swiss_apple_tokens():
    assert muti_ai_app.PALETTES["light"]["bg"] == LIGHT["bg"]
    assert muti_ai_app.PALETTES["light"]["accent"] == LIGHT["accent"]
    assert muti_ai_app.PALETTES["dark"]["bg"] == DARK["bg"]
    assert muti_ai_app.PALETTES["dark"]["accent"] == DARK["accent"]
    for mode in ("light", "dark"):
        t = theme(mode)
        assert t.input_border in experiment_stylesheet(mode)
    css = (Path(__file__).resolve().parents[1] / "frontend" / "e-chatter" / "src" / "style.css").read_text(encoding="utf-8")
    assert f"--input-border:{LIGHT['input_border']}" in css
    assert f"--input-border:{DARK['input_border']}" in css
    assert "--ease-out:" in css and "--ease-drawer:" in css
