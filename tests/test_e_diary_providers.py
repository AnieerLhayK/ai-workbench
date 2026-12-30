import threading

import pytest

from ai_workbench.e_diary.providers import Providers, DeepSeekAdapter, AgyAdapter
from ai_workbench.e_diary.library import DiaryError


def test_provider_is_selected_per_request_without_fallback(tmp_path):
    calls = []

    class Provider:
        def __init__(self, name):
            self.name = name

        def generate(self, prompt, directory, cancelled, progress):
            calls.append((self.name, prompt))
            if self.name == "deepseek":
                raise DiaryError("offline")
            return {"title": "title", "body": "body", "files": []}

    config = {"provider": "codex"}
    providers = Providers(config, {name: Provider(name) for name in ("codex", "deepseek")})
    selected = providers.snapshot()
    assert providers.generate("private evidence", tmp_path, threading.Event(), lambda _: None)["body"] == "body"
    config["provider"] = "deepseek"
    assert selected.generate("second evidence", tmp_path, threading.Event(), lambda _: None)["body"] == "body"
    with pytest.raises(DiaryError, match="offline"):
        providers.generate("private evidence", tmp_path, threading.Event(), lambda _: None)
    assert calls == [("codex", "private evidence"), ("codex", "second evidence"), ("deepseek", "private evidence")]


def test_deepseek_uses_diary_schema_and_propagates_cancellation(tmp_path):
    class Harness:
        def account(self, cancelled=None):
            cancelled.set()
            return {"connected": True, "models": [{"id": "model-one"}]}

        def generate(self, request, cancelled, emit):
            assert request["payload"]["user"] == "private evidence"
            assert request["execution"]["model"] == "model-one"
            assert cancelled.is_set()
            raise DiaryError("cancelled")

        def close(self):
            pass

    cancelled = threading.Event()
    adapter = DeepSeekAdapter({"data_root": str(tmp_path)}, harness_factory=lambda **_: Harness())
    with pytest.raises(DiaryError, match="cancelled"):
        adapter.generate("private evidence", tmp_path, cancelled, lambda _: None)


def test_settings_persist_explicit_provider(qt_app, tmp_path):
    from ai_workbench.e_diary.pages import Preferences
    from ai_workbench.e_diary.settings import Settings
    config = {"codex_cli": str(tmp_path / "codex.exe"), "staging_root": str(tmp_path)}
    settings = Settings(tmp_path, config)
    page = Preferences(settings, config, lambda _: None)
    page.provider.setCurrentIndex(page.provider.findData("deepseek"))
    page.save()
    assert settings.data["runtime"]["provider"] == "deepseek"
    assert config["provider"] == "deepseek"


def test_deepseek_authentication_uses_configured_harness(tmp_path):
    calls = []

    class Harness:
        def authenticate(self, action, **values):
            calls.append((action, values))
            return {"pending": False}

        def close(self):
            calls.append(("close", {}))

    adapter = DeepSeekAdapter({"data_root": str(tmp_path), "deepseek_auth": "api_key"},
                              harness_factory=lambda **_: Harness())
    adapter.authenticate("save_key", key="synthetic")
    assert calls == [("save_key", {"key": "synthetic"}), ("close", {})]


def test_login_without_pending_attempt_is_not_success_unless_connected(tmp_path):
    class Harness:
        def authenticate(self, action, **values):
            return {"pending": False}

        def account(self):
            return {"connected": False}

        def close(self):
            pass

    adapter = DeepSeekAdapter({"data_root": str(tmp_path)}, harness_factory=lambda **_: Harness())
    with pytest.raises(DiaryError, match="登录未完成"):
        adapter.authenticate("login")


def test_agy_adapter_generates_and_propagates_cancellation(tmp_path):
    class Harness:
        def account(self, cancelled=None):
            return {"connected": True, "models": [{"id": "gemini-4-hydrogen-low", "efforts": []}]}

        def generate(self, request, cancelled, emit):
            assert request["payload"]["user"] == "private diary evidence"
            assert request["execution"]["model"] == "gemini-4-hydrogen-low"
            return {"title": "ok", "body": "summary", "files": []}

        def close(self):
            pass

    adapter = AgyAdapter({"data_root": str(tmp_path), "agy_model": "gemini-4-hydrogen-low"}, harness_factory=lambda **_: Harness())
    result = adapter.generate("private diary evidence", tmp_path, threading.Event(), lambda _: None)
    assert result["body"] == "summary"

    cancelled = threading.Event()
    cancelled.set()
    with pytest.raises(DiaryError, match="取消"):
        adapter.generate("private diary evidence", tmp_path, cancelled, lambda _: None)


def test_settings_default_remains_codex_and_allows_agy(qt_app, tmp_path):
    from ai_workbench.e_diary.pages import Preferences
    from ai_workbench.e_diary.settings import Settings
    config = {"codex_cli": str(tmp_path / "codex.exe"), "staging_root": str(tmp_path)}
    settings = Settings(tmp_path, config)
    page = Preferences(settings, config, lambda _: None)
    assert page.provider.currentData() == "codex"
    page.provider.setCurrentIndex(page.provider.findData("agy"))
    page.save()
    assert settings.data["runtime"]["provider"] == "agy"
    assert config["provider"] == "agy"


