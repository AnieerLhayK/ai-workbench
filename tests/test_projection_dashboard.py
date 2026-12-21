"""Portable Qt and Module acceptance tests for the projection dashboard."""
from __future__ import annotations

import os
from pathlib import Path

import pytest
from PySide6.QtCore import QCoreApplication, QElapsedTimer

from ai_workbench.app import Workbench, create_application
from ai_workbench.projections.backend import DemoProjectionAdapter
from ai_workbench.projections.models import TargetInspection
from ai_workbench.projections.service import ProjectionBoardModule
from ai_workbench.projections.window import LocalPreviewDialog, ProjectionDashboardWindow

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def _wait_until(predicate, timeout_ms: int = 4000) -> None:
    timer = QElapsedTimer()
    timer.start()
    while timer.elapsed() < timeout_ms:
        QCoreApplication.processEvents()
        if predicate():
            return
    assert predicate(), "Timed out waiting for Qt async condition"


@pytest.fixture(scope="module")
def qt_app():
    return create_application()


def test_fast_list_cache_and_isolated_timeout_retry(qt_app, tmp_path: Path):
    cache_file = tmp_path / "cache.json"
    # Pre-seed a cached last-check entry so we verify "上次检查" hydration
    adapter = DemoProjectionAdapter(fail_timeout_ids={"anieer_skills"})
    opened_paths: list[str] = []
    window = ProjectionDashboardWindow(
        adapter,
        cache_path=cache_file,
        demo=True,
        open_path_handler=opened_paths.append,
    )
    try:
        assert window.table.rowCount() == 4
        _wait_until(lambda: all(not window.board.is_inspecting(t.id) for t in window.board.targets))

        # Timed-out repo reports error while other repos succeed and remain operable
        skills_insp = window.board.inspection("anieer_skills")
        chatty_insp = window.board.inspection("chatty_ch_system")
        assert skills_insp is not None and skills_insp.state == "error"
        assert skills_insp.last_success_at != ""
        assert chatty_insp is not None and chatty_insp.state == "pending"

        # Opening source directory on Chatty still works even when Anieer_skills timed out
        chatty_row = window._row_for_target("chatty_ch_system")
        window.table.selectRow(chatty_row)
        window._open_selected_source()
        assert opened_paths == ["demo/packages/character-system"]

        # Clear timeout and retry only Anieer_skills
        adapter.clear_timeout("anieer_skills")
        assert window.board.refresh_target("anieer_skills") is True
        _wait_until(lambda: not window.board.is_inspecting("anieer_skills"))
        retried = window.board.inspection("anieer_skills")
        assert retried is not None and retried.state == "synced"
        assert cache_file.is_file()
    finally:
        window.close()


def test_changes_categorization_chinese_diff_and_local_preview(qt_app):
    adapter = DemoProjectionAdapter(missing_image_ids={"frame_for_ai_workspace"})
    window = ProjectionDashboardWindow(adapter, demo=True)
    try:
        _wait_until(lambda: all(not window.board.is_inspecting(t.id) for t in window.board.targets))
        chatty_row = window._row_for_target("chatty_ch_system")
        window.table.selectRow(chatty_row)

        insp = window.board.inspection("chatty_ch_system")
        assert insp is not None
        counts = insp.counts()
        assert counts == {"added": 1, "modified": 1, "deleted": 1, "unscoped_local": 1}

        # Request Chinese README diff
        received_diffs = []
        window.board.diff_ready.connect(lambda tid, path, diff: received_diffs.append((tid, path, diff)))
        window.board.request_diff("chatty_ch_system", "README.zh-CN.md")
        _wait_until(lambda: len(received_diffs) == 1)
        assert "新增快速上手说明" in received_diffs[0][2].unified_diff

        # Local preview for Frame detects missing image offline without pushing anything
        preview = adapter.build_local_preview("frame_for_ai_workspace")
        assert preview.missing_images
        assert not preview.checks_passed
        assert adapter.remote_preview_branches == {}

        dialog = LocalPreviewDialog(window._targets_by_id["frame_for_ai_workspace"], preview, "light", window)
        assert dialog.file_list.count() == len(preview.files)
        dialog.close()
    finally:
        window.close()


