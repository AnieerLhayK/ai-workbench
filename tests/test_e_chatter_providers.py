"""Exercise provider choices through the same seam used by desktop callers."""
import json
import threading
import zipfile

import pytest
import yaml

from ai_workbench.e_chatter import deepseek, migration
from ai_workbench.e_chatter.files import ChatterError
from ai_workbench.e_chatter.providers import Providers, selection
from ai_workbench.e_chatter.service import Service


def reviewed_rows(native=False):
    identifiers = deepseek.NATIVE_ROWS if native else deepseek.BASE_ROWS
    return [{"id": value, "name": deepseek.ROSTER_NAMES.get(value, "disabled-row")} for value in identifiers]


class Controlled:
    def __init__(self):
        self.requests = []

    def account(self):
        return {"connected": True, "label": "controlled", "models": [
            {"id": "a", "name": "A", "default": True, "efforts": [{"id": "high", "name": "High"}]},
            {"id": "b", "name": "B", "efforts": []}]}

    def generate(self, request, cancelled, emit):
        self.requests.append(request)
        emit("controlled")
        return dict(reply="controlled", status="completed", files=[], diagnosis="", handoff="", build_intake="")

    def close(self):
        pass


def test_codex_turn_choice_does_not_report_thread_default_as_actual(tmp_path, monkeypatch):
    from ai_workbench.e_chatter.codex import Codex
    class Rpc:
        def __init__(self):
            self.lock, self.events = threading.RLock(), {}
        def request(self, method, params, **kwargs):
            if method == "thread/start":
                return {"thread": {"id": "t"}, "model": "chosen", "reasoningEffort": "medium"}
            if method == "turn/start":
                assert params["effort"] == "high"
                self.events["t"].put({"method": "item/completed", "params": {"item": {"type": "agentMessage", "text": '{"reply":"ok"}'}}})
                self.events["t"].put({"method": "turn/completed", "params": {"turn": {"status": "completed"}}})
                return {"turn": {"id": "turn"}}
            return {}
    rpc = Rpc()
    monkeypatch.setattr(Codex, "connect", lambda self: rpc)
    request = {"payload": {"role": "chat"}, "model": "chosen", "execution": {"model": "chosen", "effort": "high"}}
    Codex(tmp_path, "synthetic").generate(request, threading.Event(), lambda text: None)
    assert request["execution"]["effort"] == "high"
    assert "actual_effort" not in request["execution"]


def test_provider_exit_reports_safe_code_without_raw_output(tmp_path):
    import sys
    from ai_workbench.e_chatter.codex import Rpc
    rpc = Rpc([sys.executable, "-u", "-c", "import sys; sys.stdin.readline(); print('synthetic-private-token',file=sys.stderr); sys.exit(17)"], tmp_path, label="Harness fixture", jsonrpc=True)
    try:
        with pytest.raises(ChatterError, match="退出码 17") as error:
            rpc.request("synthetic/status", {})
        assert "synthetic-private-token" not in str(error.value)
    finally:
        rpc.close()


def test_session_agent_preferences_survive_reopen_without_cross_talk(tmp_path):
    root = tmp_path / "data"
    s = Service(root)
    first, second = s.session(), s.session()
    s.models(first["id"], "codex", "a", "high")
    s.models(first["id"], "deepseek", "b")
    s.select_agent("deepseek")
    hub = Providers(s, {"codex": Controlled, "deepseek": Controlled})
    assert hub.bind(first["id"]) == {"agent": "deepseek", "model": "b", "effort": None}
    assert hub.bind(second["id"])["model"] == "a"
    s.store.close()
    s = Service(root)
    s.select_agent("codex")
    assert Providers(s, {"codex": Controlled}).bind(first["id"])["effort"] == "high"
    s.store.close()


def test_legacy_global_model_is_seeded_only_once(tmp_path):
    s = Service(tmp_path)
    session = s.session()
    value = s.store.get("sessions", session["id"])
    value.pop("model_preferences")
    s.store.db.execute("UPDATE documents SET body=? WHERE kind='sessions' AND id=?", (json.dumps(value), session["id"]))
    s.store.db.commit()
    s.settings(model="a")
    s.store.close()
    s = Service(tmp_path)
    assert s.store.get("sessions", session["id"])["model_preferences"]["codex"]["model"] == "a"
    s.models(session["id"], "codex", "b")
    s.store.close()
    s = Service(tmp_path)
    assert s.store.get("sessions", session["id"])["model_preferences"]["codex"]["model"] == "b"
    s.store.close()


