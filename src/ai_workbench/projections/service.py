"""ProjectionBoardModule: background per-target inspection, cache, and publish coordination."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import threading
from typing import Callable

from PySide6.QtCore import QObject, Signal

from ..storage import atomic_json, read_json
from .backend import ProjectionBackend
from .models import (
    CleanupResult,
    FileDiff,
    LocalPreview,
    ProjectionTarget,
    PublishBatchResult,
    PublishStepEvent,
    RemotePreviewSession,
    TargetInspection,
)


class ProjectionBoardModule(QObject):
    """Deep coordinator Module sitting in front of the ProjectionBackend Seam."""

    targets_loaded = Signal(object)  # list[ProjectionTarget]
    inspection_started = Signal(str)  # target_id
    inspection_ready = Signal(str, object)  # target_id, TargetInspection
    diff_ready = Signal(str, str, object)  # target_id, rel_path, FileDiff
    diff_failed = Signal(str, str, str)  # target_id, rel_path, error
    local_preview_ready = Signal(str, object)  # target_id, LocalPreview
    local_preview_failed = Signal(str, str)  # target_id, error
    remote_preview_ready = Signal(str, object)  # target_id, RemotePreviewSession
    remote_preview_failed = Signal(str, str)  # target_id, error
    remote_cleanup_ready = Signal(str, object)  # target_id, CleanupResult
    publish_step = Signal(object)  # PublishStepEvent
    publish_finished = Signal(object)  # PublishBatchResult

    def __init__(
        self,
        backend: ProjectionBackend,
        cache_path: Path | None = None,
        parent: QObject | None = None,
        max_workers: int = 4,
    ):
        super().__init__(parent)
        self.backend = backend
        self.cache_path = cache_path
        self._executor = ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="projection-board")
        self._lock = threading.RLock()
        self._closed = False
        self._targets: list[ProjectionTarget] = []
        self._inspections: dict[str, TargetInspection] = {}
        self._inflight_inspect: set[str] = set()
        self._inflight_publish = False
        self._last_preview_fingerprints: dict[str, tuple[str, str]] = {}

    @property
    def targets(self) -> list[ProjectionTarget]:
        with self._lock:
            return list(self._targets)

    def inspection(self, target_id: str) -> TargetInspection | None:
        with self._lock:
            return self._inspections.get(target_id)

    def is_inspecting(self, target_id: str) -> bool:
        with self._lock:
            return target_id in self._inflight_inspect

    def is_publishing(self) -> bool:
        with self._lock:
            return self._inflight_publish

    def load_initial(self) -> list[ProjectionTarget]:
        """Synchronously load target list and cached last-check snapshots, then kick off background checks."""
        targets = self.backend.list_targets()
        cached = self._read_cache()
        with self._lock:
            self._targets = list(targets)
            for target in targets:
                if target.id in cached:
                    self._inspections[target.id] = cached[target.id]
                else:
                    self._inspections[target.id] = TargetInspection(
                        target_id=target.id,
                        state="unverified",
                        summary_text="尚未核实，正在准备后台检查…",
                    )
        self.targets_loaded.emit(list(targets))
        for target in targets:
            self.refresh_target(target.id)
        return list(targets)

    def refresh_all(self) -> None:
        for target in self.targets:
            self.refresh_target(target.id)

    def refresh_target(self, target_id: str, *, timeout_sec: float = 20.0) -> bool:
        with self._lock:
            if self._closed or target_id in self._inflight_inspect:
                return False
            self._inflight_inspect.add(target_id)
        self.inspection_started.emit(target_id)

        def work() -> None:
            try:
                result = self.backend.inspect_target(target_id, timeout_sec=timeout_sec)
            except Exception as exc:
                prev = self.inspection(target_id)
                result = TargetInspection(
                    target_id=target_id,
                    state="error",
                    last_success_at=prev.last_success_at if prev else "",
                    remote_head=prev.remote_head if prev else "",
                    remote_short_head=prev.remote_short_head if prev else "",
                    summary_text="核对过程发生异常",
                    error_message=str(exc) or "未知错误",
                    recovery_hint="请稍后点击「重试」单独刷新此仓库。",
                )
            with self._lock:
                self._inflight_inspect.discard(target_id)
                if self._closed:
                    return
                prev = self._inspections.get(target_id)
                if result.state == "error" and prev and prev.last_success_at and not result.last_success_at:
                    result = TargetInspection(
                        **{**result.__dict__, "last_success_at": prev.last_success_at}
                    )
                self._inspections[target_id] = result
                self._write_cache_locked()
            self.inspection_ready.emit(target_id, result)

        self._executor.submit(work)
        return True

    def request_diff(self, target_id: str, rel_path: str) -> None:
        if self._closed:
            return

        def work() -> None:
            try:
                diff = self.backend.diff_file(target_id, rel_path)
            except Exception as exc:
                if not self._closed:
                    self.diff_failed.emit(target_id, rel_path, str(exc) or "无法读取文件差异")
                return
            if not self._closed:
                self.diff_ready.emit(target_id, rel_path, diff)

        self._executor.submit(work)

    def request_local_preview(self, target_id: str) -> None:
        if self._closed:
            return

        def work() -> None:
            try:
                preview = self.backend.build_local_preview(target_id)
            except Exception as exc:
                if not self._closed:
                    self.local_preview_failed.emit(target_id, str(exc) or "本地预览生成失败")
                return
            with self._lock:
                if self._closed:
                    return
                self._last_preview_fingerprints[target_id] = (
                    preview.source_fingerprint,
                    preview.remote_head,
                )
            self.local_preview_ready.emit(target_id, preview)

        self._executor.submit(work)

    def request_remote_preview(
        self,
        target_id: str,
        *,
        agent: str,
        record_id: str,
        allow_dirty: bool = True,
    ) -> None:
        if self._closed:
            return

        def work() -> None:
            try:
                session = self.backend.start_remote_preview(
                    target_id,
                    agent=agent,
                    record_id=record_id,
                    allow_dirty=allow_dirty,
                )
            except Exception as exc:
                if not self._closed:
                    self.remote_preview_failed.emit(target_id, str(exc) or "远程临时预览创建失败")
                return
            if not self._closed:
                self.remote_preview_ready.emit(target_id, session)

        self._executor.submit(work)

    def request_remote_cleanup(self, session: RemotePreviewSession) -> None:
        if self._closed:
            return

        def work() -> None:
            try:
                result = self.backend.cleanup_remote_preview(session)
            except Exception as exc:
                result = CleanupResult(
                    cleaned=False,
                    branch_name=session.branch_name,
                    message=f"清理临时分支失败：{exc}",
                    branch_url=session.preview_url,
                    manual_action=f"请打开 {session.preview_url} 核对并手动删除分支 {session.branch_name}",
                )
            if not self._closed:
                self.remote_cleanup_ready.emit(session.target_id, result)

        self._executor.submit(work)

    def start_publish(
        self,
        target_ids: list[str],
        *,
        agent: str,
        record_id: str,
    ) -> bool:
        with self._lock:
            if self._closed or self._inflight_publish or not target_ids:
                return False
            self._inflight_publish = True
            expected: dict[str, tuple[str, str]] = {}
            for tid in target_ids:
                if tid in self._last_preview_fingerprints:
                    expected[tid] = self._last_preview_fingerprints[tid]
                elif tid in self._inspections:
                    insp = self._inspections[tid]
                    expected[tid] = (insp.source_fingerprint, insp.remote_head)

        def on_step(event: PublishStepEvent) -> None:
            if not self._closed:
                self.publish_step.emit(event)

        def work() -> None:
            try:
                batch = self.backend.run_publish_pipeline(
                    list(target_ids),
                    agent=agent,
                    record_id=record_id,
                    expected_fingerprints=expected,
                    on_step=on_step,
                )
            except Exception as exc:
                from .models import TargetPublishResult

                batch = PublishBatchResult(
                    results={
                        tid: TargetPublishResult(
                            target_id=tid,
                            status="failed",
                            message=str(exc) or "发布流程异常中断",
                            next_action="请检查终端日志与仓库状态后重试。",
                        )
                        for tid in target_ids
                    }
                )
            with self._lock:
                self._inflight_publish = False
            if not self._closed:
                self.publish_finished.emit(batch)
                for tid in batch.succeeded_ids:
                    self.refresh_target(tid)

        self._executor.submit(work)
        return True

    def close(self) -> None:
        with self._lock:
            self._closed = True
        self._executor.shutdown(wait=False, cancel_futures=True)

    def _read_cache(self) -> dict[str, TargetInspection]:
        if not self.cache_path:
            return {}
        payload = read_json(self.cache_path)
        items = payload.get("inspections", {}) if isinstance(payload, dict) else {}
        result: dict[str, TargetInspection] = {}
        if isinstance(items, dict):
            for key, value in items.items():
                if isinstance(value, dict):
                    result[str(key)] = TargetInspection.from_cache_dict(value)
        return result

    def _write_cache_locked(self) -> None:
        if not self.cache_path:
            return
        try:
            payload = {
                "inspections": {
                    key: item.to_cache_dict()
                    for key, item in self._inspections.items()
                    if item.state != "unverified"
                }
            }
            atomic_json(self.cache_path, payload)
        except OSError:
            pass
