import json
from pathlib import Path

import pytest

from ai_workbench.external_tools import (
    DEFAULT_REGISTRY_PATH,
    DemoExternalToolAdapter,
    ExternalToolLauncher,
    ExternalToolSpec,
    WindowsExternalToolAdapter,
    load_external_tools,
    resolve_external_tool_config,
)


class ControlledExternalToolAdapter:
    def __init__(self):
        self.requests = []
        self._callbacks = []

    def launch(self, spec, complete):
        self.requests.append(spec.id)
        self._callbacks.append(complete)

    def complete(self, error=None):
        callback = self._callbacks.pop(0)
        callback(error)


def test_default_registry_loads_paperdesk_as_non_asset_external_tool():
    tools = load_external_tools()
    assert tools == load_external_tools(DEFAULT_REGISTRY_PATH)
    by_id = {tool.id: tool for tool in tools}
    assert "paperdesk" in by_id
    paperdesk = by_id["paperdesk"]
    assert isinstance(paperdesk, ExternalToolSpec)
    assert paperdesk.display_name == "PaperDesk"
    assert paperdesk.boundary == "external_tool"
    assert paperdesk.ownership == "external_not_asset"
    assert paperdesk.config_key == "paperdesk"
    assert paperdesk.repository_url == "https://github.com/AnieerLhayK/PaperDesk"
    assert paperdesk.upstream_url == "https://github.com/egg-pikaq/PaperDesk"


