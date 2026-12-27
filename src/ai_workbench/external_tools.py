"""Portable registry and launch-only seam for registered external tools (non-assets)."""
from __future__ import annotations

from dataclasses import dataclass
from importlib import resources
import json
from pathlib import Path
import re
import subprocess
from urllib.parse import urlsplit
from PySide6.QtCore import QObject, QTimer

from .windows import DETACHED

DEFAULT_REGISTRY_PATH = Path(__file__).resolve().with_name("external_tools.json")
_MACHINE_PATH_RE = re.compile(r"(?:^|[\s\"'(=])(?:[A-Za-z]:[\\/]|\\\\[A-Za-z0-9_.-]+\\)")
_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")
_VALID_LAUNCH_KINDS = frozenset({"electron_app", "executable"})
_ALLOWED_ROOT_KEYS = frozenset({"schema_version", "purpose", "tools"})
_ALLOWED_TOOL_KEYS = frozenset({
    "id",
    "display_name",
    "boundary",
    "ownership",
    "launch_kind",
    "config_key",
    "repository_url",
    "upstream_url",
    "license_note",
    "summary",
})


@dataclass(frozen=True)
class ExternalToolSpec:
    id: str
    display_name: str
    boundary: str
    ownership: str
    launch_kind: str
    config_key: str
    repository_url: str
    license_note: str
    summary: str
    upstream_url: str = ""


@dataclass(frozen=True)
class ExternalToolHostConfig:
    executable: Path
    app_dir: Path | None = None
    data_dir: Path | None = None


@dataclass(frozen=True)
class ExternalToolLaunchState:
    pending: bool = False
    configured: bool = False
    detail: str = "未配置本机路径"
    error: str | None = None


def _reject_machine_path(value: str, field_name: str) -> None:
    if _MACHINE_PATH_RE.search(value):
        raise ValueError(f"Machine path is forbidden in portable registry field '{field_name}'")


def _require_https_url(value: object, field_name: str, *, optional: bool = False) -> str:
    if optional and (value is None or value == ""):
        return ""
    if not isinstance(value, str):
        raise ValueError(f"Field '{field_name}' must be an https:// URL")
    text = value.strip()
    _reject_machine_path(text, field_name)
    parsed = urlsplit(text)
    if parsed.scheme != "https" or not parsed.hostname:
        raise ValueError(f"Field '{field_name}' must be an https:// URL")
    if parsed.username is not None or parsed.password is not None:
        raise ValueError(f"Field '{field_name}' URL must not contain credentials")
    if parsed.query or parsed.fragment:
        raise ValueError(f"Field '{field_name}' URL must not contain query or fragment")
    return text


def _require_text(value: object, field_name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"Field '{field_name}' must be a non-empty string")
    text = value.strip()
    _reject_machine_path(text, field_name)
    return text


def load_external_tools(path: Path | None = None) -> tuple[ExternalToolSpec, ...]:
    if path is None:
        text = resources.files("ai_workbench").joinpath("external_tools.json").read_text(encoding="utf-8")
    else:
        text = Path(path).read_text(encoding="utf-8")
    raw = json.loads(text)
    if not isinstance(raw, dict) or raw.get("schema_version") != "1.0":
        raise ValueError("external_tools.json must declare schema_version '1.0'")
    extra_root = sorted(set(raw.keys()) - _ALLOWED_ROOT_KEYS)
    if extra_root:
        raise ValueError(f"Unexpected root fields in external_tools.json: {', '.join(extra_root)}")
    if "purpose" in raw:
        _require_text(raw.get("purpose"), "purpose")
    entries = raw.get("tools")
    if not isinstance(entries, list):
        raise ValueError("external_tools.json must contain a 'tools' list")
    specs: list[ExternalToolSpec] = []
    seen_ids: set[str] = set()
    for entry in entries:
        if not isinstance(entry, dict):
            raise ValueError("Each external tool entry must be an object")
        extra_entry = sorted(set(entry.keys()) - _ALLOWED_TOOL_KEYS)
        if extra_entry:
            raise ValueError(f"Unexpected fields in external tool entry: {', '.join(extra_entry)}")
        tool_id = _require_text(entry.get("id"), "id")
        if not _ID_RE.match(tool_id):
            raise ValueError(f"Invalid external tool id: {tool_id}")
        if tool_id in seen_ids:
            raise ValueError(f"Duplicate external tool id: {tool_id}")
        seen_ids.add(tool_id)
        boundary = _require_text(entry.get("boundary"), "boundary")
        if boundary != "external_tool":
            raise ValueError(f"External tool '{tool_id}' must declare boundary='external_tool'")
        ownership = _require_text(entry.get("ownership"), "ownership")
        if ownership != "external_not_asset":
            raise ValueError(f"External tool '{tool_id}' must declare ownership='external_not_asset'")
        launch_kind = _require_text(entry.get("launch_kind"), "launch_kind")
        if launch_kind not in _VALID_LAUNCH_KINDS:
            raise ValueError(f"Unsupported launch_kind '{launch_kind}' for '{tool_id}'")
        config_key = _require_text(entry.get("config_key"), "config_key")
        if not _ID_RE.match(config_key):
            raise ValueError(f"Invalid config_key '{config_key}' for '{tool_id}'")
        specs.append(
            ExternalToolSpec(
                id=tool_id,
                display_name=_require_text(entry.get("display_name"), "display_name"),
                boundary=boundary,
                ownership=ownership,
                launch_kind=launch_kind,
                config_key=config_key,
                repository_url=_require_https_url(entry.get("repository_url"), "repository_url"),
                upstream_url=_require_https_url(entry.get("upstream_url"), "upstream_url", optional=True),
                license_note=_require_text(entry.get("license_note"), "license_note"),
                summary=_require_text(entry.get("summary"), "summary"),
            )
        )
    return tuple(specs)


