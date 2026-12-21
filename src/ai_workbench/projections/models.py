"""Immutable domain models and Chinese display labels for the projection dashboard."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

InspectionState = Literal[
    "unverified",
    "checking",
    "synced",
    "pending",
    "remote_drift",
    "error",
]
ChangeKind = Literal["added", "modified", "deleted", "unscoped_local"]
StepStatus = Literal["pending", "running", "passed", "blocked", "failed", "skipped"]

STATE_LABELS: dict[str, str] = {
    "unverified": "尚未核实",
    "checking": "正在核对",
    "synced": "已同步",
    "pending": "有待发布内容",
    "remote_drift": "远端有额外修改",
    "error": "核对失败",
}

CHANGE_KIND_LABELS: dict[str, str] = {
    "added": "新增",
    "modified": "修改",
    "deleted": "删除",
    "unscoped_local": "未纳入公开范围",
}

STEP_STATUS_LABELS: dict[str, str] = {
    "pending": "等待执行",
    "running": "执行中",
    "passed": "已完成",
    "blocked": "已暂停",
    "failed": "失败",
    "skipped": "已跳过",
}


@dataclass(frozen=True)
class SourceLocation:
    """One editable directory exposed to the user (never a disposable staging checkout)."""

    label: str
    path: str
    exists: bool = True
    missing_reason: str = ""


@dataclass(frozen=True)
class ProjectionTarget:
    """Static metadata describing one managed projection repository."""

    id: str
    name: str
    manager_name: str
    remote_url: str
    web_url: str
    source_locations: tuple[SourceLocation, ...] = ()
    asset_locations: tuple[SourceLocation, ...] = ()
    description: str = ""
    available_agents: tuple[str, ...] = ("codex",)
    default_agent: str = "codex"


@dataclass(frozen=True)
class ChangeItem:
    """One categorized file difference between generated projection output and remote."""

    path: str
    kind: ChangeKind
    summary: str = ""
    source_path: str = ""


@dataclass(frozen=True)
class TargetInspection:
    """Point-in-time read-only verification result for one projection target."""

    target_id: str
    state: InspectionState
    checked_at: str = ""
    last_success_at: str = ""
    remote_head: str = ""
    remote_short_head: str = ""
    provenance_revision: str = ""
    local_head: str = ""
    local_uncommitted: bool = False
    committed_pending: bool = False
    remote_extra_changes: bool = False
    changes: tuple[ChangeItem, ...] = ()
    summary_text: str = ""
    error_message: str = ""
    recovery_hint: str = ""
    source_fingerprint: str = ""
    from_cache: bool = False

    def counts(self) -> dict[str, int]:
        result = {"added": 0, "modified": 0, "deleted": 0, "unscoped_local": 0}
        for item in self.changes:
            if item.kind in result:
                result[item.kind] += 1
        return result

    @property
    def has_publishable_changes(self) -> bool:
        return any(item.kind in ("added", "modified", "deleted") for item in self.changes)

    @property
    def is_affected(self) -> bool:
        return self.local_uncommitted or self.committed_pending or self.has_publishable_changes

    def to_cache_dict(self) -> dict:
        return {
            "target_id": self.target_id,
            "state": self.state,
            "checked_at": self.checked_at,
            "last_success_at": self.last_success_at,
            "remote_head": self.remote_head,
            "remote_short_head": self.remote_short_head,
            "provenance_revision": self.provenance_revision,
            "local_head": self.local_head,
            "local_uncommitted": self.local_uncommitted,
            "committed_pending": self.committed_pending,
            "remote_extra_changes": self.remote_extra_changes,
            "changes": [
                {
                    "path": item.path,
                    "kind": item.kind,
                    "summary": item.summary,
                    "source_path": item.source_path,
                }
                for item in self.changes
            ],
            "summary_text": self.summary_text,
            "error_message": self.error_message,
            "recovery_hint": self.recovery_hint,
            "source_fingerprint": self.source_fingerprint,
        }

    @classmethod
    def from_cache_dict(cls, payload: dict) -> TargetInspection:
        changes = tuple(
            ChangeItem(
                path=str(item.get("path", "")),
                kind=item.get("kind", "modified"),
                summary=str(item.get("summary", "")),
                source_path=str(item.get("source_path", "")),
            )
            for item in payload.get("changes", [])
            if isinstance(item, dict) and item.get("path")
        )
        return cls(
            target_id=str(payload.get("target_id", "")),
            state=payload.get("state", "unverified"),
            checked_at=str(payload.get("checked_at", "")),
            last_success_at=str(payload.get("last_success_at", "")),
            remote_head=str(payload.get("remote_head", "")),
            remote_short_head=str(payload.get("remote_short_head", "")),
            provenance_revision=str(payload.get("provenance_revision", "")),
            local_head=str(payload.get("local_head", "")),
            local_uncommitted=bool(payload.get("local_uncommitted", False)),
            committed_pending=bool(payload.get("committed_pending", False)),
            remote_extra_changes=bool(payload.get("remote_extra_changes", False)),
            changes=changes,
            summary_text=str(payload.get("summary_text", "")),
            error_message=str(payload.get("error_message", "")),
            recovery_hint=str(payload.get("recovery_hint", "")),
            source_fingerprint=str(payload.get("source_fingerprint", "")),
            from_cache=True,
        )


@dataclass(frozen=True)
class FileDiff:
    """On-demand before/after diff for one file in a projection target."""

    target_id: str
    path: str
    kind: ChangeKind
    before_label: str
    after_label: str
    before_text: str
    after_text: str
    unified_diff: str
    is_binary: bool = False
    note: str = ""


@dataclass(frozen=True)
class PreviewImageCheck:
    """Verification of one image referenced from a rendered README."""

    source_markdown: str
    image_ref: str
    resolved_path: str
    exists: bool


@dataclass(frozen=True)
class LocalPreview:
    """Isolated local generation result for inspecting README, images and file inventory."""

    target_id: str
    output_dir: str
    files: tuple[str, ...]
    readme_files: dict[str, str]
    image_checks: tuple[PreviewImageCheck, ...] = ()
    checks_passed: bool = True
    check_summary: str = ""
    warnings: tuple[str, ...] = ()
    source_fingerprint: str = ""
    remote_head: str = ""
    created_at: str = ""

    @property
    def missing_images(self) -> tuple[PreviewImageCheck, ...]:
        return tuple(item for item in self.image_checks if not item.exists)


@dataclass(frozen=True)
class RemotePreviewSession:
    """Active temporary remote preview branch waiting for user inspection and cleanup."""

    target_id: str
    branch_name: str
    commit_sha: str
    remote_url: str
    preview_url: str
    staging_path: str = ""
    created_at: str = ""


@dataclass(frozen=True)
class CleanupResult:
    """Outcome of guarded remote preview branch deletion."""

    cleaned: bool
    branch_name: str
    message: str
    branch_url: str = ""
    manual_action: str = ""


@dataclass(frozen=True)
class PublishStepEvent:
    """Progress callback payload for one step of the governed publish pipeline."""

    target_id: str
    step_id: str
    step_title: str
    status: StepStatus
    detail: str = ""
    next_action: str = ""


@dataclass(frozen=True)
class TargetPublishResult:
    """Final outcome for one repository in a single or batch publish run."""

    target_id: str
    status: Literal["succeeded", "blocked", "failed", "skipped"]
    message: str
    blocked_step: str = ""
    next_action: str = ""
    published_head: str = ""
    web_url: str = ""
    steps: tuple[PublishStepEvent, ...] = ()


@dataclass(frozen=True)
class PublishBatchResult:
    """Aggregate result of publishing one or more selected projection targets."""

    results: dict[str, TargetPublishResult] = field(default_factory=dict)

    @property
    def succeeded_ids(self) -> list[str]:
        return [key for key, item in self.results.items() if item.status == "succeeded"]

    @property
    def failed_or_blocked_ids(self) -> list[str]:
        return [key for key, item in self.results.items() if item.status in ("failed", "blocked")]
