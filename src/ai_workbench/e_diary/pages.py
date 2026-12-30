"""Settings, registry and report UI families; no model work on the GUI thread."""
from copy import deepcopy
from datetime import datetime
from pathlib import Path
import threading
from uuid import uuid4

from PySide6.QtCore import QDate, Qt, QUrl, QTime, Signal
from PySide6.QtGui import QDesktopServices, QPixmap
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QFormLayout, QLabel,
    QPushButton, QComboBox, QLineEdit, QSpinBox, QCheckBox, QFileDialog, QTextEdit,
    QTextBrowser, QListWidget, QTabWidget, QDialog, QDialogButtonBox, QMessageBox,
    QTableWidget, QTableWidgetItem, QHeaderView, QDateEdit, QSplitter, QStackedWidget, QTimeEdit, QAbstractItemView, QScrollArea, QInputDialog)
from PySide6.QtPdf import QPdfDocument
from PySide6.QtPdfWidgets import QPdfView

from .library import DiaryError, KINDS
from .reports import NOTICE
from .settings import StyleResources
from .style import theme as make_theme
from ..app import Switch
from ..ui_polish import PullDownDrawer


def heading(text):
    label = QLabel(text)
    label.setObjectName("heading")
    return label


def date_input(value=None):
    widget = QDateEdit(value or QDate.currentDate())
    widget.setCalendarPopup(True)
    widget.setDisplayFormat("yyyy-MM-dd")
    return widget


def period_request(parent, kind):
    dialog = QDialog(parent)
    dialog.setWindowTitle("选择生成时期")
    layout = QFormLayout(dialog)
    end = date_input(QDate.currentDate())
    start = date_input(QDate.currentDate().addDays(-20 if kind == "personal" else -6))
    prompt = QTextEdit()
    prompt.setPlaceholderText("可补充这次总结关注的内容")
    zf = QCheckBox("启用 user-style 私有风格")
    zf.setChecked(kind == "personal")
    layout.addRow("开始日期", start)
    layout.addRow("结束日期（包含当天）", end)
    layout.addRow("补充要求", prompt)
    layout.addRow(zf)
    buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
    buttons.accepted.connect(dialog.accept)
    buttons.rejected.connect(dialog.reject)
    layout.addRow(buttons)
    if dialog.exec() != QDialog.Accepted:
        return None
    return {"kind": kind, "start": datetime.combine(start.date().toPython(), datetime.min.time()).astimezone().isoformat(),
            "end": datetime.combine(end.date().addDays(1).toPython(), datetime.min.time()).astimezone().isoformat(),
            "prompt": prompt.toPlainText(), "zf": zf.isChecked()}


