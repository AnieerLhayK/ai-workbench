"""Native application shell; composition glue for the diary's deep Modules."""
from datetime import date

from PySide6.QtCore import QEvent, QSize, Qt, QTimer, QRect
from PySide6.QtWidgets import (QMainWindow, QWidget, QHBoxLayout, QVBoxLayout, QLabel,
    QPushButton, QLineEdit, QComboBox, QListWidget, QListWidgetItem, QStackedWidget,
    QSplitter, QMessageBox, QFrame, QStyledItemDelegate, QStyleOptionViewItem, QStyle)
from PySide6.QtGui import QGuiApplication, QFont, QColor, QKeySequence, QPainter, QShortcut

from .editor import Editor
from .library import DiaryError, KINDS, period_label
from .pages import Preferences, CyclePage, CycleStatus, SourcePage, ReportPage, heading, period_request
from .style import FONT_FAMILIES, stylesheet, icon, theme as make_theme
from ..ui_polish import ToastOverlay


class EntryDelegate(QStyledItemDelegate):
    def __init__(self, settings, parent):
        super().__init__(parent)
        self.settings = settings

    def sizeHint(self, option, index):
        return QSize(240, 80)

    def paint(self, painter, option, index):
        lines = index.data(Qt.DisplayRole).split("\n", 2)
        painter.save()
        painter.setClipRect(option.rect)
        tokens = make_theme(self.settings.data["theme"])
        if option.state & QStyle.State_Selected:
            painter.setRenderHint(QPainter.Antialiasing)
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(tokens.selected))
            painter.drawRoundedRect(option.rect.adjusted(0, 2, 0, -2), 8, 8)
            painter.setBrush(QColor(tokens.accent))
            painter.drawRoundedRect(QRect(option.rect.x() + 5, option.rect.y() + 16, 3, option.rect.height() - 32), 1.5, 1.5)
        elif option.state & QStyle.State_MouseOver:
            painter.setRenderHint(QPainter.Antialiasing)
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(tokens.rail))
            painter.drawRoundedRect(option.rect.adjusted(0, 2, 0, -2), 8, 8)
        # Three levels: date (12 muted), title (15 bold), excerpt (13 muted).
        sizes, tops = (12, 15, 13), (10, 28, 50)
        for row, line in enumerate(lines):
            font = QFont()
            font.setFamilies(FONT_FAMILIES)
            font.setPixelSize(sizes[row])
            font.setWeight(QFont.Bold if row == 1 else QFont.Normal)
            painter.setFont(font)
            painter.setPen(QColor(tokens.text if row == 1 else tokens.muted))
            rectangle = QRect(option.rect.x() + 18, option.rect.y() + tops[row], option.rect.width() - 30, 22)
            painter.drawText(rectangle, Qt.AlignVCenter | Qt.AlignLeft, painter.fontMetrics().elidedText(line, Qt.ElideRight, rectangle.width()))
        painter.restore()