@pytest.mark.parametrize("value", [{"model": "gone"}, {"model": "b", "effort": "high"}])
def test_unavailable_selection_never_falls_back(value):
    with pytest.raises(ChatterError):
        selection(Controlled().account()["models"], value)


def test_engineering_snapshot_and_global_switch_are_fixed():
    s = Service()
    session = s.session()
    confirmation = s.prepare_engineering(session["id"], "generator")
    task = s.start_engineering(session["id"], "generator", confirmation["token"])
    s.models(session["id"], "codex", "b", task_id=task["id"])
    hub = Providers(s, {"codex": Controlled, "deepseek": Controlled})
    bound = hub.bind(session["id"], task["id"], {"model": "b"})
    s.store.update("tasks", task["id"], execution=bound)
    with pytest.raises(ChatterError):
        s.select_agent("deepseek")
    with pytest.raises(ChatterError):
        s.models(session["id"], "codex", "a", task_id=task["id"])
    s.models(session["id"], "codex", "a")
    assert hub.bind(session["id"], task["id"])["model"] == "b"
    s.cancel_task(task["id"])
    s.select_agent("deepseek")


def test_migration_keeps_model_preferences_but_not_local_authorization(tmp_path):
    s = Service(tmp_path / "source")
    session = s.session()
    s.models(session["id"], "deepseek", "a", "high")
    s.authorize_provider(session["id"], "deepseek")
    s.settings(deepseek_cli="private-runtime", deepseek_auth="api_key")
    (s.root / "providers").mkdir()
    (s.root / "providers/credentials.yaml").write_text("synthetic-credential")
    archive = tmp_path / "transfer.zip"
    migration.export_package(s, archive)
    with zipfile.ZipFile(archive) as z:
        raw = z.read("library.json")
        assert b"private-runtime" not in raw and b"synthetic-credential" not in raw
        assert b"authorized_agents" not in raw
        assert not any(n.startswith("providers/") for n in z.namelist())
    target = Service(tmp_path / "target")
    preview = migration.preview_package(target, archive)
    migration.import_package(target, preview["token"])
    assert target.store.rows("sessions")[0]["model_preferences"]["deepseek"]["effort"] == "high"
    assert "deepseek" not in target.store.rows("sessions")[0].get("authorized_agents", [])


def test_request_execution_is_captured_in_message_and_diagnostic():
    s = Service()
    session = s.session()
    request = s.prepare_request(session["id"], "synthetic writing request")
    request["execution"] = {"agent": "codex", "model": "a", "effort": "high"}
    provider = Controlled()
    s.complete(request, provider.generate(request, threading.Event(), lambda _: None))
    assert s.store.rows("messages")[-1]["metadata"]["execution"] == request["execution"]


def test_archive_named_metadata_read_is_bounded(tmp_path):
    import struct
    from ai_workbench.e_chatter.harness_archive import read_file
    bad = tmp_path / "bad.asar"
    bad.write_bytes(struct.pack("<II", 4, 17*1024*1024))
    with pytest.raises(ChatterError):
        read_file(bad, "package.json")


@pytest.mark.parametrize("package", ["dsh-deepseek-account-platform", "dsh-deepseek-account"])
def test_account_adapter_selects_installed_reviewed_package(monkeypatch, tmp_path, package):
    def read_file(_archive, name):
        if name == f"dsh/node_modules/@deepseek-ai/{package}/package.json":
            return json.dumps({"name": f"@deepseek-ai/{package}"})
        raise ChatterError("missing")

    monkeypatch.setattr("ai_workbench.e_chatter.harness_archive.read_file", read_file)
    assert deepseek.qualified_account_package(tmp_path / "DeepSeek Harness.exe") == f"@deepseek-ai/{package}"