class Preferences(QWidget):
    auth_finished = Signal(str)
    auth_url = Signal(str)
    runtime_saved = Signal()
    capabilities_ready = Signal(str, object)

    @staticmethod
    def tidy_form(form):
        """Labels above fields on one 640px column: scannable and resize-safe."""
        form.setRowWrapPolicy(QFormLayout.WrapAllRows)
        form.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
        form.setVerticalSpacing(8)
        form.setHorizontalSpacing(16)
        form.setContentsMargins(0, 8, 0, 8)

    def __init__(self, settings, config, on_theme):
        super().__init__()
        self.settings, self.config = settings, config
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        body = QWidget()
        scroll.setWidget(body)
        outer.addWidget(scroll)
        layout = QVBoxLayout(body)
        layout.setContentsMargins(40, 28, 40, 28)
        layout.addWidget(heading("设置"))
        category_layout = QHBoxLayout()
        category_layout.setSpacing(24)
        self.category_list = QListWidget()
        self.category_list.setFixedWidth(168)
        self.categories = QStackedWidget()
        category_layout.addWidget(self.category_list, 0, Qt.AlignTop)
        self.categories.setMaximumWidth(640)
        category_layout.addWidget(self.categories, 1)
        category_layout.addStretch(0)
        layout.addLayout(category_layout)
        forms = {}
        for name in ("Agent", "路径", "写作", "外观"):
            page = QWidget()
            page_layout = QVBoxLayout(page)
            if name == "Agent":
                section_heading = QLabel("Agent（生成助手）")
                section_heading.setObjectName("settingsHeading")
                page_layout.addWidget(section_heading)
                description = QLabel("配置生成服务商、认证方式、模型和运行环境。")
                description.setObjectName("muted")
                description.setWordWrap(True)
                page_layout.addWidget(description)
            forms[name] = QFormLayout()
            self.tidy_form(forms[name])
            page_layout.addLayout(forms[name])
            self.categories.addWidget(page)
            self.category_list.addItem(name)
        self.category_list.currentRowChanged.connect(self.categories.setCurrentIndex)
        self.category_list.setCurrentRow(0)
        form = forms["外观"]
        self.theme = QComboBox()
        for label, value in (("浅色", "light"), ("深色", "dark"), ("跟随系统", "system")):
            self.theme.addItem(label, value)
        self.theme.setCurrentIndex(self.theme.findData(settings.data["theme"]))
        self.theme.currentIndexChanged.connect(lambda: on_theme(self.theme.currentData()))
        form.addRow("外观", self.theme)
        form = forms["Agent"]
        self.provider = QComboBox()
        self.provider.addItem("Codex", "codex")
        self.provider.addItem("DeepSeek Harness", "deepseek")
        self.provider.addItem("Antigravity CLI", "agy")
        self.provider.setCurrentIndex(max(0, self.provider.findData(config.get("provider", "codex"))))
        form.addRow("生成服务商", self.provider)
        self.agent_sections = {}
        self.section_buttons = {}
        active_provider = self.provider.currentData()
        agent_layout = self.categories.widget(0).layout()
        for agent, title in (("deepseek", "DeepSeek Harness"), ("codex", "Codex"), ("agy", "Antigravity CLI")):
            button = QPushButton("▾  " + title)
            button.setObjectName("settingsSection")
            button.setCheckable(True)
            expanded = agent == active_provider
            button.setChecked(expanded)
            content = QWidget()
            content_form = QFormLayout(content)
            self.tidy_form(content_form)
            button.toggled.connect(content.setVisible)
            button.toggled.connect(lambda checked, widget=button, label=title: widget.setText(("▾  " if checked else "▸  ") + label))
            content.setVisible(expanded)
            button.setText(("▾  " if expanded else "▸  ") + title)
            agent_layout.addWidget(button)
            agent_layout.addWidget(content)
            self.agent_sections[agent] = content_form
            self.section_buttons[agent] = button
        form = self.agent_sections["deepseek"]
        self.auth = QComboBox()
        self.auth.addItem("官方账号", "account")
        self.auth.addItem("API Key", "api_key")
        self.auth.setCurrentIndex(max(0, self.auth.findData(config.get("deepseek_auth", "account"))))
        self.auth.currentIndexChanged.connect(self.auth_mode_changed)
        form.addRow("认证方式", self.auth)
        self.auth_status = QLabel("状态未知，请刷新状态")
        self.auth_status.setWordWrap(True)
        form.addRow("连接状态", self.auth_status)
        self.auth_cancel = threading.Event()
        self.auth_busy = False
        self.login_button = QPushButton("登录 DeepSeek 账号")
        self.login_button.setMaximumWidth(210)
        self.login_button.clicked.connect(self.auth_action)
        form.addRow("账号", self.login_button)
        self.key_button = QPushButton("设置 API Key")
        self.key_button.setMaximumWidth(210)
        self.key_button.clicked.connect(self.key_action)
        form.addRow("密钥", self.key_button)
        self.cancel_login_button = self.login_button
        self.verify_button = QPushButton("验证连接（可能产生少量费用）")
        self.verify_button.setMaximumWidth(260)
        self.verify_button.clicked.connect(self.verify_connection)
        self.verify_button.setEnabled(not config.get("demo"))
        form.addRow("验证", self.verify_button)
        form.setRowVisible(self.key_button, self.auth.currentData() == "api_key")
        form.setRowVisible(self.login_button, self.auth.currentData() == "account")
        self.model_choices, self.effort_choices, self.capabilities = {}, {}, {}
        self.refresh_buttons = {}
        self.refreshing_agents = set()
        self.loaded_agents = set()
        self.effort_initialized = set()
        self.refresh_epoch = {"codex": 0, "deepseek": 0, "agy": 0}
        self.agy_status = QLabel("状态未知，请刷新状态")
        self.agy_status.setWordWrap(True)
        self.agent_sections["agy"].addRow("连接状态", self.agy_status)
        for agent in ("deepseek", "codex", "agy"):
            target = self.agent_sections[agent]
            model, effort = QComboBox(), QComboBox()
            existing = config.get("model" if agent == "codex" else "deepseek_model" if agent == "deepseek" else "agy_model")
            model.addItem(f"尚未确认：{existing}" if existing else "尚未读取可用模型", existing or None)
            model.setEnabled(False)
            effort.addItem("服务默认", None)
            effort.setEnabled(False)
            self.model_choices[agent], self.effort_choices[agent] = model, effort
            model.currentIndexChanged.connect(lambda _index, name=agent: self.update_efforts(name))
            target.addRow("模型", model)
            target.addRow("推理强度", effort)
            refresh = QPushButton("刷新可用模型与状态")
            refresh.setMaximumWidth(210)
            refresh.clicked.connect(lambda _checked=False, name=agent: self.refresh_capabilities(name))
            refresh.setEnabled(not config.get("demo"))
            self.refresh_buttons[agent] = refresh
            target.addRow("服务能力", refresh)
        self.provider.currentIndexChanged.connect(self.on_provider_changed)
        self.capabilities_ready.connect(self.set_capabilities)
        self.fields = {}
        for key, label in (("codex_cli", "Codex CLI"), ("prose_path", "prose.md（留空使用内置规范）"), ("zf_root", "user-style 同步源目录"),
                           ("personal_archive_root", "个人档案目录（可选）"),
                           ("staging_root", "临时任务目录"), ("model", "Codex 模型（留空沿用默认）"),
                           ("deepseek_cli", "Harness 路径"), ("deepseek_model", "DeepSeek 模型（留空使用默认）"),
                           ("agy_cli", "Antigravity CLI 路径（可选）")):
            if key in ("model", "deepseek_model"):
                continue
            field = QLineEdit(str(config.get(key, "")))
            if key == "prose_path":
                field.setPlaceholderText("内置 prose.md；可填写自定义文件的绝对路径")
            if key == "agy_cli":
                field.setPlaceholderText("留空自动查找 PATH 中的 agy")
            self.fields[key] = field
            target = self.agent_sections["codex"] if key == "codex_cli" else self.agent_sections["deepseek"] if key == "deepseek_cli" else self.agent_sections["agy"] if key == "agy_cli" else forms["写作"] if key in ("prose_path", "zf_root") else forms["路径"]
            target.addRow(label, field)
        agy_note = QLabel("Antigravity CLI 无法预先核验工具隔离，会话可能留存。每次发送都需确认，周期任务需手动重试。")
        agy_note.setWordWrap(True)
        self.agent_sections["agy"].addRow(agy_note)
        self.read_sessions = QCheckBox("读取本机 Codex 历史（只读，不恢复原会话）")
        self.read_sessions.setChecked(config.get("read_codex", True))
        self.agent_sections["codex"].addRow(self.read_sessions)
        self.read_agy = QCheckBox("读取本机 Antigravity 会话（只读 transcript.jsonl，不读取私有数据库）")
        self.read_agy.setChecked(config.get("read_agy", False))
        self.agent_sections["agy"].addRow(self.read_agy)
        self.agy_data_roots = QTextEdit()
        self.agy_data_roots.setObjectName("settingsInput")
        self.agy_data_roots.setPlaceholderText("每行一个非链接绝对目录，例如 App 真实数据目录或 CLI 数据目录")
        self.agy_data_roots.setFixedHeight(84)
        raw_agy_roots = config.get("agy_data_roots") or []
        if isinstance(raw_agy_roots, str):
            raw_agy_roots = [raw_agy_roots]
        self.agy_data_roots.setPlainText("\n".join(str(item) for item in raw_agy_roots if str(item).strip()))
        self.agent_sections["agy"].addRow("AGY 数据目录（可选）", self.agy_data_roots)
        save = QPushButton("保存运行设置")
        self.save_button = save
        save.setObjectName("primary")
        save.setMaximumWidth(210)
        save.clicked.connect(self.save)
        layout.addWidget(save, 0, Qt.AlignRight)
        self.auth_finished.connect(self.finish_auth)
        self.auth_url.connect(self.open_auth_url)
        if config.get("demo"):
            self.login_button.setEnabled(False)
            self.key_button.setEnabled(False)
        self.style = StyleResources(config)
        self.style_status = QLabel()
        self.style_status.setWordWrap(True)
        forms["写作"].addRow(self.style_status)
        self.sync_style_button = QPushButton("同步 user-style")
        self.sync_style_button.setEnabled(not config.get("demo"))
        self.sync_style_button.clicked.connect(self.sync_style)
        forms["写作"].addRow(self.sync_style_button)
        self.refresh_style()
        writing_note = QLabel("默认使用内置 prose 规范；user-style 使用私人镜像，仅点击同步时更新。先保存源目录再同步。")
        writing_note.setWordWrap(True)
        forms["写作"].addRow(writing_note)
        self.message = QLabel("")
        self.message.setObjectName("message")
        self.message.setWordWrap(True)
        layout.addWidget(self.message)
        layout.addStretch()
        self._initial_refresh = False

    def showEvent(self, event):
        super().showEvent(event)
        if not self._initial_refresh and not self.config.get("demo"):
            self._initial_refresh = True
            self.refresh_capabilities("deepseek")
            self.refresh_capabilities("codex")
            self.refresh_capabilities("agy")

    def auth_mode_changed(self):
        if hasattr(self, "auth_status"):
            self.capabilities.pop("deepseek", None)
            self.loaded_agents.discard("deepseek")
            self.effort_initialized.discard("deepseek")
            self.refresh_epoch["deepseek"] += 1
            self.auth_status.setText("认证方式已更改，请保存后刷新状态。")
            self.agent_sections["deepseek"].setRowVisible(self.login_button, self.auth.currentData() == "account")
            self.agent_sections["deepseek"].setRowVisible(self.key_button, self.auth.currentData() == "api_key")

    def key_action(self):
        if self.auth.currentData() == "api_key" and self.capabilities.get("deepseek", {}).get("connected"):
            self.start_auth("clear_key")
        else:
            self.save_key()

    def save_key(self):
        value, ok = QInputDialog.getText(self, "DeepSeek API Key", "输入 API Key：", QLineEdit.EchoMode.Password)
        if ok and value.strip():
            self.start_auth("save_key", key=value.strip())

    def on_provider_changed(self):
        selected = self.provider.currentData()
        for agent, button in self.section_buttons.items():
            button.setChecked(agent == selected)
        if not self.config.get("demo") and selected in self.refresh_epoch:
            has_models = bool(self.capabilities.get(selected, {}).get("models"))
            if not has_models and selected not in self.refreshing_agents:
                self.refresh_capabilities(selected)

    def refresh_capabilities(self, agent):
        if self.config.get("demo") or (agent == "deepseek" and self.auth_busy):
            return
        self.refresh_epoch[agent] += 1
        epoch = self.refresh_epoch[agent]
        self.refreshing_agents.add(agent)
        button = self.refresh_buttons.get(agent)
        if button is not None:
            button.setEnabled(False)
            button.setText("正在刷新…")
        if agent == "deepseek":
            self.auth_status.setText("正在检查连接与可用模型…")
        elif agent == "agy":
            self.agy_status.setText("正在检查连接与可用模型…")
        config = dict(self.config)
        def work():
            try:
                from .providers import capabilities
                value = capabilities(config, agent)
                value["_epoch"] = epoch
                try:
                    self.capabilities_ready.emit(agent, value)
                except RuntimeError:
                    pass
            except Exception:
                try:
                    self.capabilities_ready.emit(agent, {"_epoch": epoch, "error": "无法读取状态或模型，请检查服务和配置。"})
                except RuntimeError:
                    pass
        threading.Thread(target=work, daemon=True).start()

    def set_capabilities(self, agent, value):
        if value.get("_epoch", self.refresh_epoch[agent]) != self.refresh_epoch[agent]:
            return
        self.refreshing_agents.discard(agent)
        button = self.refresh_buttons.get(agent)
        if button is not None:
            button.setEnabled(not self.config.get("demo"))
            button.setText("刷新可用模型与状态")
        if agent == "deepseek" and self.auth_busy:
            return
        if agent == "deepseek" and value.get("_auth", self.auth.currentData()) != self.auth.currentData():
            return
        if value.get("error"):
            if agent == "deepseek":
                self.auth_status.setText("状态未知：" + value["error"])
            elif agent == "agy":
                self.agy_status.setText("状态未知：" + value["error"])
            self.capabilities.pop(agent, None)
            self.model_choices[agent].setEnabled(False)
            self.effort_choices[agent].setEnabled(False)
            self.message.setText(value["error"])
            return
        model = self.model_choices[agent]
        key = "model" if agent == "codex" else "deepseek_model" if agent == "deepseek" else "agy_model"
        selected = model.currentData() if agent in self.loaded_agents else self.config.get(key) or None
        self.capabilities[agent] = value
        self.loaded_agents.add(agent)
        model.blockSignals(True)
        model.clear()
        model.addItem("服务默认", None)
        for item in value.get("models", []):
            model.addItem(item.get("name", item["id"]), item["id"])
        index = model.findData(selected)
        if index < 0:
            label = f"不可用：{selected}（请重新选择）" if value.get("models") else f"尚未确认：{selected}"
            model.addItem(label, selected)
            index = model.count() - 1
        model.setCurrentIndex(index)
        model.setEnabled(bool(value.get("models")))
        model.blockSignals(False)
        self.update_efforts(agent)
        if not value.get("models"):
            self.effort_choices[agent].setEnabled(False)
        if agent == "deepseek":
            connected = bool(value.get("connected"))
            self.auth_status.setText("凭据已保存，尚未验证有效性" if connected else "未登录或未设置凭据")
            self.login_button.setText("退出登录" if connected and self.auth.currentData() == "account" else "登录 DeepSeek 账号")
            self.key_button.setText("清除 API Key" if connected and self.auth.currentData() == "api_key" else "设置 API Key")
        elif agent == "agy":
            self.agy_status.setText(value.get("label") or ("已连接" if value.get("connected") else "未连接"))

    def update_efforts(self, agent):
        model = self.model_choices[agent].currentData()
        items = self.capabilities.get(agent, {}).get("models", [])
        chosen = next((item for item in items if item["id"] == model), None)
        if chosen is None and model is None:
            chosen = next((item for item in items if item.get("default")), items[0] if items else None)
        choices = (chosen or {}).get("efforts", [])
        effort = self.effort_choices[agent]
        effort_key = "codex_effort" if agent == "codex" else "deepseek_effort" if agent == "deepseek" else "agy_effort"
        old = effort.currentData() if agent in self.effort_initialized else self.config.get(effort_key)
        effort.blockSignals(True)
        effort.clear()
        effort.addItem("服务默认" if choices else "该模型不支持选择推理强度", None)
        for item in choices:
            effort.addItem(item.get("name", item["id"]), item["id"])
        index = effort.findData(old)
        if old and index < 0:
            effort.addItem(f"不可用：{old}（请重新选择）", old)
            index = effort.count() - 1
        effort.setCurrentIndex(max(0, index))
        effort.setEnabled(bool(choices) or bool(old))
        effort.blockSignals(False)
        if items:
            self.effort_initialized.add(agent)

    def auth_action(self):
        if self.auth_busy:
            self.auth_cancel.set()
        elif self.capabilities.get("deepseek", {}).get("connected"):
            self.start_auth("logout")
        else:
            self.start_auth("login")

    def verify_connection(self):
        if self.config.get("demo") or self.auth_busy:
            return
        if QMessageBox.question(self, "验证连接", "验证会发送一条简短模型请求，可能产生少量费用。继续吗？") != QMessageBox.Yes:
            return
        self.start_auth("verify")

    def start_auth(self, action, **values):
        if self.config.get("demo") or self.auth_busy:
            return
        expected = "account" if action in ("login", "logout") else "api_key" if action in ("save_key", "clear_key") else self.auth.currentData()
        if self.config.get("deepseek_auth", "account") != expected:
            self.message.setText("请先选择并保存对应的 DeepSeek 认证方式。")
            return
        from .providers import DeepSeekAdapter
        self.auth_busy = True
        self.refresh_epoch["deepseek"] += 1
        self.auth_cancel.clear()
        self.auth.setEnabled(False)
        self.save_button.setEnabled(False)
        self.verify_button.setEnabled(False)
        self.login_button.setEnabled(action == "login")
        self.login_button.setText("取消登录" if action == "login" else "处理中…")
        self.key_button.setEnabled(False)
        self.auth_status.setText("正在登录…" if action == "login" else "正在处理…")
        adapter = DeepSeekAdapter(dict(self.config))
        def work():
            try:
                if action == "verify":
                    adapter.verify(self.auth_cancel)
                    message = "验证成功：服务已接受请求。"
                else:
                    adapter.authenticate(action, notify=self.auth_url.emit, cancelled=self.auth_cancel, **values)
                    message = "凭据已保存，尚未验证有效性。" if action in ("login", "save_key") else "凭据已移除。"
            except Exception as error:
                message = "操作失败：" + (str(error) if isinstance(error, DiaryError) else "请检查配置并重试。")
            try:
                self.auth_finished.emit(message)
            except RuntimeError:
                pass  # The window can close while the provider is stopping.
        threading.Thread(target=work, daemon=True).start()

    def finish_auth(self, message):
        self.refresh_epoch["deepseek"] += 1
        self.auth_busy = False
        self.auth.setEnabled(True)
        self.save_button.setEnabled(True)
        self.verify_button.setEnabled(not self.config.get("demo"))
        self.login_button.setEnabled(not self.config.get("demo"))
        self.key_button.setEnabled(not self.config.get("demo"))
        self.login_button.setText("退出登录" if self.capabilities.get("deepseek", {}).get("connected") else "登录 DeepSeek 账号")
        self.auth_status.setText(message)
        self.message.setText(message)
        if not message.startswith(("验证成功", "操作失败")):
            self.refresh_capabilities("deepseek")

    def open_auth_url(self, value):
        url = QUrl(value)
        host = url.host().lower()
        if url.scheme() == "https" and (host == "deepseek.com" or host.endswith(".deepseek.com")):
            QDesktopServices.openUrl(url)
        else:
            self.auth_cancel.set()
            self.message.setText("DeepSeek 返回了不受支持的登录地址。")

    def refresh_style(self):
        status = self.style.status()
        self.style_status.setText(status["message"] + ("\n上次同步：" + status["synced_at"] if status.get("available") else ""))

    def sync_style(self):
        try:
            if self.fields["zf_root"].text().strip() != self.config.get("zf_root", ""):
                raise DiaryError("请先保存 user-style 同步源目录")
            self.style.sync()
            self.message.setText("user-style 已同步；下次生成使用此快照。")
        except (OSError, ValueError) as error:
            self.message.setText("同步失败，原镜像保留：" + str(error))
        self.refresh_style()

    def save(self):
        if self.auth_busy:
            self.message.setText("认证进行中，请等待完成或取消后再保存。")
            return
        runtime = {k: w.text().strip() for k, w in self.fields.items()}
        for agent, model_key, effort_key in (("codex", "model", "codex_effort"), ("deepseek", "deepseek_model", "deepseek_effort"), ("agy", "agy_model", "agy_effort")):
            if agent in self.capabilities:
                value = self.model_choices[agent].currentData()
                items = self.capabilities[agent].get("models", [])
                if not items:
                    runtime[model_key] = self.config.get(model_key, "")
                    runtime[effort_key] = self.config.get(effort_key, "")
                    continue
                if value and not any(item["id"] == value for item in items):
                    if agent != self.provider.currentData():
                        runtime[model_key] = self.config.get(model_key, "")
                        runtime[effort_key] = self.config.get(effort_key, "")
                        continue
                    self.message.setText("已选模型不可用，请重新选择。")
                    return
                chosen = next((item for item in items if item["id"] == value), None)
                if chosen is None and not value:
                    chosen = next((item for item in items if item.get("default")), items[0] if items else None)
                effort = self.effort_choices[agent].currentData()
                if effort and effort not in [item["id"] for item in (chosen or {}).get("efforts", [])]:
                    if agent != self.provider.currentData():
                        runtime[model_key] = self.config.get(model_key, "")
                        runtime[effort_key] = self.config.get(effort_key, "")
                        continue
                    self.message.setText("已选推理强度不可用，请重新选择。")
                    return
                runtime[model_key] = value or ""
                runtime[effort_key] = self.effort_choices[agent].currentData() or ""
            else:
                runtime[model_key] = (self.model_choices[agent].currentData() or "") if agent in self.loaded_agents else self.config.get(model_key, "")
                runtime[effort_key] = (self.effort_choices[agent].currentData() or "") if agent in self.loaded_agents else self.config.get(effort_key, "")
        runtime["read_codex"] = self.read_sessions.isChecked()
        runtime["read_agy"] = self.read_agy.isChecked()
        agy_roots = [line.strip() for line in self.agy_data_roots.toPlainText().splitlines() if line.strip()]
        if any(not Path(item).is_absolute() for item in agy_roots):
            self.message.setText("Antigravity 数据目录必须为绝对路径（每行一个）")
            return
        runtime["agy_data_roots"] = agy_roots
        runtime["provider"] = self.provider.currentData()
        runtime["deepseek_auth"] = self.auth.currentData()
        if runtime["deepseek_cli"] and not Path(runtime["deepseek_cli"]).is_absolute():
            self.message.setText("DeepSeek Harness 路径必须为绝对路径，或留空使用默认路径")
            return
        if runtime["agy_cli"] and not Path(runtime["agy_cli"]).is_absolute():
            self.message.setText("Antigravity CLI 路径必须为绝对路径，或留空使用默认路径")
            return
        if runtime["personal_archive_root"] and not Path(runtime["personal_archive_root"]).is_absolute():
            self.message.setText("个人档案目录必须为绝对路径；留空停用")
            return
        if runtime["prose_path"] and not Path(runtime["prose_path"]).is_absolute():
            self.message.setText("自定义 prose_path 必须为绝对路径；留空使用内置规范")
            return
        for key in ("codex_cli", "zf_root", "staging_root"):
            if key == "zf_root" and not runtime[key]:
                continue
            if not runtime[key] or not Path(runtime[key]).is_absolute():
                self.message.setText(f"{'user-style 同步源目录' if key == 'zf_root' else key} 必须为绝对路径")
                return
        try:
            previous = dict(self.config)
            self.settings.update(runtime=runtime)
            self.config.update(runtime)
            self.message.setText("运行设置已保存，下次任务使用最新配置。")
            self.runtime_saved.emit()
            if (previous.get("deepseek_cli") or "") != (runtime.get("deepseek_cli") or "") or (previous.get("deepseek_auth") or "account") != (runtime.get("deepseek_auth") or "account"):
                self.refresh_capabilities("deepseek")
            if (previous.get("codex_cli") or "") != (runtime.get("codex_cli") or ""):
                self.refresh_capabilities("codex")
            if (previous.get("agy_cli") or "") != (runtime.get("agy_cli") or ""):
                self.refresh_capabilities("agy")
            elif runtime["provider"] in self.refresh_epoch and not self.capabilities.get(runtime["provider"], {}).get("models") and runtime["provider"] not in self.refreshing_agents:
                self.refresh_capabilities(runtime["provider"])
        except OSError as error:
            self.message.setText(str(error))


