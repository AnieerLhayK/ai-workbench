"""ProjectionBackend Seam and deterministic DemoProjectionAdapter."""
from __future__ import annotations

from datetime import datetime, timezone
import difflib
from pathlib import Path
import tempfile
import time
from typing import Callable, Protocol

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


def _now_label() -> str:
    return datetime.now(timezone.utc).astimezone().strftime("%Y-%m-%d %H:%M:%S")


class ProjectionBackend(Protocol):
    """Deep 6-method Interface separating portable dashboard UI from host adapters."""

    def list_targets(self) -> list[ProjectionTarget]:
        """Return registered targets quickly without network IO."""
        ...

    def inspect_target(self, target_id: str, *, timeout_sec: float = 20.0) -> TargetInspection:
        """Verify remote HEAD, provenance and generated file differences for one target."""
        ...

    def diff_file(self, target_id: str, rel_path: str) -> FileDiff:
        """Return before/after text diff for a single changed file."""
        ...

    def build_local_preview(self, target_id: str) -> LocalPreview:
        """Generate an isolated local preview without contacting or pushing to any remote."""
        ...

    def start_remote_preview(
        self,
        target_id: str,
        *,
        agent: str,
        record_id: str,
        allow_dirty: bool = True,
    ) -> RemotePreviewSession:
        """Create a temporary remote preview branch without blocking stdin."""
        ...

    def cleanup_remote_preview(self, session: RemotePreviewSession) -> CleanupResult:
        """Delete only the temporary branch created by this session using ref-lease semantics."""
        ...

    def run_publish_pipeline(
        self,
        target_ids: list[str],
        *,
        agent: str,
        record_id: str,
        expected_fingerprints: dict[str, tuple[str, str]],
        on_step: Callable[[PublishStepEvent], None] | None = None,
    ) -> PublishBatchResult:
        """Run the governed single/batch publish state machine."""
        ...