def test_account_adapter_rejects_unknown_package(monkeypatch, tmp_path):
    def missing(*_args):
        raise ChatterError("missing")
    monkeypatch.setattr("ai_workbench.e_chatter.harness_archive.read_file", missing)
    with pytest.raises(ChatterError, match="账号"):
        deepseek.qualified_account_package(tmp_path / "DeepSeek Harness.exe")


def test_control_profile_uses_installed_account_adapter(monkeypatch, tmp_path):
    from pathlib import Path
    exe = tmp_path / "DeepSeek Harness.exe"
    package = "@deepseek-ai/dsh-deepseek-account"
    monkeypatch.setattr(deepseek, "installation", lambda _cli: exe)
    monkeypatch.setattr(deepseek, "qualified_minimal_rows", lambda _exe: reviewed_rows(native=True))
    def read_file(_archive, name):
        if name.endswith("/dsh-deepseek-account/package.json"):
            return json.dumps({"name": package})
        raise ChatterError("missing")
    monkeypatch.setattr("ai_workbench.e_chatter.harness_archive.read_file", read_file)
    class FakeRpc:
        def __init__(self, command, *_args, **_kwargs):
            overlay = Path(command[command.index("--patch") + 1])
            rows = yaml.safe_load(overlay.read_text(encoding="utf-8"))[-1]["insert"]
            assert next(row for row in rows if row["id"] == "deepseek-account")["name"] == package
        def request(self, *_args, **_kwargs):
            return {"tools": [], "guard": True, "runtime": "e-chatter-dsh-1"}
    monkeypatch.setattr(deepseek, "Rpc", FakeRpc)
    assert isinstance(deepseek.DeepSeek(tmp_path / "data")._open(), FakeRpc)


def test_delayed_login_url_is_opened_once_without_leaking_into_ui(qt_app):
    from ai_workbench.e_chatter.app import Bridge

    class Delayed(Controlled):
        phase = "initializing"

        def account(self):
            return super().account() | {"connected": False, "attempt": {
                "id": "synthetic-attempt", "phase": self.phase,
                **({"authorizeUrl": "https://platform.deepseek.com/dsh/authorize?test=synthetic"} if self.phase == "waiting-browser" else {})}}

    s = Service()
    adapter = Delayed()
    bridge = Bridge(s, provider=adapter)
    bridge.provider = Providers(s, {"deepseek": lambda: adapter})
    bridge.open_url.disconnect()  # Test must never launch an actual browser.
    opened = []
    bridge.open_url.connect(opened.append)
    try:
        first = bridge.execute("account.status", {"agent": "deepseek"})
        assert first["attempt"]["phase"] == "initializing" and opened == []
        adapter.phase = "waiting-browser"
        state = bridge.execute("account.status", {"agent": "deepseek"})
        bridge.execute("account.status", {"agent": "deepseek"})
        assert len(opened) == 1
        assert state["attempt"] == {"id": "synthetic-attempt", "phase": "waiting-browser"}
    finally:
        bridge.close()
        s.store.close()


def test_unreviewed_minimal_roster_is_rejected_before_profile_load(monkeypatch, tmp_path):
    rows = reviewed_rows() + [{"id": "future-unsafe-row", "name": "untrusted"}]
    monkeypatch.setattr("ai_workbench.e_chatter.harness_archive.read_file", lambda *_: yaml.safe_dump([{"insert": rows}]))
    with pytest.raises(ChatterError, match="契约"):
        deepseek.qualified_minimal_rows(tmp_path / "DeepSeek Harness.exe")


def test_reviewed_native_roster_is_accepted(monkeypatch, tmp_path):
    rows = reviewed_rows(native=True)
    monkeypatch.setattr("ai_workbench.e_chatter.harness_archive.read_file", lambda *_: yaml.safe_dump([{"insert": rows}]))
    assert {row["id"] for row in deepseek.qualified_minimal_rows(tmp_path / "DeepSeek Harness.exe")} == deepseek.NATIVE_ROWS


def test_renamed_enabled_package_is_rejected(monkeypatch, tmp_path):
    rows = reviewed_rows(native=True)
    next(row for row in rows if row["id"] == "sdk-app-startup")["name"] = "untrusted-package"
    monkeypatch.setattr("ai_workbench.e_chatter.harness_archive.read_file", lambda *_: yaml.safe_dump([{"insert": rows}]))
    with pytest.raises(ChatterError, match="契约"):
        deepseek.qualified_minimal_rows(tmp_path / "DeepSeek Harness.exe")