def test_publish_single_vs_batch_and_guardrails(qt_app):
    # 1. Single-select one of two affected targets leaves the other untouched
    adapter = DemoProjectionAdapter()
    board = ProjectionBoardModule(adapter)
    try:
        board.load_initial()
        _wait_until(lambda: all(not board.is_inspecting(t.id) for t in board.targets))

        batch_results = []
        board.publish_finished.connect(batch_results.append)
        assert board.start_publish(["chatty_ch_system"], agent="codex", record_id="TASK-DEMO-001") is True
        # Duplicate click while publishing is rejected
        assert board.start_publish(["chatty_ch_system"], agent="codex", record_id="TASK-DEMO-001") is False
        _wait_until(lambda: len(batch_results) == 1)
        assert adapter.published_targets == ["chatty_ch_system"]
        assert "ai_workbench" not in adapter.published_targets

        # 2. Batch publish with one failing target distinguishes success vs failure, and skips already-published
        adapter.fail_publish_ids.add("ai_workbench")
        assert board.start_publish(
            ["chatty_ch_system", "ai_workbench"], agent="codex", record_id="TASK-DEMO-001"
        ) is True
        _wait_until(lambda: len(batch_results) == 2)
        second = batch_results[1].results
        assert second["chatty_ch_system"].status == "skipped"
        assert second["ai_workbench"].status == "failed"

        # 3. Source mutation after inspection/preview blocks publish and asks to re-preview
        adapter.fail_publish_ids.clear()
        adapter.mutate_source("ai_workbench", "fp-workbench-mutated")
        assert board.start_publish(["ai_workbench"], agent="codex", record_id="TASK-DEMO-001") is True
        _wait_until(lambda: len(batch_results) == 3)
        assert batch_results[2].results["ai_workbench"].status == "blocked"
        assert "重查" in batch_results[2].results["ai_workbench"].blocked_step
    finally:
        board.close()


def test_publish_blocks_on_concurrent_edits_and_unauthorized_agent(qt_app):
    adapter = DemoProjectionAdapter(
        concurrent_edit_ids={"chatty_ch_system"},
        unauthorized_ids={"ai_workbench"},
    )
    board = ProjectionBoardModule(adapter)
    try:
        board.load_initial()
        _wait_until(lambda: all(not board.is_inspecting(t.id) for t in board.targets))
        results = []
        board.publish_finished.connect(results.append)
        assert board.start_publish(
            ["chatty_ch_system", "ai_workbench"], agent="codex", record_id="TASK-DEMO-002"
        ) is True
        _wait_until(lambda: len(results) == 1)
        assert results[0].results["chatty_ch_system"].status == "blocked"
        assert "并发" in results[0].results["chatty_ch_system"].blocked_step
        assert results[0].results["ai_workbench"].status == "blocked"
        assert "授权" in results[0].results["ai_workbench"].blocked_step
        assert adapter.published_targets == []
    finally:
        board.close()


def test_remote_preview_two_phase_and_muti_ai_entry(qt_app):
    adapter = DemoProjectionAdapter()
    session = adapter.start_remote_preview("chatty_ch_system", agent="codex", record_id="TASK-DEMO-003")
    assert session.branch_name in adapter.remote_preview_branches
    cleanup = adapter.cleanup_remote_preview(session)
    assert cleanup.cleaned is True
    assert session.branch_name not in adapter.remote_preview_branches

    workbench = Workbench(demo=True)
    try:
        assert workbench.projections_button.text() == "投影库"
        workbench.open_projections()
        assert workbench.projections_window is not None
        assert workbench.projections_window.demo is True
    finally:
        workbench.close()