def _require_abs_path(value: object, label: str) -> Path:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"外部工具配置缺少 {label}")
    path = Path(value.strip())
    if not path.is_absolute():
        raise ValueError(f"外部工具 {label} 必须为绝对路径")
    return path.resolve()


def resolve_external_tool_config(config: dict | None, config_key: str) -> ExternalToolHostConfig | None:
    if not isinstance(config, dict):
        return None
    section = config.get("external_tools")
    if section is None:
        return None
    if not isinstance(section, dict):
        raise ValueError("external_tools 配置格式无效")
    entry = section.get(config_key)
    if entry is None:
        return None
    if not isinstance(entry, dict):
        raise ValueError(f"外部工具 {config_key} 配置格式无效")
    executable = _require_abs_path(entry.get("executable"), "executable")
    if not executable.is_file():
        raise ValueError(f"外部工具可执行文件不存在：{executable.name}")
    app_dir = None
    if entry.get("app_dir"):
        app_dir = _require_abs_path(entry.get("app_dir"), "app_dir")
        if not app_dir.is_dir():
            raise ValueError(f"外部工具目录不存在：{app_dir.name}")
    data_dir = None
    if entry.get("data_dir"):
        data_dir = _require_abs_path(entry.get("data_dir"), "data_dir")
    return ExternalToolHostConfig(executable=executable, app_dir=app_dir, data_dir=data_dir)


class ExternalToolLauncher:
    """Independent launch/observe controller for a registered external tool."""

    def __init__(self, spec: ExternalToolSpec, adapter, *, configured: bool = False):
        self.spec = spec
        self.adapter = adapter
        self.observers = []
        self.state = ExternalToolLaunchState(
            pending=False,
            configured=configured,
            detail="点击打开外部工具" if configured else "未配置本机路径",
            error=None,
        )

    def observe(self, callback):
        self.observers.append(callback)
        callback(self.state)
        return lambda: self.observers.remove(callback) if callback in self.observers else None

    def _emit(self, state: ExternalToolLaunchState) -> None:
        self.state = state
        for callback in list(self.observers):
            callback(state)

    def launch(self) -> bool:
        if self.state.pending or not self.state.configured:
            return False
        self._emit(ExternalToolLaunchState(pending=True, configured=True, detail="正在打开外部工具…", error=None))

        def complete(error: str | None = None) -> None:
            if error:
                self._emit(ExternalToolLaunchState(pending=False, configured=True, detail="启动失败", error=error))
            else:
                self._emit(ExternalToolLaunchState(pending=False, configured=True, detail="已打开外部应用", error=None))

        try:
            self.adapter.launch(self.spec, complete)
        except Exception as exc:
            complete(str(exc) or "外部工具启动失败")
        return True


class DemoExternalToolAdapter(QObject):
    """Explicit --demo adapter: never reads real paths or spawns real processes."""

    def __init__(self, parent=None, delay_ms: int = 80):
        super().__init__(parent)
        self.delay_ms = delay_ms

    def launch(self, spec: ExternalToolSpec, complete) -> None:
        QTimer.singleShot(self.delay_ms, lambda: complete(None))


class WindowsExternalToolAdapter:
    """Detached, literal-path handoff for a configured Windows external tool."""

    def __init__(self, config: dict | None):
        self.config = config or {}

    def is_configured(self, spec: ExternalToolSpec) -> bool:
        section = self.config.get("external_tools") if isinstance(self.config, dict) else None
        return isinstance(section, dict) and isinstance(section.get(spec.config_key), dict)

    def launch(self, spec: ExternalToolSpec, complete) -> None:
        try:
            resolved = resolve_external_tool_config(self.config, spec.config_key)
            if resolved is None:
                complete("未配置本机路径")
                return
            argv = [str(resolved.executable)]
            if spec.launch_kind == "electron_app":
                if resolved.app_dir is None:
                    complete("外部 Electron 工具配置缺少 app_dir")
                    return
                argv.append(str(resolved.app_dir))
            if resolved.data_dir is not None:
                argv.extend(["--data-dir", str(resolved.data_dir)])
            cwd = str(resolved.app_dir) if resolved.app_dir is not None else str(resolved.executable.parent)
            subprocess.Popen(
                argv,
                cwd=cwd,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=DETACHED,
                shell=False,
            )
            complete(None)
        except Exception as exc:
            complete(str(exc) or "外部工具启动失败")