def test_022_profile_rejects_substituted_native_executor(monkeypatch, tmp_path):
    rows = reviewed_rows(native=True)
    next(row for row in rows if row["id"] == "tool-executor-native")["name"] = "untrusted-executor"
    monkeypatch.setattr("ai_workbench.e_chatter.harness_archive.read_file", lambda *_: yaml.safe_dump([{"insert": rows}]))
    with pytest.raises(ChatterError, match="契约"):
        deepseek.qualified_minimal_rows(tmp_path / "DeepSeek Harness.exe")


def test_duplicate_profile_row_is_rejected(monkeypatch, tmp_path):
    rows = reviewed_rows() + [{"id": "tool-fs", "name": "@deepseek-ai/dsh-tool-fs"}]
    monkeypatch.setattr("ai_workbench.e_chatter.harness_archive.read_file", lambda *_: yaml.safe_dump([{"insert": rows}]))
    with pytest.raises(ChatterError, match="契约"):
        deepseek.qualified_minimal_rows(tmp_path / "DeepSeek Harness.exe")


def test_021_profile_remains_qualified_without_native_executor(monkeypatch, tmp_path):
    rows = reviewed_rows()
    monkeypatch.setattr("ai_workbench.e_chatter.harness_archive.read_file", lambda *_: yaml.safe_dump([{"insert": rows}]))
    assert {row["id"] for row in deepseek.qualified_minimal_rows(tmp_path / "DeepSeek Harness.exe")} == deepseek.BASE_ROWS


def test_agy_default_is_not_active_and_can_be_selected(tmp_path):
    s = Service(tmp_path / "data")
    try:
        assert s.store.setting("agent") == "codex"
        session = s.session()
        s.models(session["id"], "agy", "a")
        s.select_agent("agy")
        hub = Providers(s, {"codex": Controlled, "deepseek": Controlled, "agy": Controlled})
        assert hub.bind(session["id"]) == {"agent": "agy", "model": "a", "effort": None}
    finally:
        s.store.close()


def test_agy_account_parses_status_and_models(monkeypatch, tmp_path):
    from types import SimpleNamespace
    from ai_workbench.e_chatter.agy import Agy

    fake_cli = tmp_path / "agy.exe"
    fake_cli.write_text("stub", encoding="utf-8")

    import subprocess
    def fake_run(cmd, **kwargs):
        if cmd[1:] == ["login", "--status"]:
            return SimpleNamespace(returncode=0, stdout="Signed in", stderr="")
        if cmd[1:] == ["models"]:
            return SimpleNamespace(returncode=0, stdout="gemini-4-neon-medium\tGemini Neon (Medium)\ngemini-4-hydrogen-low\tGemini Hydrogen (Low)\n", stderr="")
        raise AssertionError(cmd)

    monkeypatch.setattr("ai_workbench.e_chatter.agy.subprocess.run", fake_run)
    account = Agy(tmp_path, str(fake_cli)).account()
    assert account["connected"] is True
    assert [m["id"] for m in account["models"]] == ["gemini-4-neon-medium", "gemini-4-hydrogen-low"]
    assert account["models"][0]["default"] is True

    def unavailable(cmd, **kwargs):
        if cmd[1:] == ["models"]:
            raise subprocess.TimeoutExpired(cmd, 25)
        return fake_run(cmd, **kwargs)

    monkeypatch.setattr("ai_workbench.e_chatter.agy.subprocess.run", unavailable)
    timeout_account = Agy(tmp_path, str(fake_cli)).account()
    assert not timeout_account["connected"] and "超时" in timeout_account["label"]

    attempts = {"models": 0}
    def flaky_models(cmd, **kwargs):
        if cmd[1:] == ["models"]:
            attempts["models"] += 1
            if attempts["models"] == 1:
                return SimpleNamespace(returncode=1, stdout="", stderr="Error: timed out waiting for available models\n")
        return fake_run(cmd, **kwargs)

    monkeypatch.setattr("ai_workbench.e_chatter.agy.subprocess.run", flaky_models)
    recovered = Agy(tmp_path, str(fake_cli)).account()
    assert recovered["connected"] is True and attempts["models"] == 2
    assert "2 个可用模型" in recovered["label"]


