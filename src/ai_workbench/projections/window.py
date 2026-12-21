"""Pure PySide6 projection dashboard UI reusing the shared Swiss Light / Gruvbox Dark theme."""
from __future__ import annotations

import html
import importlib.util
from pathlib import Path
from typing import Callable

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QAction, QDesktopServices
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPushButton,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QTextBrowser,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..theme import FONT_FAMILIES, theme as make_theme
from .backend import DemoProjectionAdapter, ProjectionBackend
from .models import (
    CHANGE_KIND_LABELS,
    STATE_LABELS,
    STEP_STATUS_LABELS,
    CleanupResult,
    FileDiff,
    LocalPreview,
    ProjectionTarget,
    PublishBatchResult,
    PublishStepEvent,
    RemotePreviewSession,
    SourceLocation,
    TargetInspection,
)
from .service import ProjectionBoardModule


def dashboard_stylesheet(mode: str) -> str:
    t = make_theme(mode)
    fonts = ", ".join(f"'{name}'" for name in FONT_FAMILIES)
    return f"""
    QWidget {{ background:{t.bg}; color:{t.text}; font-family:{fonts}; font-size:14px; }}
    QMainWindow, QDialog {{ background:{t.bg}; }}
    QFrame#topBar {{ background:{t.rail}; border-bottom:1px solid {t.border}; }}
    QLabel#brandTitle {{ font-size:20px; font-weight:700; background:transparent; }}
    QWidget#brandMark {{ background:{t.accent}; border-radius:2px; }}
    QLabel#sourceBadge {{ color:{t.muted}; background:{t.selected}; padding:4px 10px; border-radius:6px; font-size:12px; }}
    QLabel#sectionTitle {{ font-size:16px; font-weight:700; background:transparent; }}
    QLabel#muted {{ color:{t.muted}; background:transparent; font-size:12px; }}
    QLabel#warnBanner {{ color:{t.warn}; background:{t.rail}; border:1px solid {t.warn}; border-radius:6px; padding:8px 12px; }}
    QLabel#errorBanner {{ color:{t.accent}; background:{t.rail}; border:1px solid {t.accent}; border-radius:6px; padding:8px 12px; }}
    QPushButton {{ padding:6px 12px; border:1px solid {t.border}; border-radius:6px; background:{t.rail}; }}
    QPushButton:hover {{ background:{t.selected}; border-color:{t.muted}; }}
    QPushButton:pressed {{ background:{t.press}; }}
    QPushButton:disabled {{ color:{t.muted}; border-color:{t.border}; }}
    QPushButton#primary {{ background:{t.accent}; color:{t.on_accent}; border:0; font-weight:700; }}
    QPushButton#primary:hover {{ background:{t.accent_hover}; }}
    QPushButton#primary:pressed {{ background:{t.accent_press}; }}
    QPushButton#primary:disabled {{ background:{t.border}; color:{t.muted}; }}
    QTableWidget {{ border:1px solid {t.border}; border-radius:8px; gridline-color:{t.border}; selection-background-color:{t.selected}; selection-color:{t.text}; }}
    QHeaderView::section {{ background:{t.rail}; border:0; border-bottom:1px solid {t.border}; padding:8px 10px; text-align:left; font-weight:700; }}
    QTreeWidget, QListWidget, QTextBrowser {{ border:1px solid {t.border}; border-radius:6px; background:{t.bg}; }}
    QLineEdit, QComboBox {{ border:1px solid {t.border}; border-radius:6px; padding:6px 10px; background:{t.rail}; }}
    QSplitter::handle {{ background:{t.border}; height:2px; width:2px; }}
    QMenu {{ background:{t.rail}; border:1px solid {t.border}; border-radius:6px; padding:4px; }}
    QMenu::item {{ padding:6px 14px; border-radius:4px; }}
    QMenu::item:selected {{ background:{t.selected}; }}
    """


def _render_diff_html(diff: FileDiff, mode: str) -> str:
    t = make_theme(mode)
    add_bg = "#2d3b22" if t.dark else "#e3e8cf"
    del_bg = "#442b2a" if t.dark else "#f3dcd3"
    lines_html = []
    for raw in diff.unified_diff.splitlines():
        escaped = html.escape(raw)
        if raw.startswith("+") and not raw.startswith("+++"):
            lines_html.append(f'<div style="background:{add_bg};padding:1px 6px;">{escaped}</div>')
        elif raw.startswith("-") and not raw.startswith("---"):
            lines_html.append(f'<div style="background:{del_bg};padding:1px 6px;">{escaped}</div>')
        elif raw.startswith("@@"):
            lines_html.append(f'<div style="color:{t.accent};font-weight:700;padding:3px 6px;">{escaped}</div>')
        else:
            lines_html.append(f'<div style="padding:1px 6px;">{escaped}</div>')
    header = (
        f'<div style="color:{t.muted};font-size:12px;margin-bottom:8px;">'
        f'{html.escape(diff.before_label)} → {html.escape(diff.after_label)} · '
        f'{html.escape(CHANGE_KIND_LABELS.get(diff.kind, diff.kind))}'
        f'</div>'
    )
    note = f'<div style="color:{t.warn};margin-bottom:8px;">{html.escape(diff.note)}</div>' if diff.note else ""
    body = "".join(lines_html) or f'<div style="color:{t.muted};">（无文本差异）</div>'
    return (
        f'<div style="font-family:Consolas,monospace;font-size:13px;line-height:1.5;">'
        f'{header}{note}{body}</div>'
    )