class DemoProjectionAdapter:
    """In-memory deterministic Adapter for demo mode and automated Qt acceptance tests."""

    def __init__(
        self,
        *,
        fail_timeout_ids: set[str] | None = None,
        remote_drift_ids: set[str] | None = None,
        unauthorized_ids: set[str] | None = None,
        concurrent_edit_ids: set[str] | None = None,
        fail_publish_ids: set[str] | None = None,
        missing_image_ids: set[str] | None = None,
        inspect_delay_sec: float = 0.0,
    ):
        self.fail_timeout_ids = set(fail_timeout_ids or ())
        self.remote_drift_ids = set(remote_drift_ids or ())
        self.unauthorized_ids = set(unauthorized_ids or ())
        self.concurrent_edit_ids = set(concurrent_edit_ids or ())
        self.fail_publish_ids = set(fail_publish_ids or ())
        self.missing_image_ids = set(missing_image_ids or {"frame_for_ai_workspace"})
        self.inspect_delay_sec = inspect_delay_sec
        self.published_targets: list[str] = []
        self.remote_preview_branches: dict[str, RemotePreviewSession] = {}
        self.cleaned_preview_branches: list[str] = []
        self.inspect_calls: dict[str, int] = {}
        self.local_preview_calls: list[str] = []
        self._fingerprints: dict[str, str] = {
            "frame_for_ai_workspace": "fp-frame-001",
            "chatty_ch_system": "fp-chatty-001",
            "anieer_skills": "fp-skills-001",
            "ai_workbench": "fp-workbench-001",
        }
        self._remote_heads: dict[str, str] = {
            "frame_for_ai_workspace": "1111111111111111111111111111111111111111",
            "chatty_ch_system": "2222222222222222222222222222222222222222",
            "anieer_skills": "3333333333333333333333333333333333333333",
            "ai_workbench": "4444444444444444444444444444444444444444",
        }
        self._targets = [
            ProjectionTarget(
                id="frame_for_ai_workspace",
                name="Frame",
                manager_name="模拟工作区（Demo）",
                remote_url="https://example.invalid/demo/Frame-for-AI-workspace.git",
                web_url="https://example.invalid/demo/Frame-for-AI-workspace",
                source_locations=(
                    SourceLocation("工作区脚本", "demo/scripts", exists=True),
                    SourceLocation("共享治理文档", "demo/shared", exists=True),
                ),
                asset_locations=(
                    SourceLocation("Frame 首页与专属资产", "demo/readme_templates/frame", exists=True),
                ),
                description="工作区公开框架模板（模拟数据）",
            ),
            ProjectionTarget(
                id="chatty_ch_system",
                name="Chatty",
                manager_name="模拟工作区（Demo）",
                remote_url="https://example.invalid/demo/Chatty-Ch-System.git",
                web_url="https://example.invalid/demo/Chatty-Ch-System",
                source_locations=(
                    SourceLocation("角色系统源码", "demo/packages/character-system", exists=True),
                ),
                asset_locations=(
                    SourceLocation("Chatty 首页与模板", "demo/packages/character-system/templates", exists=True),
                ),
                description="角色写作工程公开投影（模拟数据）",
            ),
            ProjectionTarget(
                id="anieer_skills",
                name="Anieer_skills",
                manager_name="模拟工作区（Demo）",
                remote_url="https://example.invalid/demo/Anieer_skills.git",
                web_url="https://example.invalid/demo/Anieer_skills",
                source_locations=(
                    SourceLocation("内容类技能", "demo/skills/internal/content", exists=True),
                    SourceLocation("治理类技能", "demo/skills/internal/governance", exists=True),
                ),
                asset_locations=(
                    SourceLocation("技能集首页与契约", "demo/readme_templates/anieer-skills", exists=True),
                ),
                description="多技能聚合公开仓库（模拟数据）",
            ),
            ProjectionTarget(
                id="ai_workbench",
                name="ai-workbench",
                manager_name="模拟工作区（Demo）",
                remote_url="https://example.invalid/demo/ai-workbench.git",
                web_url="https://example.invalid/demo/ai-workbench",
                source_locations=(
                    SourceLocation("ai-workbench 包源码", "demo/packages/ai-workbench", exists=True),
                ),
                asset_locations=(
                    SourceLocation("首页、协议与 CI", "demo/packages/ai-workbench", exists=True),
                ),
                description="个人桌面工具集公开投影（模拟数据）",
            ),
        ]
        self._diff_samples: dict[tuple[str, str], tuple[str, str]] = {
            ("chatty_ch_system", "README.zh-CN.md"): (
                "# Chatty 角色工程\n\n面向角色写作的公开工具集。\n\n![架构图](docs/overview.png)\n",
                "# Chatty 角色工程\n\n面向角色写作与风格诊断的公开工具集，新增快速上手说明。\n\n![架构图](docs/overview.png)\n",
            ),
            ("chatty_ch_system", "docs/quick-start.md"): (
                "",
                "# 快速开始\n\n1. 准备脱敏语料\n2. 运行风格提取\n",
            ),
            ("ai_workbench", "README.zh-CN.md"): (
                "# ai-workbench\n\n个人桌面控制台。\n",
                "# ai-workbench\n\n个人桌面控制台，新增投影库状态看板。\n",
            ),
            ("frame_for_ai_workspace", "README.zh-CN.md"): (
                "# Frame\n\n工作区骨架模板。\n",
                "# Frame\n\n工作区骨架模板。\n\n![缺失示意](assets/missing-diagram.png)\n",
            ),
        }

    def list_targets(self) -> list[ProjectionTarget]:
        return list(self._targets)

    def mutate_source(self, target_id: str, new_fingerprint: str) -> None:
        self._fingerprints[target_id] = new_fingerprint

    def mutate_remote(self, target_id: str, new_head: str) -> None:
        self._remote_heads[target_id] = new_head

    def clear_timeout(self, target_id: str) -> None:
        self.fail_timeout_ids.discard(target_id)

    def inspect_target(self, target_id: str, *, timeout_sec: float = 20.0) -> TargetInspection:
        if self.inspect_delay_sec > 0:
            time.sleep(self.inspect_delay_sec)
        self.inspect_calls[target_id] = self.inspect_calls.get(target_id, 0) + 1
        now = _now_label()
        head = self._remote_heads.get(target_id, "0" * 40)

        if target_id in self.fail_timeout_ids:
            return TargetInspection(
                target_id=target_id,
                state="error",
                checked_at=now,
                last_success_at="2026-12-20 21:40:00",
                remote_head=head,
                remote_short_head=head[:7],
                summary_text="连接远端超时，已保留上次成功结果",
                error_message="远端核对超时（模拟网络超时）",
                recovery_hint="请检查网络或 SSH 连接后点击「重试」单独刷新此仓库。",
                source_fingerprint=self._fingerprints.get(target_id, ""),
            )

        if target_id in self.remote_drift_ids:
            return TargetInspection(
                target_id=target_id,
                state="remote_drift",
                checked_at=now,
                last_success_at=now,
                remote_head=head,
                remote_short_head=head[:7],
                provenance_revision="aaaaaaa000000000000000000000000000000000",
                local_head="bbbbbbb000000000000000000000000000000000",
                remote_extra_changes=True,
                changes=(
                    ChangeItem("README.md", "modified", "远端存在未记录在来源标记中的修改"),
                ),
                summary_text="远端存在额外修改，发布前需先核对",
                recovery_hint="请先查看远端提交差异，确认是否需要合回源码后再发布。",
                source_fingerprint=self._fingerprints.get(target_id, ""),
            )

        if target_id == "chatty_ch_system":
            if target_id in self.published_targets:
                return TargetInspection(
                    target_id=target_id,
                    state="synced",
                    checked_at=now,
                    last_success_at=now,
                    remote_head=head,
                    remote_short_head=head[:7],
                    provenance_revision=head,
                    local_head=head,
                    summary_text="本地与远端实际内容一致",
                    source_fingerprint=self._fingerprints[target_id],
                )
            return TargetInspection(
                target_id=target_id,
                state="pending",
                checked_at=now,
                last_success_at=now,
                remote_head=head,
                remote_short_head=head[:7],
                provenance_revision="9999999999999999999999999999999999999999",
                local_head="cccccccccccccccccccccccccccccccccccccccc",
                local_uncommitted=True,
                committed_pending=True,
                changes=(
                    ChangeItem("README.zh-CN.md", "modified", "中文首页有未提交修改"),
                    ChangeItem("docs/quick-start.md", "added", "新增快速开始说明"),
                    ChangeItem("docs/legacy-note.md", "deleted", "移除过期说明"),
                    ChangeItem(
                        "demo/packages/character-system/private_draft.md",
                        "unscoped_local",
                        "位于源码目录但未纳入公开契约",
                        source_path="demo/packages/character-system/private_draft.md",
                    ),
                ),
                summary_text="本地有未提交修改，且有待发布内容",
                source_fingerprint=self._fingerprints[target_id],
            )

        if target_id == "ai_workbench":
            if target_id in self.published_targets:
                return TargetInspection(
                    target_id=target_id,
                    state="synced",
                    checked_at=now,
                    last_success_at=now,
                    remote_head=head,
                    remote_short_head=head[:7],
                    provenance_revision=head,
                    local_head=head,
                    summary_text="本地与远端实际内容一致",
                    source_fingerprint=self._fingerprints[target_id],
                )
            return TargetInspection(
                target_id=target_id,
                state="pending",
                checked_at=now,
                last_success_at=now,
                remote_head=head,
                remote_short_head=head[:7],
                provenance_revision="8888888888888888888888888888888888888888",
                local_head="dddddddddddddddddddddddddddddddddddddddd",
                committed_pending=True,
                changes=(
                    ChangeItem("README.zh-CN.md", "modified", "更新桌面看板说明"),
                ),
                summary_text="已提交版本待发布到远端",
                source_fingerprint=self._fingerprints[target_id],
            )

        return TargetInspection(
            target_id=target_id,
            state="synced",
            checked_at=now,
            last_success_at=now,
            remote_head=head,
            remote_short_head=head[:7],
            provenance_revision=head,
            local_head=head,
            summary_text="本地与远端实际内容一致",
            source_fingerprint=self._fingerprints.get(target_id, ""),
        )

    def diff_file(self, target_id: str, rel_path: str) -> FileDiff:
        before, after = self._diff_samples.get(
            (target_id, rel_path),
            (f"# {rel_path}\n（远端已发布版本）\n", f"# {rel_path}\n（当前生成版本）\n"),
        )
        kind = "added" if not before and after else "deleted" if before and not after else "modified"
        if rel_path.startswith("demo/"):
            kind = "unscoped_local"
            before = ""
            after = "（此文件未纳入公开契约，不会随公开仓库发布）\n"
        unified = "".join(
            difflib.unified_diff(
                before.splitlines(keepends=True),
                after.splitlines(keepends=True),
                fromfile=f"远端/{rel_path}",
                tofile=f"当前生成/{rel_path}",
            )
        )
        return FileDiff(
            target_id=target_id,
            path=rel_path,
            kind=kind,
            before_label="远端已发布版本",
            after_label="当前隔离生成版本",
            before_text=before,
            after_text=after,
            unified_diff=unified or "（文本内容无差异）",
        )

    def build_local_preview(self, target_id: str) -> LocalPreview:
        self.local_preview_calls.append(target_id)
        temp_dir = Path(tempfile.mkdtemp(prefix=f"demo-preview-{target_id}-"))
        readme_zh = self._diff_samples.get(
            (target_id, "README.zh-CN.md"),
            ("", f"# {target_id}\n\n演示模式本地预览，不上传任何内容。\n"),
        )[1]
        readme_en = f"# {target_id}\n\nIsolated local preview (demo mode, offline).\n"
        (temp_dir / "README.zh-CN.md").write_text(readme_zh, encoding="utf-8")
        (temp_dir / "README.md").write_text(readme_en, encoding="utf-8")
        (temp_dir / "PROJECTION_SOURCE.json").write_text('{"mode": "demo"}\n', encoding="utf-8")

        image_checks: list[PreviewImageCheck] = []
        warnings: list[str] = []
        if target_id in self.missing_image_ids:
            image_checks.append(
                PreviewImageCheck(
                    source_markdown="README.zh-CN.md",
                    image_ref="assets/missing-diagram.png",
                    resolved_path=str(temp_dir / "assets/missing-diagram.png"),
                    exists=False,
                )
            )
            warnings.append("README.zh-CN.md 引用的图片缺失：assets/missing-diagram.png")
        elif target_id == "chatty_ch_system":
            docs_dir = temp_dir / "docs"
            docs_dir.mkdir(parents=True, exist_ok=True)
            img = docs_dir / "overview.png"
            # Minimal valid 1x1 PNG
            img.write_bytes(
                b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
                b"\x08\x02\x00\x00\x00\x90wS\xde\x00\x00\x00\x0cIDATx\x9cc\xf8\xcf\xc0"
                b"\x00\x00\x03\x01\x01\x00\x18\xdd\x8d\xb0\x00\x00\x00\x00IEND\xaeB`\x82"
            )
            image_checks.append(
                PreviewImageCheck(
                    source_markdown="README.zh-CN.md",
                    image_ref="docs/overview.png",
                    resolved_path=str(img),
                    exists=True,
                )
            )

        files = tuple(sorted(p.relative_to(temp_dir).as_posix() for p in temp_dir.rglob("*") if p.is_file()))
        return LocalPreview(
            target_id=target_id,
            output_dir=str(temp_dir),
            files=files,
            readme_files={"README.zh-CN.md": readme_zh, "README.md": readme_en},
            image_checks=tuple(image_checks),
            checks_passed=not warnings,
            check_summary="本地隔离预览生成完成（未联网）" if not warnings else "存在缺失图片，请先修复后再发布",
            warnings=tuple(warnings),
            source_fingerprint=self._fingerprints.get(target_id, ""),
            remote_head=self._remote_heads.get(target_id, ""),
            created_at=_now_label(),
        )

    def start_remote_preview(
        self,
        target_id: str,
        *,
        agent: str,
        record_id: str,
        allow_dirty: bool = True,
    ) -> RemotePreviewSession:
        if target_id in self.unauthorized_ids or not record_id.strip():
            raise PermissionError("缺少有效的外部写入任务记录或代理授权，已阻止创建远程临时预览分支。")
        branch = f"codex-preview/demo-{target_id}"
        session = RemotePreviewSession(
            target_id=target_id,
            branch_name=branch,
            commit_sha="eeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeee",
            remote_url=f"https://example.invalid/demo/{target_id}.git",
            preview_url=f"https://example.invalid/demo/{target_id}/tree/{branch}",
            created_at=_now_label(),
        )
        self.remote_preview_branches[branch] = session
        return session

    def cleanup_remote_preview(self, session: RemotePreviewSession) -> CleanupResult:
        self.remote_preview_branches.pop(session.branch_name, None)
        self.cleaned_preview_branches.append(session.branch_name)
        return CleanupResult(
            cleaned=True,
            branch_name=session.branch_name,
            message=f"已安全清理临时预览分支：{session.branch_name}",
            branch_url=session.preview_url,
        )

    def run_publish_pipeline(
        self,
        target_ids: list[str],
        *,
        agent: str,
        record_id: str,
        expected_fingerprints: dict[str, tuple[str, str]],
        on_step: Callable[[PublishStepEvent], None] | None = None,
    ) -> PublishBatchResult:
        results: dict[str, TargetPublishResult] = {}

        def emit(ev: PublishStepEvent, collector: list[PublishStepEvent]) -> None:
            collector.append(ev)
            if on_step is not None:
                on_step(ev)

        target_map = {t.id: t for t in self._targets}
        for tid in target_ids:
            steps: list[PublishStepEvent] = []
            target = target_map.get(tid)
            web_url = target.web_url if target else ""

            if tid in self.published_targets:
                ev = PublishStepEvent(tid, "recheck", "发布前重查", "skipped", "该仓库本次已发布成功，跳过重复推送")
                emit(ev, steps)
                results[tid] = TargetPublishResult(
                    target_id=tid,
                    status="skipped",
                    message="已发布成功，跳过重复推送",
                    published_head=self._remote_heads.get(tid, ""),
                    web_url=web_url,
                    steps=tuple(steps),
                )
                continue

            expected = expected_fingerprints.get(tid)
            current_pair = (self._fingerprints.get(tid, ""), self._remote_heads.get(tid, ""))
            if expected is not None and expected != current_pair:
                ev = PublishStepEvent(
                    tid,
                    "recheck",
                    "发布前重查",
                    "blocked",
                    "源文件或远端提交在预览后发生变化",
                    "请先重新刷新并本地预览最新结果，再重新发起发布。",
                )
                emit(ev, steps)
                results[tid] = TargetPublishResult(
                    target_id=tid,
                    status="blocked",
                    message="源文件或远端已变化，需要重新预览",
                    blocked_step="发布前重查",
                    next_action=ev.next_action,
                    web_url=web_url,
                    steps=tuple(steps),
                )
                continue
            emit(PublishStepEvent(tid, "recheck", "发布前重查", "passed", "源文件与远端基线一致"), steps)

            if tid in self.concurrent_edit_ids:
                ev = PublishStepEvent(
                    tid,
                    "workspace_clean",
                    "并发与工作树检查",
                    "blocked",
                    "检测到其他会话或无关修改，已停止发布以防夹带他人文件",
                    "请先核对无关改动或完成其他会话的提交，再重试发布。",
                )
                emit(ev, steps)
                results[tid] = TargetPublishResult(
                    target_id=tid,
                    status="blocked",
                    message=ev.detail,
                    blocked_step="并发与工作树检查",
                    next_action=ev.next_action,
                    web_url=web_url,
                    steps=tuple(steps),
                )
                continue
            emit(PublishStepEvent(tid, "workspace_clean", "并发与工作树检查", "passed", "工作树范围清晰"), steps)

            if tid in self.unauthorized_ids or not record_id.strip():
                ev = PublishStepEvent(
                    tid,
                    "authorization",
                    "代理授权与任务记录检查",
                    "blocked",
                    f"代理 {agent} 缺少有效的 external_write 任务记录或发布授权",
                    "请先启动带 external_write 权限的任务记录，或交由具备权限的已登记代理执行。",
                )
                emit(ev, steps)
                results[tid] = TargetPublishResult(
                    target_id=tid,
                    status="blocked",
                    message=ev.detail,
                    blocked_step="代理授权与任务记录检查",
                    next_action=ev.next_action,
                    web_url=web_url,
                    steps=tuple(steps),
                )
                continue
            emit(PublishStepEvent(tid, "authorization", "代理授权与任务记录检查", "passed", f"代理 {agent} 授权有效"), steps)

            if tid in self.fail_publish_ids:
                ev = PublishStepEvent(
                    tid,
                    "push",
                    "投影发布与远端推送",
                    "failed",
                    "远端推送失败（模拟网络或权限异常）",
                    "请检查网络与远端权限后，仅勾选此失败仓库重试。",
                )
                emit(ev, steps)
                results[tid] = TargetPublishResult(
                    target_id=tid,
                    status="failed",
                    message=ev.detail,
                    blocked_step="投影发布与远端推送",
                    next_action=ev.next_action,
                    web_url=web_url,
                    steps=tuple(steps),
                )
                continue

            new_head = f"f{len(self.published_targets) + 1}" + "0" * 38
            self._remote_heads[tid] = new_head
            self.published_targets.append(tid)
            emit(PublishStepEvent(tid, "push", "投影发布与远端推送", "passed", f"已推送至远端 {new_head[:7]}"), steps)
            emit(PublishStepEvent(tid, "verify_remote", "远端结果核实", "passed", f"远端 HEAD 已确认 {new_head[:7]}"), steps)
            results[tid] = TargetPublishResult(
                target_id=tid,
                status="succeeded",
                message=f"发布成功，远端版本 {new_head[:7]}",
                published_head=new_head,
                web_url=web_url,
                steps=tuple(steps),
            )

        return PublishBatchResult(results=results)