class DiaryWindow(QMainWindow):
    def __init__(self, library, settings, sources, jobs, reports, cycles, config):
        super().__init__()
        self.library, self.settings, self.sources = library, settings, sources
        self.jobs, self.reports, self.cycles, self.config = jobs, reports, cycles, config
        self.kind, self.closing = "diary", False
        self.setWindowTitle("e-Diary" + (" · 演示" if config.get("demo") else ""))
        self.setWindowIcon(icon("diary"))
        self.resize(1536, 1024)
        self.setMinimumSize(1000, 680)
        outer = QWidget()
        self.setCentralWidget(outer)
        layout = QHBoxLayout(outer)
        layout.setSpacing(0)
        layout.setContentsMargins(0, 0, 0, 0)
        self.rail = QWidget()
        self.rail.setObjectName("rail")
        self.rail.setFixedWidth(240)
        nav = QVBoxLayout(self.rail)
        nav.setContentsMargins(16, 20, 16, 16)
        nav.setSpacing(4)
        brand_row = QHBoxLayout()
        brand_row.setSpacing(10)
        mark = QWidget()
        mark.setObjectName("brandMark")
        mark.setFixedSize(12, 12)
        brand = QLabel("e-Diary")
        brand.setObjectName("brand")
        brand_row.addWidget(mark)
        brand_row.addWidget(brand, 1)
        nav.addLayout(brand_row)
        nav.addSpacing(8)
        new = QPushButton("＋  新建日记")
        new.setObjectName("railNew")
        new.clicked.connect(self.new_entry)
        nav.addWidget(new)
        nav.addSpacing(12)
        self.navigation = {}
        for key in ("diary", "development", "work", "personal", "report"):
            if key == "personal":
                line = QFrame()
                line.setFrameShape(QFrame.HLine)
                line.setObjectName("railLine")
                nav.addWidget(line)
            button = QPushButton("  " + KINDS.get(key, "主题汇报"))
            button.setCheckable(True)
            button.setIconSize(QSize(18, 18))
            button.clicked.connect(lambda checked=False, k=key: self.navigate(k))
            nav.addWidget(button)
            self.navigation[key] = button
        nav.addStretch()
        for key, label in (("sources", "资料来源"), ("cycles", "周期设置"), ("trash", "回收站"), ("settings", "设置")):
            button = QPushButton("  " + label)
            button.setCheckable(True)
            button.setIconSize(QSize(18, 18))
            button.clicked.connect(lambda checked=False, k=key: self.navigate(k))
            nav.addWidget(button)
            self.navigation[key] = button
        layout.addWidget(self.rail)
        content = QVBoxLayout()
        content.setSpacing(0)
        self.cycle_status = CycleStatus(cycles, jobs)
        self.cycle_status.open_requested.connect(self.open_cycle_report)
        self.cycle_status.retry_requested.connect(self.retry_cycle)
        self.cycle_status.setVisible(not config.get("demo"))
        content.addWidget(self.cycle_status)
        self.pages = QStackedWidget()
        content.addWidget(self.pages, 1)
        layout.addLayout(content, 1)
        self.diary_page = QWidget()
        diary_layout = QVBoxLayout(self.diary_page)
        diary_layout.setContentsMargins(0, 0, 0, 0)
        diary_layout.setSpacing(0)
        splitter = QSplitter()
        self.list_panel = QWidget()
        self.list_panel.setMinimumWidth(260)
        list_layout = QVBoxLayout(self.list_panel)
        list_layout.setContentsMargins(20, 24, 20, 12)
        list_layout.setSpacing(12)
        self.list_heading = heading("日记")
        list_layout.addWidget(self.list_heading)
        self.search = QLineEdit()
        self.search.setPlaceholderText("搜索日记")
        self.search.textChanged.connect(self.refresh_list)
        list_layout.addWidget(self.search)
        self.month = QComboBox()
        self.month.addItem("全部时间", "")
        today = date.today()
        for i in range(24):
            total = today.year * 12 + today.month - 1 - i
            year, month = divmod(total, 12)
            key = f"{year:04d}-{month+1:02d}"
            self.month.addItem(f"{year} 年 {month+1} 月", key)
        self.month.currentIndexChanged.connect(self.refresh_list)
        list_layout.addWidget(self.month)
        self.generate = QPushButton("＋ 立即生成")
        self.generate.setObjectName("primary")
        self.generate.clicked.connect(self.manual_generate)
        list_layout.addWidget(self.generate)
        self.provider_label = QLabel()
        self.provider_label.setObjectName("muted")
        self.provider_label.setWordWrap(True)
        list_layout.addWidget(self.provider_label)
        self.list = QListWidget()
        self.list.setItemDelegate(EntryDelegate(settings, self.list))
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.list.currentItemChanged.connect(self.select_entry)
        list_layout.addWidget(self.list, 1)
        splitter.addWidget(self.list_panel)
        self.editor = Editor(library, settings)
        self.editor.saved.connect(self.entry_saved)
        self.editor.regenerate.connect(self.regenerate)
        self.editor.compare.connect(self.compare)
        splitter.addWidget(self.editor)
        splitter.setSizes([340, 956])
        splitter.setChildrenCollapsible(False)
        diary_layout.addWidget(splitter, 1)
        self.global_status = QLabel()
        self.global_status.setObjectName("muted")
        self.global_status.setWordWrap(True)
        self.global_status.setContentsMargins(20, 4, 20, 6)
        diary_layout.addWidget(self.global_status)
        self.pages.addWidget(self.diary_page)
        self.source_page = SourcePage(settings, sources)
        self.cycle_page = CyclePage(settings, cycles, jobs)
        self.cycle_page.retry_requested.connect(self.retry_cycle)
        self.cycle_page.settings_changed.connect(self.check_cycles)
        self.report_page = ReportPage(reports, settings, jobs)
        self.preferences = Preferences(settings, config, self.apply_theme)
        self.preferences.runtime_saved.connect(self.refresh_provider)
        self.preferences.runtime_saved.connect(self.report_page.refresh_provider)
        self.refresh_provider()
        self.extra_pages = {"sources": self.source_page, "cycles": self.cycle_page,
                            "report": self.report_page, "settings": self.preferences}
        for page in self.extra_pages.values(): self.pages.addWidget(page)
        self._notified_job_id = None
        self.toast = ToastOverlay(self, tokens=make_theme(settings.data["theme"]))
        self._esc_shortcut = QShortcut(QKeySequence(Qt.Key.Key_Escape), self)
        self._esc_shortcut.activated.connect(self._dismiss_overlay)
        self.pages.installEventFilter(self)
        self.apply_theme(settings.data["theme"])
        QGuiApplication.styleHints().colorSchemeChanged.connect(lambda _: self.apply_theme(settings.data["theme"]))
        self.cycle_timer = QTimer(self)
        self.cycle_timer.setInterval(15000)
        self.cycle_timer.timeout.connect(self.check_cycles)
        self.cycle_timer.start()
        jobs.observe(self.job_changed)
        self.navigate("diary")
        QTimer.singleShot(0, self.check_cycles)

    def apply_theme(self, theme):
        if self.settings.data["theme"] != theme:
            try:
                self.settings.update(theme=theme)
            except OSError as error:
                QMessageBox.warning(self, "主题保存失败", str(error))
                return
        self.setStyleSheet(stylesheet(theme))
        tokens = make_theme(theme)
        for key, button in self.navigation.items():
            button.setIcon(icon(key, tokens.icon_color))
        if hasattr(self, "cycle_page"):
            for switch, _ in self.cycle_page.controls.values():
                switch.colors = dict(off=tokens.muted, accent=tokens.accent)
                switch.update()
        if hasattr(self, "cycle_status"):
            self.cycle_status.apply_tokens(tokens)
        if hasattr(self, "toast"):
            self.toast.apply_tokens(tokens)
        self.editor.update()

    def refresh_provider(self):
        name = "演示" if self.config.get("demo") else {"codex": "Codex", "deepseek": "DeepSeek Harness", "agy": "Antigravity CLI"}.get(self.config.get("provider", "codex"), "未知服务")
        self.provider_label.setText("生成服务商：" + name)

    def navigate(self, key):
        if not self.editor.save():
            return
        if key != self.kind:
            self.editor.chart_toggle.setChecked(False)
        for kind, button in self.navigation.items(): button.setChecked(kind == key)
        if key in self.extra_pages:
            self.pages.setCurrentWidget(self.extra_pages[key])
        else:
            self.kind = key
            self.pages.setCurrentWidget(self.diary_page)
            self.list_heading.setText(KINDS.get(key, "回收站"))
            self.search.setPlaceholderText("搜索" + KINDS.get(key, "回收站"))
            self.generate.setVisible(key in ("development", "work", "personal"))
            self.editor.clear(key)
            self.refresh_list()
            if self.list.count(): self.list.setCurrentRow(0)

    def refresh_list(self, *args):
        selected_id = self.editor.record.get("id") if self.editor.record else None
        try:
            records = self.library.query(kind=None if self.kind == "trash" else self.kind,
                text=self.search.text(), month=self.month.currentData() or "", deleted=self.kind == "trash")
        except (DiaryError, OSError) as error:
            self.global_status.setText(str(error))
            return
        self.list.blockSignals(True)
        self.list.clear()
        for record in records:
            period = record.get("period")
            when = period_label(period) if period else record["date"]
            item = QListWidgetItem(when + "\n" + record["title"] + "\n" + record["body"].replace("\n", " ")[:30])
            item.setData(Qt.UserRole, record["id"])
            self.list.addItem(item)
            if record["id"] == selected_id:
                self.list.setCurrentItem(item)
        self.list.blockSignals(False)

    def select_entry(self, item, previous=None):
        if not item:
            return
        entry_id = item.data(Qt.UserRole)
        if not self.editor.save():
            return
        try:
            self.editor.load(self.library.read(entry_id))
            self.list.blockSignals(True)
            for row in range(self.list.count()):
                if self.list.item(row).data(Qt.UserRole) == entry_id:
                    self.list.setCurrentRow(row)
                    break
            self.list.blockSignals(False)
        except (DiaryError, OSError) as error:
            self.global_status.setText(str(error))

    def entry_saved(self, entry_id):
        self.refresh_list()

    def new_entry(self):
        if not self.editor.save():
            return
        self.navigate("diary")
        self.editor.load({"kind": "diary", "date": date.today().isoformat(), "title": "", "body": "", "tags": [], "format": ".md"})
        self.editor.title.setFocus()

    def manual_generate(self):
        if not self.editor.save():
            return
        request = period_request(self, self.kind)
        if request:
            self.submit(request)

    def regenerate(self, record):
        if not record:
            return
        if not self.editor.save():
            self.toast.push("无法重新生成", "请先解决当前编辑的保存冲突或错误。", level="error")
            return
        current = self.editor.record or record
        period = current.get("period")
        if not period:
            self.manual_generate()
            return
        request = {"kind": current["kind"], **period, "entry_id": current["id"]}
        if self.submit(request):
            self.toast.push("已开始重新生成", f"{KINDS.get(current['kind'], current['kind'])} · {period_label(period)}", level="info", auto_close_ms=2500)

    def compare(self, record):
        if not record:
            return
        if not self.editor.save():
            self.toast.push("无法生成对比版", "请先解决当前编辑的保存冲突或错误。", level="error")
            return
        current = self.editor.record or record
        if not current.get("period"):
            return
        request = {"kind": current["kind"], **current["period"], "comparison": True,
                   "comparison_of": current["id"]}
        if self.submit(request):
            self.toast.push("已开始生成对比版", f"{KINDS.get(current['kind'], current['kind'])} · {period_label(current['period'])}", level="info", auto_close_ms=2500)

    def submit(self, request):
        try:
            return self.jobs.submit(request)
        except (DiaryError, OSError) as error:
            self.global_status.setText(str(error))
            self.toast.push("生成任务未启动", str(error), level="error")
            return None

    def check_cycles(self):
        self.cycle_status.refresh()
        self.cycle_page.refresh()
        if self.jobs.state["pending"] or self.config.get("demo") or self.closing:
            return
        request = self.cycles.due()
        if request and self.config.get("provider") == "agy":
            self.cycles.completed(request, False)
            self.global_status.setText("Antigravity 需要逐次确认，请在周期页手动重试")
            self.cycle_status.refresh()
            self.cycle_page.refresh()
        elif request:
            self.submit(request)

    def retry_cycle(self, kind):
        if self.jobs.state["pending"] or self.closing or self.config.get("demo"):
            return
        request = self.cycles.retry(kind)
        if request:
            self.submit(request)

    def open_cycle_report(self, entry_id):
        if not self.editor.save():
            return
        try:
            record = self.library.read(entry_id)
            if record.get("deleted"):
                raise DiaryError("这份报告已移入回收站")
        except (DiaryError, OSError, KeyError) as error:
            QMessageBox.warning(self, "无法打开报告", str(error))
            return
        self.search.blockSignals(True)
        self.month.blockSignals(True)
        self.search.clear()
        self.month.setCurrentIndex(0)
        self.search.blockSignals(False)
        self.month.blockSignals(False)
        self.navigate(record["kind"])
        for row in range(self.list.count()):
            if self.list.item(row).data(Qt.UserRole) == entry_id:
                self.select_entry(self.list.item(row))
                break

    def _dismiss_overlay(self):
        if hasattr(self, "toast") and self.toast.dismiss_top():
            return
        if hasattr(self, "cycle_status") and self.cycle_status.drawer.is_open:
            self.cycle_status.set_expanded(False)

    def eventFilter(self, watched, event):
        if (watched is self.pages and event.type() == QEvent.Type.MouseButtonPress
                and hasattr(self, "cycle_status") and self.cycle_status.drawer.is_open):
            self.cycle_status.set_expanded(False)
        return super().eventFilter(watched, event)

    def job_changed(self, state):
        self.global_status.setText(state["stage"] + ("：" + state["error"] if state.get("error") else ""))
        busy = bool(state["pending"])
        self.generate.setEnabled(not busy)
        self.editor.regen.setEnabled(not busy)
        self.editor.comparison.setEnabled(not busy)
        if not busy:
            self.refresh_list()
            request = state.get("request") or {}
            job_id = state.get("id")
            entry_id = state.get("entry_id")
            if entry_id and not state.get("error"):
                viewing_same = bool(self.editor.record and self.editor.record.get("id") == entry_id)
                manual_same_kind = (not request.get("automatic") and self.kind == request.get("kind"))
                if not self.editor.dirty and (viewing_same or manual_same_kind):
                    try:
                        refreshed = self.library.read(entry_id)
                        self.editor.load(refreshed)
                        self.list.blockSignals(True)
                        for row in range(self.list.count()):
                            if self.list.item(row).data(Qt.UserRole) == entry_id:
                                self.list.setCurrentRow(row)
                                break
                        self.list.blockSignals(False)
                    except (DiaryError, OSError) as error:
                        self.global_status.setText(str(error))
                elif viewing_same and self.editor.dirty:
                    self.editor.check_external()
            if job_id and job_id != self._notified_job_id and request:
                self._notified_job_id = job_id
                kind_name = KINDS.get(request.get("kind"), "主题汇报")
                if state.get("error"):
                    title = "重新生成失败" if request.get("entry_id") else f"{kind_name}生成失败"
                    if request.get("automatic"):
                        retry_cb = lambda k=request["kind"]: self.retry_cycle(k)
                    else:
                        retry_req = {k: v for k, v in request.items() if k not in ("expected_hash", "expected_file")}
                        retry_cb = lambda r=retry_req: self.submit(r)
                    self.toast.push(title, state["error"], level="error", action_text="重试", action_callback=retry_cb)
                elif entry_id:
                    title = "重新生成已完成" if request.get("entry_id") else f"{kind_name}已生成"
                    self.toast.push(
                        title, state.get("stage", "已完成并保存"), level="ok",
                        action_text="查看报告", action_callback=lambda eid=entry_id: self.open_cycle_report(eid),
                    )
            if self.closing:
                QTimer.singleShot(0, self.close)
            elif request:
                QTimer.singleShot(0, self.check_cycles)

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == QEvent.ActivationChange and self.isActiveWindow() and hasattr(self, "editor"):
            self.editor.check_external()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "rail"):
            self.rail.setFixedWidth(184 if self.width() < 1200 else 240)
        if hasattr(self, "toast"):
            self.toast.reposition()

    def closeEvent(self, event):
        if not self.editor.save():
            event.ignore()
            return
        self.closing = True
        if self.jobs.state["pending"]:
            self.jobs.cancel()
            event.ignore()
            return
        self.cycle_timer.stop()
        self.preferences.auth_cancel.set()
        event.accept()