class LocalPreviewDialog(QDialog):
    """Offline isolated preview dialog showing generated README, images and file inventory."""

    def __init__(self, target: ProjectionTarget, preview: LocalPreview, mode: str, parent=None):
        super().__init__(parent)
        self.target = target
        self.preview = preview
        self.setWindowTitle(f"本地隔离预览 · {target.name}")
        self.resize(1040, 700)
        self.setStyleSheet(dashboard_stylesheet(mode))

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(10)

        header = QHBoxLayout()
        title = QLabel(f"{target.name} · 本地隔离预览（未上传）")
        title.setObjectName("sectionTitle")
        header.addWidget(title)
        header.addStretch()
        self.open_dir_btn = QPushButton("打开预览目录")
        self.open_dir_btn.clicked.connect(
            lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(preview.output_dir))
        )
        header.addWidget(self.open_dir_btn)
        layout.addLayout(header)

        banner = QLabel(preview.check_summary or "本地隔离预览已生成（不联网推送）")
        banner.setObjectName("warnBanner" if preview.warnings else "muted")
        banner.setWordWrap(True)
        layout.addWidget(banner)

        if preview.missing_images:
            missing_lines = "\n".join(
                f"• {item.source_markdown} 引用缺失图片：{item.image_ref}"
                for item in preview.missing_images
            )
            img_warn = QLabel(f"图片检查告警（共 {len(preview.missing_images)} 处缺失）：\n{missing_lines}")
            img_warn.setObjectName("errorBanner")
            img_warn.setWordWrap(True)
            layout.addWidget(img_warn)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        left = QWidget()
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(0, 0, 0, 0)
        left_layout.addWidget(QLabel(f"生成文件清单（共 {len(preview.files)} 项）"))
        self.file_list = QListWidget()
        for rel in preview.files:
            self.file_list.addItem(rel)
        left_layout.addWidget(self.file_list, 2)

        left_layout.addWidget(QLabel(f"图片引用检查（共 {len(preview.image_checks)} 项）"))
        self.image_list = QListWidget()
        if preview.image_checks:
            for chk in preview.image_checks:
                prefix = "✓" if chk.exists else "✗ 缺失"
                self.image_list.addItem(f"[{prefix}] {chk.image_ref} ({chk.source_markdown})")
        else:
            self.image_list.addItem("未检测到本地图片引用")
        left_layout.addWidget(self.image_list, 1)

        right = QWidget()
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(0, 0, 0, 0)
        readme_bar = QHBoxLayout()
        readme_bar.addWidget(QLabel("首页文档："))
        self.readme_combo = QComboBox()
        for name in preview.readme_files:
            self.readme_combo.addItem(name, name)
        self.readme_combo.currentIndexChanged.connect(self._render_readme)
        readme_bar.addWidget(self.readme_combo)
        readme_bar.addStretch()
        right_layout.addLayout(readme_bar)

        self.readme_view = QTextBrowser()
        self.readme_view.setOpenExternalLinks(True)
        right_layout.addWidget(self.readme_view, 1)

        splitter.addWidget(left)
        splitter.addWidget(right)
        splitter.setSizes([320, 700])
        layout.addWidget(splitter, 1)

        footer = QHBoxLayout()
        footer.addWidget(QLabel(f"隔离目录：{preview.output_dir}"))
        footer.addStretch()
        close_btn = QPushButton("关闭")
        close_btn.clicked.connect(self.accept)
        footer.addWidget(close_btn)
        layout.addLayout(footer)

        self._render_readme()

    def _render_readme(self) -> None:
        name = self.readme_combo.currentData()
        if not name or name not in self.preview.readme_files:
            self.readme_view.setPlainText("该投影未生成 README 文件。")
            return
        base_dir = Path(self.preview.output_dir) / Path(name).parent
        self.readme_view.setSearchPaths([str(base_dir), str(self.preview.output_dir)])
        self.readme_view.document().setBaseUrl(QUrl.fromLocalFile(str(base_dir) + "/"))
        self.readme_view.setMarkdown(self.preview.readme_files[name])