def test_agy_generate_streams_cleans_conversation_and_rejects_tool_calls(monkeypatch, tmp_path):
    import io
    from ai_workbench.e_chatter.agy import Agy

    fake_cli = tmp_path / "agy.exe"
    fake_cli.write_text("stub", encoding="utf-8")
    cleaned = []
    monkeypatch.setattr("ai_workbench.e_chatter.agy._clean_conversation", lambda exe, cid: cleaned.append(cid))

    def make_popen(lines):
        class FakeProc:
            def __init__(self, *args, **kwargs):
                self.pid = 99999
                self.stdin = io.StringIO()
                self.stdout = io.StringIO("\n".join(json.dumps(item) for item in lines) + "\n")
                self.stderr = io.StringIO("")
                self._done = False

            def poll(self):
                return 0 if self._done else None

            def wait(self, timeout=None):
                self._done = True
                return 0

            def kill(self):
                self._done = True
        return FakeProc

    success_events = [
        {"event": "init", "conversation_id": "conv-ok", "init": {"model": "gemini-4-hydrogen-low"}},
        {"event": "step_update", "step_update": {"conversation_id": "conv-ok", "step_type": "agent_response", "text_delta": '{"reply":"你好"}'}},
        {"event": "result", "result": {"conversation_id": "conv-ok", "status": "SUCCESS", "structured_output": {"reply": "你好", "status": "completed", "files": [], "diagnosis": "", "handoff": "", "build_intake": ""}}},
    ]
    monkeypatch.setattr("ai_workbench.e_chatter.agy.subprocess.Popen", make_popen(success_events))
    emitted = []
    request = {"execution": {"model": "gemini-4-hydrogen-low"}, "payload": {"role": "chat", "text": "hi"}}
    result = Agy(tmp_path, str(fake_cli)).generate(request, threading.Event(), emitted.append)
    assert result["reply"] == "你好"
    assert request["execution"]["actual_model"] == "gemini-4-hydrogen-low"
    assert request["execution"]["conversation_id"] == "conv-ok"
    assert emitted[-1] == "你好"
    assert cleaned == ["conv-ok"]

    monkeypatch.setattr("ai_workbench.e_chatter.agy.subprocess.Popen", make_popen([]))
    with pytest.raises(ChatterError, match="退出码 0"):
        Agy(tmp_path, str(fake_cli)).generate(request, threading.Event(), emitted.append)

    tool_events = [
        {"event": "init", "conversation_id": "conv-tool", "init": {"model": "gemini-4-hydrogen-low"}},
        {"event": "step_update", "step_update": {"conversation_id": "conv-tool", "step_type": "tool", "tool_name": "read_file"}},
    ]
    monkeypatch.setattr("ai_workbench.e_chatter.agy.subprocess.Popen", make_popen(tool_events))
    tool_request = {"execution": {"model": "gemini-4-hydrogen-low"}, "payload": {"role": "chat", "text": "hi"}}
    with pytest.raises(ChatterError, match="工具"):
        Agy(tmp_path, str(fake_cli)).generate(tool_request, threading.Event(), lambda _: None)
    assert tool_request["execution"]["conversation_id"] == "conv-tool"
    assert cleaned == ["conv-ok", "conv-tool"]

@pytest.mark.parametrize("method", ["chat.send", "doctor.start", "engineering.start"])
def test_agy_saved_disclosure_and_client_flags_cannot_approve_send(method, tmp_path):
    from ai_workbench.e_chatter.app import Bridge
    service = Service(tmp_path / "data")
    try:
        sid = service.session()["id"]
        service.select_agent("agy")
        service.authorize_provider(sid, "agy")
        bridge = Bridge(service)
        with pytest.raises(ChatterError, match="尚未确认"):
            bridge.execute(method, {"session_id": sid, "text": "private", "agy_approved": True})
        assert not service.store.rows("tasks")
    finally:
        service.store.close()