def cycle_range(request):
    return " — ".join(datetime.fromisoformat(request[key]).strftime("%m-%d %H:%M") for key in ("start", "end"))


class CycleStatus(QWidget):
    """Swiss x Apple status capsule + interruptible pull-down drawer for cycle & manual jobs."""
    open_requested = Signal(str)
    retry_requested = Signal(str)

    def __init__(self, cycles, jobs):
        super().__init__()
        self.cycles, self.jobs = cycles, jobs
        self.results, self.rows = {}, {}
        self.tokens = make_theme("light")
        self._manual_state = None
        self.setObjectName("cycleStatus")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 8, 20, 8)
        layout.setSpacing(6)

        bar = QHBoxLayout()
        bar.setContentsMargins(0, 0, 0, 0)
        bar.setSpacing(10)

        self.capsule = QPushButton()
        self.capsule.setObjectName("statusCapsule")
        self.capsule.setCheckable(True)
        self.capsule.setAccessibleName("报告生成状态抽屉")
        self.capsule.toggled.connect(self.set_expanded)
        bar.addWidget(self.capsule, 0, Qt.AlignLeft)

        self.summary_chips = QLabel()
        self.summary_chips.setObjectName("muted")
        self.summary_chips.setTextFormat(Qt.PlainText)
        bar.addWidget(self.summary_chips, 1)

        self.cancel_button = QPushButton("取消任务")
        self.cancel_button.setObjectName("cycleQuickAction")
        self.cancel_button.clicked.connect(jobs.cancel)
        self.cancel_button.hide()
        bar.addWidget(self.cancel_button)
        layout.addLayout(bar)

        self.drawer_card = QWidget()
        self.drawer_card.setObjectName("cycleDrawerCard")
        card_layout = QVBoxLayout(self.drawer_card)
        card_layout.setContentsMargins(10, 8, 10, 8)
        card_layout.setSpacing(4)

        self.manual_row = QWidget()
        self.manual_row.setObjectName("cycleRow")
        manual_line = QHBoxLayout(self.manual_row)
        manual_line.setContentsMargins(10, 6, 10, 6)
        manual_line.setSpacing(10)
        self.manual_badge = QLabel("手动")
        self.manual_badge.setObjectName("cycleBadge")
        self.manual_label = QLabel()
        self.manual_label.setTextFormat(Qt.PlainText)
        self.manual_label.setWordWrap(True)
        manual_line.addWidget(self.manual_badge)
        manual_line.addWidget(self.manual_label, 1)
        self.manual_row.hide()
        card_layout.addWidget(self.manual_row)

        for row in cycles.overview():
            kind = row["kind"]
            row_widget = QWidget()
            row_widget.setObjectName("cycleRow")
            line = QHBoxLayout(row_widget)
            line.setContentsMargins(10, 6, 10, 6)
            line.setSpacing(10)
            badge = QLabel()
            badge.setObjectName("cycleBadge")
            label = QLabel()
            label.setTextFormat(Qt.PlainText)
            label.setWordWrap(True)
            label.setMinimumWidth(0)
            open_button, retry = QPushButton("查看报告"), QPushButton("重试")
            open_button.clicked.connect(lambda checked=False, k=kind: self.open_requested.emit(self.results[k]["entry_id"]))
            retry.clicked.connect(lambda checked=False, k=kind: self.retry_requested.emit(k))
            line.addWidget(badge)
            line.addWidget(label, 1)
            line.addWidget(open_button)
            line.addWidget(retry)
            card_layout.addWidget(row_widget)
            self.rows[kind] = {"container": row_widget, "badge": badge, "label": label, "open": open_button, "retry": retry}

        self.drawer = PullDownDrawer(self.drawer_card, self)
        layout.addWidget(self.drawer)
        jobs.observe(self.update_task)

    def apply_tokens(self, tokens):
        self.tokens = tokens
        self.refresh()

    def set_expanded(self, expanded):
        self.capsule.blockSignals(True)
        self.capsule.setChecked(bool(expanded))
        self.capsule.blockSignals(False)
        self.drawer.set_open(bool(expanded))
        self._update_capsule_text()

    def toggle_drawer(self):
        self.set_expanded(not self.drawer.is_open)

    def _style_badge(self, badge, text, tone):
        t = self.tokens
        palette = {
            "running": (t.on_accent, t.accent),
            "error": (t.err, t.err_bg),
            "warn": (t.warn, t.warn_bg),
            "ok": (t.ok, t.ok_bg),
            "muted": (t.muted, t.rail),
        }
        fg, bg = palette.get(tone, palette["muted"])
        badge.setText(text)
        badge.setStyleSheet(f"color:{fg}; background:{bg}; border-radius:5px; padding:2px 8px; font-size:12px; font-weight:700;")

    def _update_capsule_text(self):
        chevron = "▴" if self.drawer.is_open else "▾"
        base = getattr(self, "_capsule_summary", "报告状态")
        self.capsule.setText(f"{base}  {chevron}")

    def update_task(self, state):
        request = state.get("request", {})
        if request.get("automatic") and not state["pending"]:
            result = self.results.setdefault(request["kind"], {})
            result["error"] = state.get("error")
            if state.get("entry_id"):
                result.update(entry_id=state["entry_id"], request=deepcopy(request))
        elif request and not request.get("automatic"):
            self._manual_state = deepcopy(state)
        self.refresh()

    def refresh(self):
        state = self.jobs.state
        running = state.get("request", {}) if state["pending"] else {}
        self.cancel_button.setVisible(bool(state["pending"]))
        if running and not running.get("automatic"):
            kind_name = KINDS.get(running.get("kind"), "主题汇报")
            prefix = "重新生成" if running.get("entry_id") else "对比版" if running.get("comparison") else "手动生成"
            self._style_badge(self.manual_badge, "生成中", "running")
            self.manual_label.setText(f"{prefix} · {kind_name}：{state['stage']}")
            self.manual_row.show()
        elif self._manual_state and not self._manual_state.get("pending"):
            req = self._manual_state.get("request", {})
            kind_name = KINDS.get(req.get("kind"), "主题汇报")
            prefix = "重新生成" if req.get("entry_id") else "对比版" if req.get("comparison") else "手动生成"
            if self._manual_state.get("error"):
                self._style_badge(self.manual_badge, "失败", "error")
                self.manual_label.setText(f"{prefix} · {kind_name}：{self._manual_state['error']}")
            else:
                self._style_badge(self.manual_badge, "已完成", "ok")
                self.manual_label.setText(f"{prefix} · {kind_name}：{self._manual_state.get('stage', '已完成')}")
            self.manual_row.show()
        else:
            self.manual_row.hide()

        blocked_count, done_count, due_count = 0, 0, 0
        running_label = None
        chip_parts = []
        for row in self.cycles.overview():
            kind = row["kind"]
            widgets, result = self.rows[kind], self.results.get(kind, {})
            request = row["request"]
            if running.get("automatic") and running["kind"] == kind:
                text = cycle_range(running) + " · " + state["stage"]
                self._style_badge(widgets["badge"], "生成中", "running")
                running_label = f"正在生成 {KINDS[kind]}"
                chip_parts.append(f"{KINDS[kind]}:生成中")
            elif row["blocked"] and request:
                text = cycle_range(request) + " · " + (result.get("error") or "生成失败") + "，等待重试"
                self._style_badge(widgets["badge"], "待重试", "error")
                blocked_count += 1
                chip_parts.append(f"{KINDS[kind]}:失败")
            elif request:
                text = cycle_range(request) + " · 等待补做"
                self._style_badge(widgets["badge"], "待补做", "warn")
                due_count += 1
                chip_parts.append(f"{KINDS[kind]}:待补做")
            elif result.get("entry_id"):
                text = cycle_range(result["request"]) + " · 已完成"
                self._style_badge(widgets["badge"], "已完成", "ok")
                done_count += 1
                chip_parts.append(f"{KINDS[kind]}:已完成")
            elif row["enabled"]:
                text = "下次 " + datetime.fromisoformat(row["next_due"]).strftime("%m-%d %H:%M")
                self._style_badge(widgets["badge"], "正常", "muted")
                chip_parts.append(f"{KINDS[kind]}:正常")
            else:
                text = "自动生成已关闭"
                self._style_badge(widgets["badge"], "已关闭", "muted")
                chip_parts.append(f"{KINDS[kind]}:关闭")
            widgets["label"].setText(KINDS[kind] + "：" + text)
            widgets["open"].setVisible(bool(result.get("entry_id")))
            widgets["retry"].setVisible(bool(row["blocked"] and request))
            widgets["retry"].setEnabled(not state["pending"])

        if running and not running.get("automatic"):
            kind_name = KINDS.get(running.get("kind"), "汇报")
            self._capsule_summary = f"● 正在{'重新生成' if running.get('entry_id') else '生成'} {kind_name}"
        elif running_label:
            self._capsule_summary = f"● {running_label}"
        elif blocked_count:
            self._capsule_summary = f"● 周期报告 · {blocked_count} 项待重试"
        elif due_count:
            self._capsule_summary = f"● 周期报告 · {due_count} 项待补做"
        elif done_count:
            self._capsule_summary = f"● 周期报告 · {done_count} 项已更新"
        else:
            self._capsule_summary = "○ 周期报告 · 全部正常"
        self.summary_chips.setText("  ·  ".join(chip_parts))
        self._update_capsule_text()
        self.drawer.sync_height()