class PublishDialog(QDialog):
    """Governed single/batch publish confirmation and live 7-step progress dialog."""

    def __init__(
        self,
        board: ProjectionBoardModule,
        targets: list[ProjectionTarget],
        inspections: dict[str, TargetInspection],
        mode: str,
        default_record_id: str = "",
        parent=None,
    ):
        super().__init__(parent)
        self.board = board
        self.targets = targets
        self.inspections = inspections
        self.mode = mode
        self.setWindowTitle("确认发布投影库")
        self.resize(760, 560)
        self.setStyleSheet(dashboard_stylesheet(mode))

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(12)

        title = QLabel(f"即将发布 {len(targets)} 个已选投影库")
        title.setObjectName("sectionTitle")
        layout.addWidget(title)

        summary_lines = []
        for target in targets:
            insp = inspections.get(target.id)
            if insp:
                c = insp.counts()
                summary_lines.append(
                    f"• {target.name}（+{c['added']} 新增 / ~{c['modified']} 修改 / -{c['deleted']} 删除）"
                )
            else:
                summary_lines.append(f"• {target.name}（尚未核实）")
        self.target_summary = QLabel("\n".join(summary_lines))
        self.target_summary.setWordWrap(True)
        layout.addWidget(self.target_summary)

        form = QFormLayout()
        self.agent_combo = QComboBox()
        agents = targets[0].available_agents if targets else ("codex",)
        for agent in agents:
            self.agent_combo.addItem(agent, agent)
        if targets and targets[0].default_agent in agents:
            self.agent_combo.setCurrentText(targets[0].default_agent)
        form.addRow("发布代理（已登记）", self.agent_combo)

        self.record_input = QLineEdit(default_record_id)
        self.record_input.setPlaceholderText("输入具备 external_write 权限的活跃 TASK ID，例如 TASK-20261221-001")
        form.addRow("任务记录 ID", self.record_input)
        layout.addLayout(form)

        self.progress_view = QTextBrowser()
        self.progress_view.setOpenExternalLinks(True)
        self.progress_view.setPlaceholderText("点击「确认并开始发布」后，将在此逐库实时显示治理检查与推送进度。")
        layout.addWidget(self.progress_view, 1)

        buttons = QHBoxLayout()
        buttons.addStretch()
        self.start_btn = QPushButton("确认并开始发布")
        self.start_btn.setObjectName("primary")
        self.start_btn.clicked.connect(self._start)
        self.close_btn = QPushButton("关闭")
        self.close_btn.clicked.connect(self.accept)
        buttons.addWidget(self.start_btn)
        buttons.addWidget(self.close_btn)
        layout.addLayout(buttons)

        self.board.publish_step.connect(self._on_step)
        self.board.publish_finished.connect(self._on_finished)

    def _start(self) -> None:
        if self.board.is_publishing():
            return
        self.start_btn.setEnabled(False)
        self.progress_view.clear()
        self.progress_view.append("正在启动受治理发布流程…")
        started = self.board.start_publish(
            [t.id for t in self.targets],
            agent=self.agent_combo.currentText(),
            record_id=self.record_input.text().strip(),
        )
        if not started:
            self.start_btn.setEnabled(True)

    def _on_step(self, event: PublishStepEvent) -> None:
        status_zh = STEP_STATUS_LABELS.get(event.status, event.status)
        line = f"[{event.target_id}] {event.step_title} — {status_zh}：{event.detail}"
        if event.next_action:
            line += f"\n    下一步：{event.next_action}"
        self.progress_view.append(line)

    def _on_finished(self, batch: PublishBatchResult) -> None:
        self.progress_view.append("\n=== 批量发布汇总 ===")
        for tid, res in batch.results.items():
            line = f"• {tid}: {res.message}"
            if res.blocked_step:
                line += f"（停在：{res.blocked_step}）"
            if res.next_action:
                line += f"\n    如何继续：{res.next_action}"
            if res.web_url and res.status == "succeeded":
                line += f"\n    GitHub：{res.web_url}"
            self.progress_view.append(line)
        self.start_btn.setEnabled(True)
        self.start_btn.setText("重试未完成项")

    def closeEvent(self, event) -> None:
        try:
            self.board.publish_step.disconnect(self._on_step)
            self.board.publish_finished.disconnect(self._on_finished)
        except RuntimeError:
            pass
        super().closeEvent(event)