def test_agy_diary_decline_prevents_collection_and_retry_requires_new_consent(qt_app, monkeypatch):
    from types import SimpleNamespace
    from ai_workbench.e_diary.jobs import GenerationJobs
    from ai_workbench.e_diary.cycles import Cycles
    from ai_workbench.e_chatter import agy
    attempts = []
    monkeypatch.setattr(agy, "confirm_submission", lambda material: attempts.append(material) or False)
    jobs = GenerationJobs(None, None, SimpleNamespace(records={}), None, None, Cycles(None), {"provider": "agy"})
    for _ in range(2):
        with pytest.raises(DiaryError, match="已取消"):
            jobs.submit({"kind": "work", "start": "2026-01-01", "end": "2026-01-02"})
        assert not jobs.state["pending"]
    assert len(attempts) == 2


def test_agy_adapter_attaches_conversation_id_on_success_and_error(tmp_path):
    from ai_workbench.e_chatter.files import ChatterError

    class Harness:
        def __init__(self, mode="ok"):
            self.mode = mode

        def account(self, cancelled=None):
            return {"connected": True, "models": [{"id": "gemini-4-hydrogen-low", "efforts": []}]}

        def generate(self, request, cancelled, emit):
            if self.mode == "ok":
                request["execution"]["conversation_id"] = "conv-ok"
                request["execution"]["conversation_ids"] = ["conv-init", "conv-ok"]
                return {"title": "ok", "body": "summary", "files": []}
            if self.mode == "chatter":
                request["execution"]["conversation_id"] = "conv-err"
                raise ChatterError("tool blocked")
            request["execution"]["conversation_id"] = "conv-unexpected"
            raise RuntimeError("boom")

        def close(self):
            pass

    adapter_ok = AgyAdapter({"data_root": str(tmp_path), "agy_model": "gemini-4-hydrogen-low"}, harness_factory=lambda **_: Harness("ok"))
    assert adapter_ok.generate("evidence", tmp_path, threading.Event(), lambda _: None)["agy_conversation_ids"] == ["conv-init", "conv-ok"]

    adapter_err = AgyAdapter({"data_root": str(tmp_path), "agy_model": "gemini-4-hydrogen-low"}, harness_factory=lambda **_: Harness("chatter"))
    with pytest.raises(DiaryError, match="tool blocked") as caught:
        adapter_err.generate("evidence", tmp_path, threading.Event(), lambda _: None)
    assert caught.value.agy_conversation_ids == ["conv-err"]

    adapter_boom = AgyAdapter({"data_root": str(tmp_path), "agy_model": "gemini-4-hydrogen-low"}, harness_factory=lambda **_: Harness("boom"))
    with pytest.raises(RuntimeError, match="boom") as boom:
        adapter_boom.generate("evidence", tmp_path, threading.Event(), lambda _: None)
    assert boom.value.agy_conversation_ids == ["conv-unexpected"]


def test_settings_persists_read_agy_and_roots_and_rejects_relative_root(qt_app, tmp_path):
    from ai_workbench.e_diary.pages import Preferences
    from ai_workbench.e_diary.settings import Settings
    config = {"codex_cli": str(tmp_path / "codex.exe"), "staging_root": str(tmp_path)}
    settings = Settings(tmp_path, config)
    page = Preferences(settings, config, lambda _: None)
    assert page.read_agy.isChecked() is False
    page.read_agy.setChecked(True)
    page.agy_data_roots.setPlainText("relative/path")
    page.save()
    assert "绝对路径" in page.message.text()
    assert settings.data.get("runtime", {}).get("read_agy") is not True

    valid_root = str(tmp_path / "agy-home")
    page.agy_data_roots.setPlainText(f"\n{valid_root}\n")
    page.save()
    assert settings.data["runtime"]["read_agy"] is True
    assert settings.data["runtime"]["agy_data_roots"] == [valid_root]
    assert config["read_agy"] is True
    assert config["agy_data_roots"] == [valid_root]


def test_provider_switch_expands_section_and_refreshes_with_busy_state(qt_app, tmp_path, monkeypatch):
    from ai_workbench.e_diary.pages import Preferences
    from ai_workbench.e_diary.settings import Settings
    config = {"codex_cli": str(tmp_path / "codex.exe"), "staging_root": str(tmp_path), "provider": "agy"}
    settings = Settings(tmp_path, config)
    page = Preferences(settings, config, lambda _: None)
    assert page.section_buttons["agy"].isChecked() is True
    assert page.section_buttons["deepseek"].isChecked() is False

    refreshed = []
    monkeypatch.setattr(page, "refresh_capabilities", lambda name: refreshed.append(name))
    page.provider.setCurrentIndex(page.provider.findData("codex"))
    assert page.section_buttons["codex"].isChecked() is True
    assert page.section_buttons["agy"].isChecked() is False
    assert refreshed == ["codex"]

    # Already-loaded provider should not auto-refresh on switch or unrelated save.
    page.capabilities["agy"] = {"connected": True, "models": [{"id": "m1", "name": "M1", "efforts": []}]}
    page.provider.setCurrentIndex(page.provider.findData("agy"))
    assert page.section_buttons["agy"].isChecked() is True
    assert refreshed == ["codex"]
    page.save()
    assert refreshed == ["codex"]

    # Real busy-state transitions on refresh button and status label.
    monkeypatch.undo()
    page.refresh_buttons["agy"].setEnabled(True)
    page.set_capabilities("agy", {"_epoch": page.refresh_epoch["agy"], "connected": False, "label": "已登录，但拉取模型列表超时，请点击刷新重试", "models": []})
    assert page.refresh_buttons["agy"].isEnabled() is True
    assert page.refresh_buttons["agy"].text() == "刷新可用模型与状态"
    assert "超时" in page.agy_status.text()
