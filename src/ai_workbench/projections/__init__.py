"""Portable projection dashboard Module: Qt-free models/Seam with lazy Qt service import."""
from .backend import DemoProjectionAdapter, ProjectionBackend
from .models import (
    ChangeItem,
    CleanupResult,
    FileDiff,
    LocalPreview,
    PreviewImageCheck,
    ProjectionTarget,
    PublishBatchResult,
    PublishStepEvent,
    RemotePreviewSession,
    SourceLocation,
    TargetInspection,
    TargetPublishResult,
)

__all__ = [
    "ChangeItem",
    "CleanupResult",
    "DemoProjectionAdapter",
    "FileDiff",
    "LocalPreview",
    "PreviewImageCheck",
    "ProjectionBackend",
    "ProjectionBoardModule",
    "ProjectionTarget",
    "PublishBatchResult",
    "PublishStepEvent",
    "RemotePreviewSession",
    "SourceLocation",
    "TargetInspection",
    "TargetPublishResult",
]


def __getattr__(name: str):
    if name == "ProjectionBoardModule":
        from .service import ProjectionBoardModule

        return ProjectionBoardModule
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