def test_registry_rejects_machine_paths_wrong_boundary_and_duplicates(tmp_path):
    bad_boundary = tmp_path / "bad_boundary.json"
    bad_boundary.write_text(
        json.dumps(
            {
                "schema_version": "1.0",
                "tools": [
                    {
                        "id": "paperdesk",
                        "display_name": "PaperDesk",
                        "boundary": "owned_asset",
                        "ownership": "external_not_asset",
                        "launch_kind": "electron_app",
                        "config_key": "paperdesk",
                        "repository_url": "https://github.com/AnieerLhayK/PaperDesk",
                        "license_note": "Fork attribution",
                        "summary": "Reader",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="boundary"):
        load_external_tools(bad_boundary)

    host_path = tmp_path / "host_path.json"
    host_path.write_text(
        json.dumps(
            {
                "schema_version": "1.0",
                "tools": [
                    {
                        "id": "paperdesk",
                        "display_name": "PaperDesk",
                        "boundary": "external_tool",
                        "ownership": "external_not_asset",
                        "launch_kind": "electron_app",
                        "config_key": "paperdesk",
                        "repository_url": "https://github.com/AnieerLhayK/PaperDesk",
                        "license_note": "See " + "Z:" + "/private/PaperDesk",
                        "summary": "Reader",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="Machine path"):
        load_external_tools(host_path)

    duplicate = tmp_path / "duplicate.json"
    item = {
        "id": "paperdesk",
        "display_name": "PaperDesk",
        "boundary": "external_tool",
        "ownership": "external_not_asset",
        "launch_kind": "electron_app",
        "config_key": "paperdesk",
        "repository_url": "https://github.com/AnieerLhayK/PaperDesk",
        "license_note": "Fork attribution",
        "summary": "Reader",
    }
    duplicate.write_text(json.dumps({"schema_version": "1.0", "tools": [item, item]}), encoding="utf-8")
    with pytest.raises(ValueError, match="Duplicate"):
        load_external_tools(duplicate)

    cred_url = tmp_path / "cred_url.json"
    cred_url.write_text(
        json.dumps(
            {
                "schema_version": "1.0",
                "tools": [{**item, "repository_url": "https://user:pass@github.com/AnieerLhayK/PaperDesk"}],
            }
        ),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="credentials"):
        load_external_tools(cred_url)

    extra_root = tmp_path / "extra_root.json"
    extra_root.write_text(
        json.dumps({"schema_version": "1.0", "tools": [item], "host_secret": "nope"}),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="Unexpected root fields"):
        load_external_tools(extra_root)

    extra_entry = tmp_path / "extra_entry.json"
    extra_entry.write_text(
        json.dumps({"schema_version": "1.0", "tools": [{**item, "local_path": "nope"}]}),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="Unexpected fields"):
        load_external_tools(extra_entry)


def test_resolve_external_tool_config_handles_missing_valid_and_invalid(tmp_path):
    assert resolve_external_tool_config({}, "paperdesk") is None
    assert resolve_external_tool_config({"external_tools": {}}, "paperdesk") is None

    exe = tmp_path / "electron.exe"
    exe.write_bytes(b"stub")
    app_dir = tmp_path / "PaperDesk"
    app_dir.mkdir()
    data_dir = tmp_path / "data"

    resolved = resolve_external_tool_config(
        {
            "external_tools": {
                "paperdesk": {
                    "executable": str(exe),
                    "app_dir": str(app_dir),
                    "data_dir": str(data_dir),
                }
            }
        },
        "paperdesk",
    )
    assert resolved.executable == exe.resolve()
    assert resolved.app_dir == app_dir.resolve()
    assert resolved.data_dir == data_dir.resolve()

    with pytest.raises(ValueError, match="绝对路径"):
        resolve_external_tool_config(
            {"external_tools": {"paperdesk": {"executable": "relative/electron.exe", "app_dir": str(app_dir)}}},
            "paperdesk",
        )


def test_external_tool_launcher_reentry_success_failure_and_retry():
    spec = load_external_tools(DEFAULT_REGISTRY_PATH)[0]
    adapter = ControlledExternalToolAdapter()
    launcher = ExternalToolLauncher(spec, adapter, configured=True)
    observed = []
    launcher.observe(observed.append)

    assert launcher.launch() is True
    assert launcher.state.pending is True
    assert launcher.launch() is False  # blocks reentry while pending
    assert adapter.requests == ["paperdesk"]

    adapter.complete()
    assert launcher.state.pending is False
    assert launcher.state.error is None
    assert "已打开" in launcher.state.detail

    assert launcher.launch() is True
    adapter.complete("启动失败")
    assert launcher.state.pending is False
    assert launcher.state.error == "启动失败"

    assert launcher.launch() is True
    adapter.complete()
    assert launcher.state.error is None


def test_windows_external_tool_adapter_builds_literal_argv_without_shell(tmp_path, monkeypatch):
    spec = load_external_tools(DEFAULT_REGISTRY_PATH)[0]
    exe = tmp_path / "electron.exe"
    exe.write_bytes(b"stub")
    app_dir = tmp_path / "PaperDesk"
    app_dir.mkdir()
    data_dir = tmp_path / "PaperDesk Data"

    captured = {}

    def fake_popen(argv, **kwargs):
        captured["argv"] = argv
        captured["kwargs"] = kwargs
        return object()

    monkeypatch.setattr("ai_workbench.external_tools.subprocess.Popen", fake_popen)
    adapter = WindowsExternalToolAdapter(
        {
            "external_tools": {
                "paperdesk": {
                    "executable": str(exe),
                    "app_dir": str(app_dir),
                    "data_dir": str(data_dir),
                }
            }
        }
    )
    results = []
    adapter.launch(spec, results.append)
    assert results == [None]
    assert captured["argv"] == [str(exe.resolve()), str(app_dir.resolve()), "--data-dir", str(data_dir.resolve())]
    assert captured["kwargs"]["cwd"] == str(app_dir.resolve())
    assert captured["kwargs"].get("shell", False) is False


def test_muti_ai_external_tools_category_collapsed_unconfigured_and_launch(qt_app):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from ai_workbench.app import Workbench
    from ai_workbench.lifecycle import Controller
    from conftest import ControlledAdapter

    service_adapters = {key: ControlledAdapter() for key in ("commander", "hermes")}
    controllers = {key: Controller(adapter) for key, adapter in service_adapters.items()}

    # Unconfigured real mode: external_tools exists, collapsed by default, button disabled
    window = Workbench(controllers)
    window.show()
    qt_app.processEvents()
    try:
        assert "external_tools" in window.groups
        assert not window.groups["external_tools"].header.isChecked()
        assert len(window.rows) == 2  # service rows contract preserved
        row = window.external_tool_rows["paperdesk"]
        assert not row.open_button.isEnabled()
        assert "未配置" in row.status.text()
    finally:
        window.close()

    # Configured controlled adapter: expand, launch, pending, success, failure
    spec = load_external_tools(DEFAULT_REGISTRY_PATH)[0]
    ext_adapter = ControlledExternalToolAdapter()
    ext_launchers = {"paperdesk": ExternalToolLauncher(spec, ext_adapter, configured=True)}
    window2 = Workbench(controllers, external_tool_launchers=ext_launchers)
    window2.show()
    qt_app.processEvents()
    try:
        group = window2.groups["external_tools"]
        group.header.setChecked(True)
        qt_app.processEvents()
        row = window2.external_tool_rows["paperdesk"]
        assert row.isVisible()
        assert row.open_button.isEnabled()
        window2.scroll.ensureWidgetVisible(row.open_button)
        qt_app.processEvents()
        QTest.mouseClick(row.open_button, Qt.MouseButton.LeftButton)
        assert not row.open_button.isEnabled()
        assert ext_adapter.requests == ["paperdesk"]
        ext_adapter.complete()
        assert row.open_button.isEnabled()
        assert "已打开" in row.status.text()
        QTest.mouseClick(row.open_button, Qt.MouseButton.LeftButton)
        ext_adapter.complete("启动失败")
        assert row.error.isVisible()
        assert "启动失败" in row.error.text()
    finally:
        window2.close()


def test_muti_ai_demo_mode_enables_external_tools_without_host_paths(qt_app):
    from ai_workbench.app import Workbench

    window = Workbench(demo=True)
    window.show()
    qt_app.processEvents()
    try:
        row = window.external_tool_rows["paperdesk"]
        assert row.open_button.isEnabled()
    finally:
        window.close()