class CyclePage(QWidget):
    retry_requested = Signal(str)
    settings_changed = Signal()

    def __init__(self, settings, cycles, jobs):
        super().__init__()
        self.settings, self.cycles, self.jobs = settings, cycles, jobs
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        body = QWidget()
        scroll.setWidget(body)
        outer.addWidget(scroll)
        layout = QVBoxLayout(body)
        layout.setContentsMargins(40, 28, 40, 28)
        layout.setSpacing(12)
        layout.addWidget(heading("周期设置"))
        note = QLabel("打开后立即检查补做；仅在程序打开期间运行。同类积压合并一份，覆盖至最近一次配置的执行时刻。")
        note.setObjectName("muted")
        note.setWordWrap(True)
        layout.addWidget(note)
        self.table = QTableWidget(3, 6)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setHorizontalHeaderLabels(["内容", "自动生成", "间隔", "下次执行", "状态", "重试"])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.table.horizontalHeader().setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.table.verticalHeader().hide()
        self.table.setShowGrid(False)
        self.table.setFocusPolicy(Qt.NoFocus)
        self.controls = {}
        self.units = {}
        self.retry_buttons = {}
        for row, snapshot in enumerate(cycles.overview()):
            kind = snapshot["kind"]
            rule = settings.data["cycles"][kind]
            enabled = Switch()
            enabled.setChecked(rule["enabled"])
            days = QSpinBox()
            days.setMinimumHeight(34)
            days.setRange(1, 366)
            weeks = rule["days"] % 7 == 0
            days.setValue(rule["days"] // 7 if weeks else rule["days"])
            units = QComboBox()
            units.addItem("天", 1)
            units.addItem("周", 7)
            units.setCurrentIndex(1 if weeks else 0)
            self.units[kind] = units
            interval = QWidget()
            interval_layout = QHBoxLayout(interval)
            interval_layout.setContentsMargins(6, 4, 6, 4)
            interval_layout.addWidget(days)
            interval_layout.addWidget(units)
            switch_host = QWidget()
            switch_layout = QHBoxLayout(switch_host)
            switch_layout.setContentsMargins(14, 4, 14, 4)
            switch_layout.addWidget(enabled)
            switch_layout.addStretch()
            self.controls[kind] = (enabled, days)
            self.table.setItem(row, 0, QTableWidgetItem(KINDS[kind]))
            self.table.setCellWidget(row, 1, switch_host)
            self.table.setCellWidget(row, 2, interval)
            retry = QPushButton("重试")
            retry.setObjectName("ghost")
            retry.clicked.connect(lambda checked=False, k=kind: self.retry_requested.emit(k))
            self.retry_buttons[kind] = retry
            retry_host = QWidget()
            retry_layout = QHBoxLayout(retry_host)
            retry_layout.setContentsMargins(6, 8, 6, 8)
            retry_layout.addWidget(retry)
            retry_layout.addStretch()
            self.table.setCellWidget(row, 5, retry_host)
            self.table.setRowHeight(row, 56)
        self.table.setFixedHeight(40 + 3 * 56 + 2)
        layout.addWidget(self.table)
        time_row = QHBoxLayout()
        self.clock = QTimeEdit()
        self.clock.setDisplayFormat("HH:mm")
        anchor = datetime.fromisoformat(next(iter(settings.data["cycles"].values()))["anchor"])
        self.clock.setTime(QTime(anchor.hour, anchor.minute))
        time_row.addWidget(QLabel("本机执行时间"))
        time_row.addWidget(self.clock)
        time_row.addStretch()
        save = QPushButton("保存周期设置")
        save.clicked.connect(self.save)
        time_row.addWidget(save)
        layout.addLayout(time_row)
        layout.addSpacing(24)
        layout.addWidget(heading("生成任务"))
        self.task = QLabel()
        self.task.setWordWrap(True)
        layout.addWidget(self.task)
        actions = QHBoxLayout()
        cancel = QPushButton("取消当前任务")
        cancel.clicked.connect(jobs.cancel)
        actions.addWidget(cancel)
        actions.addStretch()
        layout.addLayout(actions)
        layout.addStretch()
        jobs.observe(self.update_task)
        self.refresh()

    def save(self):
        try:
            rules = deepcopy(self.settings.data["cycles"])
            for kind, (enabled, days) in self.controls.items():
                rules[kind].update(enabled=enabled.isChecked(), days=days.value() * self.units[kind].currentData())
                anchor = datetime.fromisoformat(rules[kind]["anchor"])
                rules[kind]["anchor"] = anchor.replace(hour=self.clock.time().hour(), minute=self.clock.time().minute()).isoformat()
            self.settings.update(cycles=rules)
            self.cycles.blocked.clear()
            self.refresh()
            self.settings_changed.emit()
        except (OSError, ValueError) as error:
            self.task.setText(str(error))

    def refresh(self):
        state = self.jobs.state
        running = state.get("request", {}) if state["pending"] else {}
        for index, row in enumerate(self.cycles.overview()):
            kind = row["kind"]
            due = datetime.fromisoformat(row["next_due"])
            status = "等待手动重试" if row["blocked"] else "等待补做" if row["request"] else "等待到期"
            if not row["enabled"]:
                status = "已关闭"
            if running.get("automatic") and running["kind"] == kind:
                status = "生成中"
            self.table.setItem(index, 3, QTableWidgetItem(due.strftime("%Y-%m-%d %H:%M") if row["enabled"] else "已关闭"))
            self.table.setItem(index, 4, QTableWidgetItem(status))
            self.retry_buttons[kind].setEnabled(bool(row["blocked"] and row["request"] and not state["pending"]))

    def update_task(self, state):
        self.task.setText(state["stage"] + ("\n" + state["error"] if state.get("error") else ""))
        self.refresh()


class SourcePage(QWidget):
    def __init__(self, settings, sources):
        super().__init__()
        self.settings, self.sources = settings, sources
        layout = QVBoxLayout(self)
        layout.setContentsMargins(40, 28, 40, 28)
        layout.setSpacing(12)
        layout.addWidget(heading("资料来源"))
        note = QLabel("Git 集合只发现直接子项目。普通目录用于工作总结，首次保存将现有文本和 PPTX 建为背景；以后按内容变化纳入，并说明迟到材料的时间限制。")
        note.setObjectName("muted")
        note.setWordWrap(True)
        layout.addWidget(note)
        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["启用", "路径", "读取方式"])
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        layout.addWidget(self.table)
        buttons = QHBoxLayout()
        for label, action in (("添加目录", self.add), ("移除选中目录", self.remove), ("保存登记表", self.save), ("导入 ChatGPT／文本", self.import_file)):
            button = QPushButton(label)
            if sources.config.get("demo") and label in ("添加目录", "导入 ChatGPT／文本"):
                button.setEnabled(False)
                button.setToolTip("演示模式不读取真实文件")
            button.clicked.connect(action)
            buttons.addWidget(button)
        layout.addLayout(buttons)
        self.message = QLabel()
        self.message.setWordWrap(True)
        layout.addWidget(self.message)
        self.imported = QListWidget()
        layout.addWidget(self.imported)
        self.refresh()

    def refresh(self):
        self.table.setRowCount(0)
        for source in self.settings.data["sources"]:
            self.add_row(source)
        self.imported.clear()
        for item in self.settings.data["imports"]:
            self.imported.addItem(f"{item['name']} · {item['count']} 条文本 · {item['imported_at'][:10]}")

    def add_row(self, source):
        row = self.table.rowCount()
        self.table.insertRow(row)
        enabled = QCheckBox()
        enabled.setChecked(source.get("enabled", True))
        path = QTableWidgetItem(source["path"])
        path.setData(Qt.UserRole, source["id"])
        mode = QComboBox()
        mode.addItem("单个 Git 项目", "git")
        mode.addItem("直接子项目集合", "projects")
        mode.addItem("普通目录（工作资料）", "directory")
        mode.setCurrentIndex(mode.findData(source.get("type", "git")))
        self.table.setCellWidget(row, 0, enabled)
        self.table.setItem(row, 1, path)
        self.table.setCellWidget(row, 2, mode)
        self.table.setRowHeight(row, 50)

    def add(self):
        path = QFileDialog.getExistingDirectory(self, "登记资料目录")
        if path:
            self.add_row({"id": uuid4().hex, "path": path, "enabled": True, "type": "git"})

    def remove(self):
        if self.table.currentRow() >= 0:
            self.table.removeRow(self.table.currentRow())

    def save(self):
        values = []
        for row in range(self.table.rowCount()):
            item = self.table.item(row, 1)
            if not Path(item.text()).is_absolute():
                self.message.setText("登记路径必须为绝对路径")
                return
            values.append({"id": item.data(Qt.UserRole), "path": item.text(), "enabled": self.table.cellWidget(row, 0).isChecked(),
                           "type": self.table.cellWidget(row, 2).currentData()})
        try:
            self.sources.register(values)
            self.message.setText("登记表已保存。")
        except (OSError, DiaryError) as error:
            self.message.setText(str(error))

    def import_file(self):
        path, _ = QFileDialog.getOpenFileName(self, "导入对话或文本", filter="对话与文本 (*.zip *.json *.md *.txt)")
        if path:
            try:
                count = self.sources.import_file(path)
                self.refresh()
                self.message.setText(f"已导入 {count} 条文本。" if count else "该文件已导入，未重复添加。")
            except Exception as error:
                self.message.setText("导入失败，既有记录未改动：" + str(error))