class ProjectionDashboardWindow(QMainWindow):
    """Main projection management dashboard window shared by `workspace far-browse` and `muti-ai`."""

    def __init__(
        self,
        backend: ProjectionBackend,
        *,
        cache_path: Path | None = None,
        theme_mode: str = "light",
        demo: bool = False,
        default_record_id: str = "",
        open_path_handler: Callable[[str], None] | None = None,
        open_url_handler: Callable[[str], None] | None = None,
        parent=None,
    ):
        super().__init__(parent)
        self.backend = backend
        self.theme_mode = theme_mode if theme_mode in ("light", "dark") else "light"
        self.demo = demo
        self.default_record_id = default_record_id
        self.open_path_handler = open_path_handler or (
            lambda path: QDesktopServices.openUrl(QUrl.fromLocalFile(path))
        )
        self.open_url_handler = open_url_handler or (
            lambda url: QDesktopServices.openUrl(QUrl(url))
        )
        self.board = ProjectionBoardModule(backend, cache_path=cache_path, parent=self)
        self._targets_by_id: dict[str, ProjectionTarget] = {}
        self._row_checkboxes: dict[str, QCheckBox] = {}
        self._selected_target_id: str = ""
        self._active_remote_sessions: dict[str, RemotePreviewSession] = {}
        self._auto_checked_once: set[str] = set()

        self.setWindowTitle("投影库管理看板" + (" · 模拟演示" if demo else ""))
        self.resize(1220, 780)
        self.setMinimumSize(920, 600)

        root = QWidget()
        self.setCentralWidget(root)
        outer = QVBoxLayout(root)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # Top bar
        top_bar = QFrame()
        top_bar.setObjectName("topBar")
        top_layout = QHBoxLayout(top_bar)
        top_layout.setContentsMargins(18, 12, 18, 12)
        top_layout.setSpacing(12)

        mark = QWidget()
        mark.setObjectName("brandMark")
        mark.setFixedSize(10, 22)
        top_layout.addWidget(mark)

        brand = QLabel("投影库管理")
        brand.setObjectName("brandTitle")
        top_layout.addWidget(brand)

        self.source_badge = QLabel("模拟演示 · 不触碰真实仓库" if demo else "Workspace")
        self.source_badge.setObjectName("sourceBadge")
        top_layout.addWidget(self.source_badge)
        top_layout.addStretch()

        self.theme_btn = QPushButton("切换深色" if self.theme_mode == "light" else "切换浅色")
        self.theme_btn.clicked.connect(self.toggle_theme)
        top_layout.addWidget(self.theme_btn)

        self.refresh_all_btn = QPushButton("全部刷新")
        self.refresh_all_btn.clicked.connect(self.board.refresh_all)
        top_layout.addWidget(self.refresh_all_btn)

        self.publish_selected_btn = QPushButton("发布已选 (0)")
        self.publish_selected_btn.setObjectName("primary")
        self.publish_selected_btn.setEnabled(False)
        self.publish_selected_btn.clicked.connect(self.open_batch_publish)
        top_layout.addWidget(self.publish_selected_btn)
        outer.addWidget(top_bar)

        # Body splitter: top repository table, bottom detail & diff drawer
        body_container = QWidget()
        body_layout = QVBoxLayout(body_container)
        body_layout.setContentsMargins(18, 14, 18, 14)
        body_layout.setSpacing(10)

        self.status_banner = QLabel("打开与刷新只读取信息，不触发发布。后台正在逐库核对实际文件…")
        self.status_banner.setObjectName("muted")
        body_layout.addWidget(self.status_banner)

        splitter = QSplitter(Qt.Orientation.Vertical)

        # Repository table
        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(
            ["选择", "投影库", "状态与三态标记", "远端最近核实", "待发布变动 / 异常", "快捷操作"]
        )
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(46)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(5, QHeaderView.ResizeMode.ResizeToContents)
        self.table.itemSelectionChanged.connect(self._on_row_selected)
        splitter.addWidget(self.table)

        # Detail panel
        detail_widget = QWidget()
        detail_layout = QVBoxLayout(detail_widget)
        detail_layout.setContentsMargins(0, 6, 0, 0)
        detail_layout.setSpacing(8)

        detail_header = QHBoxLayout()
        self.detail_title = QLabel("请选择一个投影库查看详情")
        self.detail_title.setObjectName("sectionTitle")
        detail_header.addWidget(self.detail_title)
        detail_header.addStretch()

        self.open_github_btn = QPushButton("打开 GitHub")
        self.open_github_btn.clicked.connect(self._open_selected_github)
        self.open_source_btn = QPushButton("打开原稿目录")
        self.open_source_btn.clicked.connect(self._open_selected_source)
        self.open_asset_btn = QPushButton("打开专属资产")
        self.open_asset_btn.clicked.connect(self._open_selected_asset)
        self.local_preview_btn = QPushButton("本地预览")
        self.local_preview_btn.clicked.connect(self._trigger_local_preview)
        self.remote_preview_btn = QPushButton("GitHub 临时预览")
        self.remote_preview_btn.clicked.connect(self._trigger_remote_preview)

        for btn in (
            self.open_github_btn,
            self.open_source_btn,
            self.open_asset_btn,
            self.local_preview_btn,
            self.remote_preview_btn,
        ):
            btn.setEnabled(False)
            detail_header.addWidget(btn)
        detail_layout.addLayout(detail_header)

        self.evidence_label = QLabel("")
        self.evidence_label.setObjectName("muted")
        self.evidence_label.setWordWrap(True)
        detail_layout.addWidget(self.evidence_label)

        self.error_banner = QLabel("")
        self.error_banner.setObjectName("errorBanner")
        self.error_banner.setWordWrap(True)
        self.error_banner.hide()
        detail_layout.addWidget(self.error_banner)

        self.remote_preview_banner = QWidget()
        rp_layout = QHBoxLayout(self.remote_preview_banner)
        rp_layout.setContentsMargins(0, 0, 0, 0)
        self.remote_preview_label = QLabel("")
        self.remote_preview_label.setObjectName("warnBanner")
        self.remote_preview_label.setOpenExternalLinks(True)
        self.cleanup_remote_btn = QPushButton("结束并清理临时分支")
        self.cleanup_remote_btn.clicked.connect(self._cleanup_selected_remote_preview)
        rp_layout.addWidget(self.remote_preview_label, 1)
        rp_layout.addWidget(self.cleanup_remote_btn)
        self.remote_preview_banner.hide()
        detail_layout.addWidget(self.remote_preview_banner)

        diff_splitter = QSplitter(Qt.Orientation.Horizontal)
        self.changes_tree = QTreeWidget()
        self.changes_tree.setHeaderLabels(["分类 / 变动文件", "说明"])
        self.changes_tree.header().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.changes_tree.header().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.changes_tree.itemClicked.connect(self._on_change_clicked)
        diff_splitter.addWidget(self.changes_tree)

        self.diff_view = QTextBrowser()
        self.diff_view.setPlaceholderText("点击左侧变动文件查看发布前后差异。")
        diff_splitter.addWidget(self.diff_view)
        diff_splitter.setSizes([380, 620])
        detail_layout.addWidget(diff_splitter, 1)

        splitter.addWidget(detail_widget)
        splitter.setSizes([290, 400])
        body_layout.addWidget(splitter, 1)
        outer.addWidget(body_container, 1)

        # Wire board signals
        self.board.targets_loaded.connect(self._on_targets_loaded)
        self.board.inspection_started.connect(self._on_inspection_started)
        self.board.inspection_ready.connect(self._on_inspection_ready)
        self.board.diff_ready.connect(self._on_diff_ready)
        self.board.diff_failed.connect(self._on_diff_failed)
        self.board.local_preview_ready.connect(self._on_local_preview_ready)
        self.board.local_preview_failed.connect(self._on_local_preview_failed)
        self.board.remote_preview_ready.connect(self._on_remote_preview_ready)
        self.board.remote_preview_failed.connect(self._on_remote_preview_failed)
        self.board.remote_cleanup_ready.connect(self._on_remote_cleanup_ready)

        self.apply_theme()
        self.board.load_initial()

    def apply_theme(self) -> None:
        self.setStyleSheet(dashboard_stylesheet(self.theme_mode))
        self.theme_btn.setText("切换深色" if self.theme_mode == "light" else "切换浅色")

    def toggle_theme(self) -> None:
        self.theme_mode = "dark" if self.theme_mode == "light" else "light"
        self.apply_theme()

    def selected_publish_ids(self) -> list[str]:
        return [tid for tid, cb in self._row_checkboxes.items() if cb.isChecked()]

    def _update_publish_button(self) -> None:
        ids = self.selected_publish_ids()
        self.publish_selected_btn.setText(f"发布已选 ({len(ids)})")
        self.publish_selected_btn.setEnabled(bool(ids))

    def _on_targets_loaded(self, targets: list[ProjectionTarget]) -> None:
        self._targets_by_id = {t.id: t for t in targets}
        self._row_checkboxes.clear()
        self.table.setRowCount(len(targets))
        if targets:
            self.source_badge.setText(
                f"{targets[0].manager_name} · {'模拟演示' if self.demo else '本机接入'}"
            )
        for row, target in enumerate(targets):
            cb_container = QWidget()
            cb_layout = QHBoxLayout(cb_container)
            cb_layout.setContentsMargins(8, 0, 8, 0)
            cb_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
            cb = QCheckBox()
            cb.setAccessibleName(f"选择 {target.name}")
            cb.stateChanged.connect(lambda _state: self._update_publish_button())
            cb_layout.addWidget(cb)
            self._row_checkboxes[target.id] = cb
            self.table.setCellWidget(row, 0, cb_container)

            name_item = QTableWidgetItem(target.name)
            name_item.setData(Qt.ItemDataRole.UserRole, target.id)
            name_item.setToolTip(target.description or target.remote_url)
            self.table.setItem(row, 1, name_item)
            self.table.setItem(row, 2, QTableWidgetItem("尚未核实"))
            self.table.setItem(row, 3, QTableWidgetItem("—"))
            self.table.setItem(row, 4, QTableWidgetItem("等待核对…"))

            actions = QWidget()
            act_layout = QHBoxLayout(actions)
            act_layout.setContentsMargins(4, 2, 4, 2)
            act_layout.setSpacing(6)
            refresh_btn = QPushButton("刷新")
            refresh_btn.clicked.connect(lambda _=False, tid=target.id: self.board.refresh_target(tid))
            preview_btn = QPushButton("预览")
            preview_btn.clicked.connect(lambda _=False, tid=target.id: self.board.request_local_preview(tid))
            publish_btn = QPushButton("发布")
            publish_btn.clicked.connect(lambda _=False, tid=target.id: self.open_single_publish(tid))
            act_layout.addWidget(refresh_btn)
            act_layout.addWidget(preview_btn)
            act_layout.addWidget(publish_btn)
            self.table.setCellWidget(row, 5, actions)

            cached = self.board.inspection(target.id)
            if cached:
                self._render_row(row, target, cached, checking=False)

        if targets:
            self.table.selectRow(0)

    def _row_for_target(self, target_id: str) -> int:
        for row in range(self.table.rowCount()):
            item = self.table.item(row, 1)
            if item and item.data(Qt.ItemDataRole.UserRole) == target_id:
                return row
        return -1

    def _on_inspection_started(self, target_id: str) -> None:
        row = self._row_for_target(target_id)
        target = self._targets_by_id.get(target_id)
        if row >= 0 and target:
            insp = self.board.inspection(target_id)
            self._render_row(row, target, insp, checking=True)

    def _on_inspection_ready(self, target_id: str, inspection: TargetInspection) -> None:
        row = self._row_for_target(target_id)
        target = self._targets_by_id.get(target_id)
        if row >= 0 and target:
            self._render_row(row, target, inspection, checking=False)
            if target_id not in self._auto_checked_once and inspection.is_affected:
                self._auto_checked_once.add(target_id)
                cb = self._row_checkboxes.get(target_id)
                if cb:
                    cb.setChecked(True)
        if target_id == self._selected_target_id:
            self._render_detail(target_id)
        still_checking = any(self.board.is_inspecting(tid) for tid in self._targets_by_id)
        self.status_banner.setText(
            "后台正在逐库核对实际文件…"
            if still_checking
            else "所有投影库核对已完成。打开与刷新只读取信息，不触发发布。"
        )

    def _render_row(
        self,
        row: int,
        target: ProjectionTarget,
        insp: TargetInspection | None,
        *,
        checking: bool,
    ) -> None:
        if insp is None:
            state_text = "正在核对…" if checking else "尚未核实"
            remote_text = "—"
            summary = "等待核对"
        else:
            badges = [STATE_LABELS.get(insp.state, insp.state)]
            if checking:
                badges.append("正在核对")
            elif insp.from_cache and insp.checked_at:
                badges.append(f"上次检查 {insp.checked_at}")
            if insp.local_uncommitted:
                badges.append("本地未提交")
            if insp.committed_pending:
                badges.append("已提交待发布")
            if insp.remote_extra_changes:
                badges.append("远端额外修改")
            state_text = " · ".join(badges)

            if insp.remote_short_head and insp.last_success_at:
                remote_text = f"{insp.remote_short_head}（{insp.last_success_at}）"
            elif insp.last_success_at:
                remote_text = f"上次成功：{insp.last_success_at}"
            else:
                remote_text = "尚未成功核实"

            if insp.error_message:
                summary = f"异常：{insp.error_message}"
            else:
                c = insp.counts()
                parts = []
                if c["added"]:
                    parts.append(f"+{c['added']} 新增")
                if c["modified"]:
                    parts.append(f"~{c['modified']} 修改")
                if c["deleted"]:
                    parts.append(f"-{c['deleted']} 删除")
                if c["unscoped_local"]:
                    parts.append(f"!{c['unscoped_local']} 未纳入公开范围")
                summary = " / ".join(parts) if parts else (insp.summary_text or "与远端一致")

        self.table.setItem(row, 2, QTableWidgetItem(state_text))
        self.table.setItem(row, 3, QTableWidgetItem(remote_text))
        self.table.setItem(row, 4, QTableWidgetItem(summary))

    def _on_row_selected(self) -> None:
        rows = self.table.selectionModel().selectedRows()
        if not rows:
            return
        item = self.table.item(rows[0].row(), 1)
        if not item:
            return
        target_id = item.data(Qt.ItemDataRole.UserRole)
        self._selected_target_id = target_id
        self._render_detail(target_id)

    def _render_detail(self, target_id: str) -> None:
        target = self._targets_by_id.get(target_id)
        if not target:
            return
        insp = self.board.inspection(target_id)
        self.detail_title.setText(f"{target.name}（{target.id}）")
        for btn in (
            self.open_github_btn,
            self.open_source_btn,
            self.open_asset_btn,
            self.local_preview_btn,
            self.remote_preview_btn,
        ):
            btn.setEnabled(True)

        if insp:
            evidence_parts = [
                f"状态：{STATE_LABELS.get(insp.state, insp.state)}",
                f"远端 HEAD：{insp.remote_head or '未核实'}",
                f"来源标记：{insp.provenance_revision or '未检测到 PROJECTION_SOURCE.json'}",
                f"最后成功核实：{insp.last_success_at or '暂无'}",
            ]
            self.evidence_label.setText("  |  ".join(evidence_parts))
            if insp.error_message or insp.recovery_hint:
                msg = insp.error_message or insp.summary_text
                if insp.recovery_hint:
                    msg += f"\n建议操作：{insp.recovery_hint}"
                self.error_banner.setText(msg)
                self.error_banner.show()
            else:
                self.error_banner.hide()
        else:
            self.evidence_label.setText("尚未核实")
            self.error_banner.hide()

        session = self._active_remote_sessions.get(target_id)
        if session:
            self.remote_preview_label.setText(
                f'远程临时预览分支已创建：<a href="{html.escape(session.preview_url)}">'
                f'{html.escape(session.branch_name)}</a>（不影响默认分支）'
            )
            self.remote_preview_banner.show()
        else:
            self.remote_preview_banner.hide()

        self.changes_tree.clear()
        self.diff_view.clear()
        if not insp or not insp.changes:
            empty = QTreeWidgetItem(["当前无待发布变动文件", ""])
            self.changes_tree.addTopLevelItem(empty)
            return

        grouped: dict[str, list] = {"added": [], "modified": [], "deleted": [], "unscoped_local": []}
        for change in insp.changes:
            grouped.setdefault(change.kind, []).append(change)
        for kind in ("added", "modified", "deleted", "unscoped_local"):
            items = grouped.get(kind, [])
            if not items:
                continue
            group_item = QTreeWidgetItem([f"{CHANGE_KIND_LABELS[kind]}（{len(items)}）", ""])
            for change in items:
                child = QTreeWidgetItem([change.path, change.summary])
                child.setData(0, Qt.ItemDataRole.UserRole, change.path)
                group_item.addChild(child)
            self.changes_tree.addTopLevelItem(group_item)
            group_item.setExpanded(True)

    def _on_change_clicked(self, item: QTreeWidgetItem, _column: int) -> None:
        rel_path = item.data(0, Qt.ItemDataRole.UserRole)
        if not rel_path or not self._selected_target_id:
            return
        self.diff_view.setPlainText(f"正在加载 {rel_path} 的差异…")
        self.board.request_diff(self._selected_target_id, rel_path)

    def _on_diff_ready(self, target_id: str, _rel_path: str, diff: FileDiff) -> None:
        if target_id != self._selected_target_id:
            return
        self.diff_view.setHtml(_render_diff_html(diff, self.theme_mode))

    def _on_diff_failed(self, target_id: str, rel_path: str, error: str) -> None:
        if target_id != self._selected_target_id:
            return
        self.diff_view.setPlainText(f"加载 {rel_path} 差异失败：{error}")

    def _open_locations(self, locations: tuple[SourceLocation, ...], button: QPushButton, title: str) -> None:
        if not locations:
            QMessageBox.information(self, title, "该投影库未配置可编辑目录。")
            return
        if len(locations) == 1:
            loc = locations[0]
            if not loc.exists:
                QMessageBox.warning(self, title, f"目录不存在：{loc.path}\n{loc.missing_reason}")
                return
            self.open_path_handler(loc.path)
            return
        menu = QMenu(self)
        for loc in locations:
            label = loc.label if loc.exists else f"{loc.label}（缺失）"
            action = QAction(label, self)
            action.triggered.connect(lambda _=False, item=loc: self._open_one_location(item, title))
            menu.addAction(action)
        menu.exec(button.mapToGlobal(button.rect().bottomLeft()))

    def _open_one_location(self, loc: SourceLocation, title: str) -> None:
        if not loc.exists:
            QMessageBox.warning(self, title, f"目录不存在：{loc.path}\n{loc.missing_reason}")
            return
        self.open_path_handler(loc.path)

    def _open_selected_github(self) -> None:
        target = self._targets_by_id.get(self._selected_target_id)
        if target and target.web_url:
            self.open_url_handler(target.web_url)

    def _open_selected_source(self) -> None:
        target = self._targets_by_id.get(self._selected_target_id)
        if target:
            self._open_locations(target.source_locations, self.open_source_btn, "打开原稿目录")

    def _open_selected_asset(self) -> None:
        target = self._targets_by_id.get(self._selected_target_id)
        if target:
            self._open_locations(target.asset_locations, self.open_asset_btn, "打开专属资产")

    def _trigger_local_preview(self) -> None:
        if self._selected_target_id:
            self.status_banner.setText("正在隔离目录生成本地预览（不联网）…")
            self.board.request_local_preview(self._selected_target_id)

    def _on_local_preview_ready(self, target_id: str, preview: LocalPreview) -> None:
        self.status_banner.setText("本地隔离预览已就绪。")
        target = self._targets_by_id.get(target_id)
        if not target:
            return
        dialog = LocalPreviewDialog(target, preview, self.theme_mode, self)
        dialog.exec()

    def _on_local_preview_failed(self, target_id: str, error: str) -> None:
        self.status_banner.setText("本地预览失败。")
        QMessageBox.warning(self, "本地预览失败", f"{target_id} 本地隔离预览生成失败：\n{error}")

    def _trigger_remote_preview(self) -> None:
        target = self._targets_by_id.get(self._selected_target_id)
        if not target:
            return
        reply = QMessageBox.warning(
            self,
            "GitHub 临时预览风险提示",
            f"即将向 {target.name} 的远端仓库创建临时分支以供在线预览。\n"
            "注意：临时分支内容在公开仓库中可能对外可见；不会修改默认分支。\n\n"
            "是否确认继续？",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return
        self.status_banner.setText(f"正在为 {target.name} 创建 GitHub 临时预览分支…")
        self.board.request_remote_preview(
            target.id,
            agent=target.default_agent,
            record_id=self.default_record_id,
            allow_dirty=True,
        )

    def _on_remote_preview_ready(self, target_id: str, session: RemotePreviewSession) -> None:
        self._active_remote_sessions[target_id] = session
        self.status_banner.setText(f"临时预览分支已创建：{session.branch_name}")
        if target_id == self._selected_target_id:
            self._render_detail(target_id)

    def _on_remote_preview_failed(self, target_id: str, error: str) -> None:
        self.status_banner.setText("远程临时预览未创建。")
        QMessageBox.warning(self, "远程临时预览失败", f"{target_id} 无法创建临时预览分支：\n{error}")

    def _cleanup_selected_remote_preview(self) -> None:
        session = self._active_remote_sessions.get(self._selected_target_id)
        if not session:
            return
        self.status_banner.setText(f"正在安全清理临时分支 {session.branch_name}…")
        self.board.request_remote_cleanup(session)

    def _on_remote_cleanup_ready(self, target_id: str, result: CleanupResult) -> None:
        if result.cleaned:
            self._active_remote_sessions.pop(target_id, None)
            self.status_banner.setText(result.message)
        else:
            QMessageBox.warning(
                self,
                "临时分支未能自动清理",
                f"{result.message}\n\n分支链接：{result.branch_url}\n处理办法：{result.manual_action}",
            )
        if target_id == self._selected_target_id:
            self._render_detail(target_id)

    def open_single_publish(self, target_id: str) -> None:
        target = self._targets_by_id.get(target_id)
        if not target:
            return
        self._open_publish_dialog([target])

    def open_batch_publish(self) -> None:
        selected = [self._targets_by_id[tid] for tid in self.selected_publish_ids() if tid in self._targets_by_id]
        if not selected:
            return
        self._open_publish_dialog(selected)

    def _open_publish_dialog(self, targets: list[ProjectionTarget]) -> None:
        inspections = {
            t.id: insp
            for t in targets
            if (insp := self.board.inspection(t.id)) is not None
        }
        dialog = PublishDialog(
            self.board,
            targets,
            inspections,
            self.theme_mode,
            default_record_id=self.default_record_id,
            parent=self,
        )
        dialog.exec()

    def closeEvent(self, event) -> None:
        self.board.close()
        super().closeEvent(event)


def load_host_backend(workspace_root: Path | None) -> ProjectionBackend | None:
    """Dynamically load a host-provided WorkspaceProjectionAdapter when configured."""
    if not workspace_root:
        return None
    adapter_file = Path(workspace_root) / "scripts" / "publishing" / "projection_dashboard_adapter.py"
    if not adapter_file.is_file():
        return None
    spec = importlib.util.spec_from_file_location("host_projection_dashboard_adapter", adapter_file)
    if spec is None or spec.loader is None:
        return None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    factory = getattr(module, "create_workspace_adapter", None)
    if factory is None:
        return None
    return factory(Path(workspace_root))