class ReportPage(QWidget):
    def __init__(self, reports, settings, jobs):
        super().__init__()
        self.reports, self.settings, self.jobs = reports, settings, jobs
        self.extra_paths = []
        layout = QVBoxLayout(self)
        layout.setContentsMargins(40, 28, 40, 24)
        layout.addWidget(heading("主题汇报"))
        splitter = QSplitter()
        layout.addWidget(splitter, 1)
        tabs = QTabWidget()
        form_widget = QWidget()
        form = QVBoxLayout(form_widget)
        form.setContentsMargins(0, 12, 12, 0)
        form.setSpacing(8)
        self.provider_label = QLabel()
        self.refresh_provider()
        form.addWidget(self.provider_label)
        form.addWidget(QLabel("主题"))
        topic_row = QHBoxLayout()
        self.topic = QComboBox()
        self.topic.currentIndexChanged.connect(self.topic_changed)
        topic_row.addWidget(self.topic, 1)
        manage = QPushButton("管理主题")
        manage.clicked.connect(self.manage_topics)
        topic_row.addWidget(manage)
        form.addLayout(topic_row)
        self.description = QLabel()
        self.description.setWordWrap(True)
        self.description.setObjectName("muted")
        form.addWidget(self.description)
        form.addSpacing(14)
        form.addWidget(QLabel("时间范围（包含结束当天）"))
        dates = QHBoxLayout()
        self.start, self.end = date_input(QDate.currentDate().addDays(-20)), date_input()
        dates.addWidget(self.start)
        dates.addWidget(QLabel("—"))
        dates.addWidget(self.end)
        dates.addStretch()
        form.addLayout(dates)
        form.addWidget(QLabel("补充要求"))
        self.prompt = QTextEdit()
        self.prompt.setPlaceholderText("说明关注内容、所需数据及文件格式。额外绝对路径可单独占一行或使用引号。")
        form.addWidget(self.prompt, 1)
        checks = QHBoxLayout()
        checks.setSpacing(18)
        self.include = {}
        for key in ("diary", "development", "work"):
            check = QCheckBox(KINDS[key])
            check.setChecked(True)
            self.include[key] = check
            checks.addWidget(check)
        checks.addStretch()
        form.addLayout(checks)
        style_checks = QHBoxLayout()
        style_checks.setSpacing(18)
        self.zf = QCheckBox("user-style 风格")
        style_checks.addWidget(self.zf)
        self.personal_archive = QCheckBox("使用已确认个人档案")
        self.personal_archive.setChecked(False)
        style_checks.addWidget(self.personal_archive)
        style_checks.addStretch()
        form.addLayout(style_checks)
        add = QPushButton("本次补充资料…")
        add.setEnabled(not jobs.config.get("demo"))
        add.clicked.connect(self.add_extra)
        form.addWidget(add)
        self.extra = QLabel()
        self.extra.setWordWrap(True)
        form.addWidget(self.extra)
        form.addWidget(QLabel("输出目录"))
        output = QHBoxLayout()
        self.output = QLineEdit()
        self.output.setPlaceholderText("选择本机目录")
        choose = QPushButton("选择…")
        choose.clicked.connect(self.choose_output)
        output.addWidget(self.output, 1)
        output.addWidget(choose)
        form.addLayout(output)
        self.generate = QPushButton("生成材料包")
        self.generate.setObjectName("primary")
        self.generate.clicked.connect(self.submit)
        form.addWidget(self.generate)
        warning = QLabel(NOTICE)
        warning.setWordWrap(True)
        warning.setObjectName("muted")
        form.addWidget(warning)
        tabs.addTab(form_widget, "新建汇报")
        self.history = QListWidget()
        self.history.currentRowChanged.connect(self.select_report)
        tabs.addTab(self.history, "历史汇报")
        splitter.addWidget(tabs)
        right = QWidget()
        right_layout = QVBoxLayout(right)
        right_layout.addWidget(heading("材料包预览"))
        self.files = QListWidget()
        self.files.setMaximumHeight(190)
        self.files.currentTextChanged.connect(self.preview_file)
        right_layout.addWidget(self.files)
        self.preview_stack = QStackedWidget()
        self.preview = QTextBrowser()
        self.preview.setOpenLinks(False)
        self.preview.setPlainText("生成后的正文、证据与数据会在这里显示。")
        self.image = QLabel()
        self.image.setAlignment(Qt.AlignCenter)
        self.pdf_document = QPdfDocument(self)
        self.pdf = QPdfView()
        self.pdf.setDocument(self.pdf_document)
        self.pdf.setZoomMode(QPdfView.ZoomMode.FitToWidth)
        for widget in (self.preview, self.image, self.pdf): self.preview_stack.addWidget(widget)
        right_layout.addWidget(self.preview_stack, 1)
        self.open_output = QPushButton("打开输出目录")
        self.open_output.setEnabled(False)
        self.open_output.clicked.connect(self.open_folder)
        right_layout.addWidget(self.open_output)
        splitter.addWidget(right)
        splitter.setSizes([540, 580])
        self.message = QLabel()
        self.message.setWordWrap(True)
        layout.addWidget(self.message)
        self.current_report = None
        self.refresh()
        jobs.observe(self.job_changed)

    def refresh_provider(self):
        config = self.jobs.config
        name = "演示" if config.get("demo") else {"codex": "Codex", "deepseek": "DeepSeek Harness", "agy": "Antigravity CLI"}.get(config.get("provider", "codex"), "未知服务")
        self.provider_label.setText("生成服务商：" + name)

    def refresh(self):
        self.topic.clear()
        for topic in self.settings.data["topics"]:
            self.topic.addItem(topic["name"], topic)
        self.history.clear()
        for report in self.settings.data["reports"]:
            self.history.addItem(report["start"][:10] + " — " + report["end"][:10] + "\n" + report["title"])

    def topic_changed(self):
        topic = self.topic.currentData() or {}
        self.description.setText(topic.get("description", "请先添加一个主题"))

    def manage_topics(self):
        topic = deepcopy(self.topic.currentData() or {})
        dialog = QDialog(self)
        dialog.setWindowTitle("管理主题")
        layout = QFormLayout(dialog)
        name = QLineEdit(topic.get("name", ""))
        description = QTextEdit(topic.get("description", ""))
        prompt = QTextEdit(topic.get("prompt", ""))
        layout.addRow("名称", name)
        layout.addRow("目标与边界", description)
        layout.addRow("默认 prompt", prompt)
        actions = QHBoxLayout()
        def save(as_new=False):
            try:
                self.reports.save_topic({"id": None if as_new else topic.get("id"), "name": name.text(),
                    "description": description.toPlainText(), "prompt": prompt.toPlainText()})
                self.refresh()
                dialog.accept()
            except DiaryError as error:
                QMessageBox.warning(dialog, "检查主题", str(error))
        def remove():
            if topic and QMessageBox.question(dialog, "移除主题", "移除这个主题？已生成的材料包仍保留。") == QMessageBox.Yes:
                self.reports.remove_topic(topic["id"])
                self.refresh()
                dialog.accept()
        for label, action in (("保存修改", lambda: save()), ("另存新主题", lambda: save(True)), ("移除主题", remove)):
            button = QPushButton(label)
            button.clicked.connect(action)
            actions.addWidget(button)
        layout.addRow(actions)
        dialog.exec()

    def add_extra(self):
        paths, _ = QFileDialog.getOpenFileNames(self, "本次额外资料（不会自动登记）")
        self.extra_paths = list(dict.fromkeys([*self.extra_paths, *paths]))
        self.extra.setText("\n".join(self.extra_paths))

    def choose_output(self):
        path = QFileDialog.getExistingDirectory(self, "选择材料包输出目录")
        if path:
            self.output.setText(path)

    def submit(self):
        try:
            topic = self.topic.currentData()
            if not topic:
                raise DiaryError("请先创建一个主题")
            request = {"kind": "report", "start": datetime.combine(self.start.date().toPython(), datetime.min.time()).astimezone().isoformat(),
                "end": datetime.combine(self.end.date().addDays(1).toPython(), datetime.min.time()).astimezone().isoformat(),
                "topic": topic, "prompt": topic.get("prompt", "") + "\n" + self.prompt.toPlainText(),
                "include": [k for k, check in self.include.items() if check.isChecked()], "zf": self.zf.isChecked(),
                "personal_archive": self.personal_archive.isChecked(),
                "extra_paths": self.extra_paths, "output_dir": self.output.text().strip()}
            self.jobs.submit(request)
        except (DiaryError, OSError) as error:
            self.message.setText(str(error))

    def job_changed(self, state):
        self.generate.setEnabled(not state["pending"])
        if state.get("request", {}).get("kind") == "report":
            self.message.setText(state["stage"] + ("：" + state["error"] if state.get("error") else ""))
            if not state["pending"] and state.get("report"):
                self.refresh()
                self.history.setCurrentRow(self.history.count() - 1)

    def select_report(self, row):
        if row < 0:
            return
        self.current_report = self.settings.data["reports"][row]
        self.files.clear()
        self.files.addItems(self.current_report["files"])
        self.open_output.setEnabled(True)
        if self.files.count(): self.files.setCurrentRow(0)

    def preview_file(self, name):
        if not name or not self.current_report:
            return
        try:
            if Path(name).name != name:
                raise DiaryError("无效材料路径")
            path = Path(self.current_report["path"]) / name
            self.preview_stack.setCurrentIndex(0)
            if path.suffix.lower() in (".png", ".svg"):
                pixmap = QPixmap(str(path))
                self.image.setPixmap(pixmap.scaled(700, 500, Qt.KeepAspectRatio, Qt.SmoothTransformation))
                self.preview_stack.setCurrentIndex(1)
            elif path.suffix.lower() == ".pdf":
                self.pdf_document.close()
                self.pdf_document.load(str(path))
                self.preview_stack.setCurrentIndex(2)
            elif path.suffix.lower() == ".md":
                self.preview.setMarkdown(path.read_text(encoding="utf-8"))
            elif path.suffix.lower() == ".html":
                self.preview.setHtml(path.read_text(encoding="utf-8"))
            else:
                self.preview.setPlainText(path.read_text(encoding="utf-8"))
        except (OSError, DiaryError) as error:
            self.preview.setPlainText(str(error))

    def open_folder(self):
        if self.current_report:
            self.message.setText(NOTICE)
            QDesktopServices.openUrl(QUrl.fromLocalFile(self.current_report["path"]))
