"""Interface-level reliability tests with real text files and controlled generation."""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import threading
import time
import zipfile

import pytest
from PySide6.QtCore import QDate, Qt
from PySide6.QtTest import QTest

from ai_workbench.e_diary.app import create_window
from ai_workbench.e_diary.library import DiaryLibrary, DiaryError, Conflict, load_json
from ai_workbench.e_diary.settings import Settings, StyleResources, style_resources
from ai_workbench.e_diary.cycles import Cycles
from ai_workbench.e_diary.sources import Sources, in_period
from ai_workbench.e_diary.reports import Reports, chart_for
from ai_workbench.e_diary.jobs import GenerationJobs


def test_deepseek_generation_uses_selected_supported_model_and_effort(tmp_path):
    from ai_workbench.e_diary.providers import DeepSeekAdapter
    class Harness:
        def __init__(self, **kwargs): pass
        def account(self, **kwargs):
            return {"connected": True, "models": [{"id": "m1", "efforts": [{"id": "high"}]}]}
        def generate(self, request, *args): return request["execution"]
        def close(self): pass
    config = {"data_root": str(tmp_path), "deepseek_model": "m1", "deepseek_effort": "high"}
    adapter = DeepSeekAdapter(config, Harness)
    assert adapter.generate("x", tmp_path, threading.Event(), lambda _: None) == {"model": "m1", "effort": "high"}
    config["deepseek_model"] = "missing"
    with pytest.raises(DiaryError, match="模型"):
        adapter.generate("x", tmp_path, threading.Event(), lambda _: None)
    config.update(deepseek_model="m1", deepseek_effort="unsupported")
    with pytest.raises(DiaryError, match="推理强度"):
        adapter.generate("x", tmp_path, threading.Event(), lambda _: None)


def test_preferences_group_agents_and_model_efforts(qt_app):
    from ai_workbench.e_diary.pages import Preferences
    page = Preferences(Settings(), {"demo": True}, lambda _: None)
    assert [page.category_list.item(i).text() for i in range(page.category_list.count())] == ["Agent", "路径", "写作", "外观"]
    page.set_capabilities("deepseek", {"connected": True, "models": [
        {"id": "m", "name": "模型", "efforts": [{"id": "high", "name": "高"}]}]})
    page.model_choices["deepseek"].setCurrentIndex(page.model_choices["deepseek"].findData("m"))
    assert page.model_choices["deepseek"].currentData() == "m"
    assert page.effort_choices["deepseek"].findData("high") >= 0
    page.set_capabilities("deepseek", {"connected": True, "models": [
        {"id": "m", "name": "模型", "efforts": [{"id": "high", "name": "高"}]}]})
    assert page.model_choices["deepseek"].currentData() == "m"
    assert "凭据已保存" in page.auth_status.text()
    page.category_list.setCurrentRow(1)
    assert page.categories.currentIndex() == 1
    page.category_list.setCurrentRow(0)
    from PySide6.QtWidgets import QPushButton
    codex_header = next(button for button in page.findChildren(QPushButton) if button.objectName() == "settingsSection" and "Codex" in button.text())
    assert codex_header.isChecked()
    codex_header.click()
    assert not codex_header.isChecked()
    page.provider.setCurrentIndex(page.provider.findData("deepseek"))
    header = next(button for button in page.findChildren(QPushButton) if "DeepSeek Harness" in button.text())
    assert header.isChecked()
    header.click()
    assert not header.isChecked()
    page.close()


def test_model_refresh_keeps_explicit_default_effort_and_ignores_old_status(qt_app):
    from ai_workbench.e_diary.pages import Preferences
    page = Preferences(Settings(), {"demo": True, "deepseek_model": "m", "deepseek_effort": "high"}, lambda _: None)
    value = {"connected": True, "models": [{"id": "m", "efforts": [{"id": "high"}]}]}
    page.set_capabilities("deepseek", value)
    page.effort_choices["deepseek"].setCurrentIndex(0)
    page.set_capabilities("deepseek", value)
    assert page.effort_choices["deepseek"].currentData() is None
    page.refresh_epoch["deepseek"] += 1
    page.set_capabilities("deepseek", {"_epoch": 0, "connected": False, "models": []})
    assert "凭据已保存" in page.auth_status.text()
    page.close()


def test_saved_effort_survives_initial_unconnected_status(qt_app):
    from ai_workbench.e_diary.pages import Preferences
    page = Preferences(Settings(), {"demo": True, "deepseek_model": "m", "deepseek_effort": "high"}, lambda _: None)
    page.set_capabilities("deepseek", {"connected": False, "models": []})
    page.set_capabilities("deepseek", {"connected": True, "models": [{"id": "m", "efforts": [{"id": "high"}]}]})
    assert page.effort_choices["deepseek"].currentData() == "high"
    page.close()


def test_deepseek_verification_requires_successful_model_response(tmp_path):
    from ai_workbench.e_diary.providers import DeepSeekAdapter
    class Harness:
        def __init__(self, **kwargs): pass
        def account(self, **kwargs):
            return {"connected": True, "models": [{"id": "m", "efforts": []}]}
        def generate(self, request, *args): return {"title": "验证", "body": "连接成功", "files": []}
        def close(self): pass
    adapter = DeepSeekAdapter({"data_root": str(tmp_path)}, Harness)
    assert adapter.verify(threading.Event()) is True
    class FailedHarness(Harness):
        def generate(self, request, *args):
            from ai_workbench.e_chatter.files import ChatterError
            raise ChatterError("认证失败")
    with pytest.raises(DiaryError, match="认证失败"):
        DeepSeekAdapter({"data_root": str(tmp_path)}, FailedHarness).verify(threading.Event())


def test_unavailable_saved_model_is_preserved_until_reselected(qt_app, tmp_path):
    from ai_workbench.e_diary.pages import Preferences
    config = {"demo": True, "codex_cli": str(tmp_path / "codex.exe"), "staging_root": str(tmp_path), "deepseek_model": "old"}
    settings = Settings()
    page = Preferences(settings, config, lambda _: None)
    page.provider.setCurrentIndex(page.provider.findData("deepseek"))
    page.set_capabilities("deepseek", {"connected": True, "models": [{"id": "new", "name": "New", "efforts": []}]})
    assert page.model_choices["deepseek"].currentData() == "old"
    page.save()
    assert "不可用" in page.message.text()
    assert config["deepseek_model"] == "old"
    page.model_choices["deepseek"].setCurrentIndex(page.model_choices["deepseek"].findData("new"))
    page.save()
    assert config["deepseek_model"] == "new"
    page.close()


def test_unconnected_provider_does_not_block_saving_auth_method(qt_app, tmp_path):
    from ai_workbench.e_diary.pages import Preferences
    config = {"demo": True, "codex_cli": str(tmp_path / "codex.exe"), "staging_root": str(tmp_path), "deepseek_model": "old"}
    page = Preferences(Settings(), config, lambda _: None)
    page.set_capabilities("deepseek", {"connected": False, "models": []})
    page.auth.setCurrentIndex(page.auth.findData("api_key"))
    page.save()
    assert config["deepseek_auth"] == "api_key"
    assert config["deepseek_model"] == "old"
    page.close()


def test_preferences_login_cancellation_and_failure_are_visible(qt_app, tmp_path, monkeypatch):
    from ai_workbench.e_diary.pages import Preferences
    started = threading.Event()
    class Adapter:
        def __init__(self, config): pass
        def authenticate(self, action, *, cancelled, **kwargs):
            started.set()
            cancelled.wait(2)
            raise DiaryError("登录已取消")
    monkeypatch.setattr("ai_workbench.e_diary.providers.DeepSeekAdapter", Adapter)
    page = Preferences(Settings(), {"data_root": str(tmp_path), "deepseek_auth": "account"}, lambda _: None)
    page.start_auth("login")
    assert started.wait(1)
    assert page.login_button.text() == "取消登录"
    assert not page.auth.isEnabled() and not page.save_button.isEnabled()
    page.auth_action()
    until(qt_app, lambda: not page.auth_busy)
    assert "登录已取消" in page.auth_status.text()
    page.close()


def test_capability_discovery_uses_and_cleans_staging(qt_app, tmp_path, monkeypatch, caplog):
    from ai_workbench.e_diary.providers import capabilities
    from ai_workbench.e_chatter import deepseek
    class Process:
        def poll(self): return None
    class Rpc:
        def __init__(self, command, directory, **kwargs):
            self.process = Process()
            assert Path(directory).is_relative_to(tmp_path / "staging")
        def request(self, method, *args, **kwargs):
            if method == "e-chatter/preflight":
                return {"tools": [], "guard": True, "runtime": "e-chatter-dsh-1"}
            return {"models": [], "connected": False, "has_key": False}
        def close(self): pass
    monkeypatch.setattr(deepseek, "installation", lambda _: tmp_path / "DeepSeek Harness.exe")
    monkeypatch.setattr(deepseek, "qualified_minimal_rows", lambda _: [])
    monkeypatch.setattr(deepseek, "qualified_account_package", lambda _: "@deepseek-ai/dsh-deepseek-account")
    monkeypatch.setattr(deepseek, "Rpc", Rpc)
    result = capabilities({"data_root": str(tmp_path / "data"), "staging_root": str(tmp_path / "staging")}, "deepseek")
    assert not result["connected"]
    assert list((tmp_path / "staging").iterdir()) == []
    assert not (tmp_path / "data/providers/deepseek/runs").exists()
    class FailedRpc(Rpc):
        def request(self, method, *args, **kwargs):
            raise RuntimeError("preflight failed")
    monkeypatch.setattr(deepseek, "Rpc", FailedRpc)
    with pytest.raises(RuntimeError, match="preflight failed"):
        capabilities({"data_root": str(tmp_path / "data"), "staging_root": str(tmp_path / "staging")}, "deepseek")
    assert list((tmp_path / "staging").iterdir()) == []
    class CloseFailure(Rpc):
        def close(self): raise OSError("controlled close failure")
    monkeypatch.setattr(deepseek, "Rpc", CloseFailure)
    assert not capabilities({"data_root": str(tmp_path / "data"), "staging_root": str(tmp_path / "staging")}, "deepseek")["connected"]
    assert list((tmp_path / "staging").iterdir()) == []
    assert "进程关闭失败" in caplog.text
    monkeypatch.setattr(deepseek, "Rpc", Rpc)
    def fail_cleanup(_self):
        raise PermissionError("controlled cleanup failure")
    monkeypatch.setattr(deepseek.tempfile.TemporaryDirectory, "cleanup", fail_cleanup)
    assert not capabilities({"data_root": str(tmp_path / "data"), "staging_root": str(tmp_path / "staging")}, "deepseek")["connected"]
    assert "清理失败" in caplog.text


def test_npm_codex_launch_keeps_json_rpc_stream_unbuffered(tmp_path, monkeypatch):
    from ai_workbench.e_diary.codex import argv
    script = tmp_path / "node_modules/@openai/codex/bin/codex.js"
    script.parent.mkdir(parents=True)
    script.write_text("// existing npm entry", encoding="utf-8")
    monkeypatch.setattr("ai_workbench.e_diary.codex.shutil.which", lambda _: "node.exe")
    command = argv(str(tmp_path / "codex.cmd"), "app-server", "--stdio")
    assert command == ["node.exe", str(script), "app-server", "--stdio"]


def fields(**values):
    return {"kind": "diary", "date": "2026-10-14", "title": "一天", "body": "散步后轻松了一些。", "tags": ["日常"], **values}


def test_library_dates_search_versions_external_conflict_and_trash(tmp_path):
    library = DiaryLibrary(tmp_path)
    first = library.save(fields())
    second = library.save(fields(title="同一天的第二篇", format=".txt"))
    assert first["id"] != second["id"]
    assert len(library.query(text="散步")) == 2
    updated = library.save(fields(date="2026-09-01", body="后来补记"), first["id"], first["hash"])
    assert updated["id"] == first["id"]
    assert updated["versions"] == []
    path = tmp_path / "entries" / "2026-09-01" / updated["file"]
    assert len(list(path.parent.glob("*.md"))) == 1
    assert (tmp_path / "entries" / "2026-10-14-2").exists()
    path.write_text("外部修改", encoding="utf-8")
    with pytest.raises(Conflict):
        library.save(fields(body="软件里的编辑"), first["id"], updated["hash"])
    assert path.read_text(encoding="utf-8") == "外部修改"
    reopened = DiaryLibrary(tmp_path)
    assert reopened.read(first["id"])["body"] == "外部修改"
    reopened.delete(first["id"])
    assert len(reopened.query()) == 1
    assert reopened.query(deleted=True)[0]["id"] == first["id"]
    reopened.restore(first["id"])
    assert len(reopened.query()) == 2
    reopened.delete(first["id"])
    with pytest.raises(DiaryError): reopened.purge(first["id"])
    reopened.purge(first["id"], confirmed=True)
    assert not reopened.query(deleted=True)



def test_diary_migration_preserves_current_and_ignores_summaries(tmp_path):
    import json
    entries = tmp_path / "entries"
    diary_id = "a" * 32
    directory = entries / diary_id
    directory.mkdir(parents=True)
    (directory / "current.md").write_text("current", encoding="utf-8")
    (directory / "older.md").write_text("old", encoding="utf-8")
    (directory / "record.json").write_text(json.dumps({"id": diary_id, "kind": "diary", "date": "2026-10-14", "title": "day", "tags": [], "file": "current.md", "format": ".md", "updated_at": "2026", "versions": [{"file": "older.md"}, {"file": "current.md"}]}), encoding="utf-8")
    library = DiaryLibrary(tmp_path)
    summary = library.save(fields(kind="personal"))
    current = library.read(diary_id)
    library.save(fields(body="edited"), diary_id, current["hash"])
    assert library.migrate_diary(diary_id) == 2
    assert library.migrate_diary(diary_id) == 0
    assert library.read(diary_id)["body"] == "edited"
    assert not (entries / "2026-10-14" / "older.md").exists()
    assert library.read(summary["id"])["versions"]
    assert DiaryLibrary(tmp_path).read(diary_id)["body"] == "edited"



@pytest.mark.parametrize("body", ["a\r\nb", "\ufeffa\n b", "\ufeff\ufeffa"])
def test_saved_diary_body_and_hash_match_reopen(tmp_path, body):
    library = DiaryLibrary(tmp_path)
    record = library.save(fields(body=body))
    reopened = DiaryLibrary(tmp_path).read(record["id"])
    assert record["body"] == reopened["body"]
    assert record["hash"] == reopened["hash"]
    assert library.save(fields(body="next"), record["id"], record["hash"])["body"] == "next"


@pytest.mark.parametrize("raw", ["20261124", "2026-W48-2"])
def test_diary_dates_are_normalized_before_storage(tmp_path, raw):
    library = DiaryLibrary(tmp_path)
    record = library.save(fields(date=raw))
    assert record["date"] == "2026-11-24"
    assert (tmp_path / "entries" / "2026-11-24").exists()
    assert DiaryLibrary(tmp_path).read(record["id"])["date"] == "2026-11-24"



@pytest.mark.parametrize("raw", ["20261124", "2026-W48-2"])
def test_legacy_noncanonical_diary_directory_remains_readable(tmp_path, raw):
    import json
    library = DiaryLibrary(tmp_path)
    record = library.save(fields(date="2026-11-24"))
    old_directory = tmp_path / "entries" / "2026-11-24"
    descriptor = old_directory / "record.json"
    data = json.loads(descriptor.read_text(encoding="utf-8"))
    data["date"] = raw
    descriptor.write_text(json.dumps(data), encoding="utf-8")
    old_directory.rename(tmp_path / "entries" / raw)
    reopened = DiaryLibrary(tmp_path)
    current = reopened.read(record["id"])
    assert current["date"] == "2026-11-24"
    reopened.save(fields(date="2026-11-24"), record["id"], current["hash"])
    assert (tmp_path / "entries" / "2026-11-24").exists()


def test_legacy_pending_raw_digest_can_recover(tmp_path, monkeypatch):
    import hashlib
    import json
    import ai_workbench.e_diary.library as module
    library = DiaryLibrary(tmp_path)
    real_write = module.atomic_text
    def fail(path, text):
        real_write(path, text)
        raise OSError("interrupted")
    monkeypatch.setattr(module, "atomic_text", fail)
    with pytest.raises(OSError):
        library.save(fields(body="draft"))
    monkeypatch.setattr(module, "atomic_text", real_write)
    directory = tmp_path / "entries" / "2026-10-14"
    pending = directory / ".save-pending.json"
    journal = json.loads(pending.read_text(encoding="utf-8"))
    raw = b"\xef\xbb\xbfdraft\r\ntext"
    (directory / journal["new_file"]).write_bytes(raw)
    journal["new_hash"] = hashlib.sha256(raw).hexdigest()
    pending.write_text(json.dumps(journal), encoding="utf-8")
    assert DiaryLibrary(tmp_path).query()[0]["body"] == "draft\ntext"


@pytest.mark.parametrize("body", ["a\r\nb", "\ufeffdraft"])
def test_interrupted_new_diary_recovers_normalized_text(tmp_path, monkeypatch, body):
    import ai_workbench.e_diary.library as module
    library = DiaryLibrary(tmp_path)
    real_write = module.atomic_text
    def fail(path, text):
        real_write(path, text)
        raise OSError("interrupted")
    monkeypatch.setattr(module, "atomic_text", fail)
    with pytest.raises(OSError):
        library.save(fields(body=body))
    monkeypatch.setattr(module, "atomic_text", real_write)
    assert len(DiaryLibrary(tmp_path).query()) == 1


def test_failed_descriptor_commit_keeps_previous_text(tmp_path, monkeypatch):
    import ai_workbench.e_diary.library as module
    library = DiaryLibrary(tmp_path)
    original = library.save(fields())
    def fail(*args): raise OSError("disk full")
    monkeypatch.setattr(module, "atomic_json", fail)
    with pytest.raises(OSError):
        library.save(fields(body="未保存"), original["id"], original["hash"])
    assert DiaryLibrary(tmp_path).read(original["id"])["body"] == original["body"]


def test_malformed_data_is_not_overwritten(tmp_path):
    library = DiaryLibrary(tmp_path)
    record = library.save(fields())
    path = tmp_path / "entries" / "2026-10-14" / "record.json"
    path.write_text("broken", encoding="utf-8")
    with pytest.raises(DiaryError): DiaryLibrary(tmp_path)
    assert path.read_text() == "broken"








def test_pending_new_diary_retry_keeps_stable_id(tmp_path, monkeypatch):
    import ai_workbench.e_diary.library as module
    library = DiaryLibrary(tmp_path)
    actual = module.atomic_json
    remaining = 2
    def fail_twice(path, value):
        nonlocal remaining
        if path.name == "record.json" and remaining:
            remaining -= 1
            raise OSError("temporary failure")
        return actual(path, value)
    monkeypatch.setattr(module, "atomic_json", fail_twice)
    draft_id = "a" * 32
    with pytest.raises(OSError):
        library.save(fields(body="first"), draft_id=draft_id)
    saved = library.save(fields(body="latest"), expected_hash=module.digest("first"), draft_id=draft_id)
    assert saved["id"] == draft_id and saved["body"] == "latest"
    assert len(DiaryLibrary(tmp_path).query()) == 1



def test_pending_draft_hash_uses_same_snapshot_for_hash_and_validation(tmp_path, monkeypatch):
    import ai_workbench.e_diary.library as module
    library = DiaryLibrary(tmp_path)
    real_write = module.atomic_text
    def interrupt(path, text):
        real_write(path, text)
        raise OSError("interrupted")
    monkeypatch.setattr(module, "atomic_text", interrupt)
    draft_id = "b" * 32
    with pytest.raises(OSError):
        library.save(fields(body="verified"), draft_id=draft_id)
    monkeypatch.setattr(module, "atomic_text", real_write)
    original_read = Path.read_text
    def changed_between_reads(path, *args, **kwargs):
        if path.suffix == ".md":
            return "unverified"
        return original_read(path, *args, **kwargs)
    monkeypatch.setattr(Path, "read_text", changed_between_reads)
    assert library.pending_draft_hash(draft_id) == module.digest("verified")


def test_new_diary_descriptor_retry_returns_committed_record(tmp_path, monkeypatch):
    import ai_workbench.e_diary.library as module
    library = DiaryLibrary(tmp_path)
    actual = module.atomic_json
    failed = False
    def fail_once(path, value):
        nonlocal failed
        if path.name == "record.json" and not failed:
            failed = True
            raise OSError("temporary failure")
        return actual(path, value)
    monkeypatch.setattr(module, "atomic_json", fail_once)
    saved = library.save(fields())
    assert saved["id"] and len(library.query()) == 1
    updated = library.save(fields(body="edited"), saved["id"], saved["hash"])
    assert updated["body"] == "edited" and len(library.query()) == 1


def test_interrupted_new_diary_is_recovered_on_restart(tmp_path, monkeypatch):
    import ai_workbench.e_diary.library as module
    library = DiaryLibrary(tmp_path)
    real_write = module.atomic_text
    def fail(path, body):
        real_write(path, body)
        raise OSError("interrupted")
    monkeypatch.setattr(module, "atomic_text", fail)
    with pytest.raises(OSError):
        library.save(fields())
    monkeypatch.setattr(module, "atomic_text", real_write)
    recovered = DiaryLibrary(tmp_path).query()
    assert len(recovered) == 1 and recovered[0]["body"] == fields()["body"]
    assert not (tmp_path / "entries" / "2026-10-14" / ".save-pending.json").exists()


@pytest.mark.parametrize("write_body", [False, True])
def test_diary_uncommitted_save_recovers_original(tmp_path, monkeypatch, write_body):
    import ai_workbench.e_diary.library as module
    library = DiaryLibrary(tmp_path)
    original = library.save(fields())
    real_write = module.atomic_text
    def fail(path, body):
        if write_body:
            real_write(path, body)
        raise OSError("injected interruption")
    monkeypatch.setattr(module, "atomic_text", fail)
    with pytest.raises(OSError):
        library.save(fields(date="2026-10-16", body="new"), original["id"], original["hash"])
    monkeypatch.setattr(module, "atomic_text", real_write)
    reopened = DiaryLibrary(tmp_path)
    assert reopened.read(original["id"])["body"] == original["body"]
    directory = tmp_path / "entries" / "2026-10-14"
    assert len(list(directory.glob("*.md"))) == 1
    assert not (directory / ".save-pending.json").exists()


@pytest.mark.parametrize("failure", ["old_unlink", "rename", "journal_unlink"])
def test_diary_committed_save_recovers_cleanup_failure(tmp_path, monkeypatch, failure):
    library = DiaryLibrary(tmp_path)
    original = library.save(fields())
    previous = original["file"]
    old_unlink, old_rename = Path.unlink, Path.rename
    tripped = False
    def unlink(path, *args, **kwargs):
        nonlocal tripped
        if not tripped and ((failure == "old_unlink" and path.name == previous) or
                            (failure == "journal_unlink" and path.name == ".save-pending.json")):
            tripped = True
            raise OSError("injected cleanup failure")
        return old_unlink(path, *args, **kwargs)
    def rename(path, target):
        nonlocal tripped
        if not tripped and failure == "rename":
            tripped = True
            raise OSError("injected rename failure")
        return old_rename(path, target)
    monkeypatch.setattr(Path, "unlink", unlink)
    monkeypatch.setattr(Path, "rename", rename)
    saved = library.save(fields(date="2026-10-16", body="new"), original["id"], original["hash"])
    assert tripped and saved["body"] == "new"
    assert library.read(original["id"])["body"] == "new"
    monkeypatch.setattr(Path, "unlink", old_unlink)
    monkeypatch.setattr(Path, "rename", old_rename)
    reopened = DiaryLibrary(tmp_path)
    assert reopened.read(original["id"])["body"] == "new"
    directory = tmp_path / "entries" / "2026-10-16"
    assert len(list(directory.glob("*.md"))) == 1
    assert not (directory / ".save-pending.json").exists()
    assert DiaryLibrary(tmp_path).read(original["id"])["body"] == "new"




def test_recovery_preserves_external_edit_of_committed_body(tmp_path, monkeypatch):
    library = DiaryLibrary(tmp_path)
    original = library.save(fields())
    real_unlink = Path.unlink
    def fail(path, *args, **kwargs):
        if path.name == original["file"]:
            raise OSError("cleanup blocked")
        return real_unlink(path, *args, **kwargs)
    monkeypatch.setattr(Path, "unlink", fail)
    saved = library.save(fields(body="new"), original["id"], original["hash"])
    path = tmp_path / "entries" / "2026-10-14" / saved["file"]
    path.write_text("external", encoding="utf-8")
    monkeypatch.setattr(Path, "unlink", real_unlink)
    assert DiaryLibrary(tmp_path).read(original["id"])["body"] == "external"


def test_refresh_error_after_recovering_other_record_keeps_it_readable(tmp_path, monkeypatch):
    library = DiaryLibrary(tmp_path)
    first = library.save(fields())
    second = library.save(fields(date="2026-10-15"))
    real_rename = Path.rename
    def fail_rename(path, target):
        raise OSError("interrupted rename")
    monkeypatch.setattr(Path, "rename", fail_rename)
    saved = library.save(fields(date="2026-10-16", body="new"), first["id"], first["hash"])
    monkeypatch.setattr(Path, "rename", real_rename)
    (tmp_path / "entries" / "2026-10-15" / "record.json").write_text("broken", encoding="utf-8")
    with pytest.raises(DiaryError):
        library.refresh()
    assert library.read(first["id"])["body"] == saved["body"]
    assert library.read(second["id"])["body"] == second["body"]


def test_failed_refresh_preserves_existing_directory_mapping(tmp_path):
    library = DiaryLibrary(tmp_path)
    first = library.save(fields())
    second = library.save(fields(date="2026-10-15"))
    broken = tmp_path / "entries" / "2026-10-15" / "record.json"
    broken.write_text("broken", encoding="utf-8")
    with pytest.raises(DiaryError):
        library.refresh()
    assert library.read(first["id"])["body"] == first["body"]
    assert library.read(second["id"])["body"] == second["body"]


def test_live_style_reloads_and_missing_resources_fail(tmp_path):
    prose = tmp_path / "prose.md"
    prose.write_text("直接写", encoding="utf-8")
    config = {"prose_path": str(prose)}
    before, hashes = style_resources(config)
    prose.write_text("改成更具体的语言", encoding="utf-8")
    after, new_hashes = style_resources(config)
    assert before != after and hashes != new_hashes
    with pytest.raises(DiaryError): style_resources(config, True)


def test_settings_merge_latest_external_document(tmp_path):
    settings = Settings(tmp_path)
    settings.update()
    path = tmp_path / "settings.json"
    document = json.loads(path.read_text(encoding="utf-8"))
    document["another_consumer"] = {"keep": True}
    path.write_text(json.dumps(document), encoding="utf-8")
    settings.update(theme="dark")
    assert json.loads(path.read_text(encoding="utf-8"))["another_consumer"] == {"keep": True}


def style_source(tmp_path):
    source = tmp_path / "source"
    (source / "references").mkdir(parents=True)
    (source / "prompts").mkdir()
    (source / "SKILL.md").write_text("original name\n`references/voice.md`", encoding="utf-8")
    (source / "references/voice.md").write_text("voice\n`prompts/write.md`", encoding="utf-8")
    (source / "prompts/write.md").write_text("write", encoding="utf-8")
    (source / "private-corpus.txt").write_text("not a resource", encoding="utf-8")
    return source


def test_style_mirror_is_explicit_independent_complete_and_warns_on_change(tmp_path):
    source = style_source(tmp_path)
    config = {"data_root": str(tmp_path / "data"), "zf_root": str(source)}
    resources = StyleResources(config)
    assert not resources.status()["available"]
    with pytest.raises(DiaryError, match="尚未同步"):
        style_resources(config, True)
    first = resources.sync()
    assert set(resources.load()) == {"SKILL.md", "references/voice.md", "prompts/write.md"}
    before = style_resources(config, True)
    (source / "references/voice.md").write_text("new voice", encoding="utf-8")
    assert style_resources(config, True) == before
    second = resources.sync()
    assert second["version"] != first["version"]
    assert resources.load()["references/voice.md"] == "new voice"
    source.rename(tmp_path / "source-unavailable")
    assert resources.status()["available"]
    with pytest.raises(DiaryError): resources.sync()
    assert resources.status()["version"] == second["version"]
    (resources.root / second["version"] / "SKILL.md").write_text("edited", encoding="utf-8")
    warnings = []
    assert resources.load(warnings)["SKILL.md"] == "edited"
    assert "镜像已修改" in warnings[0]
    assert resources.status()["available"]
    assert "镜像已修改" in resources.status()["message"]
    warnings = []
    style_resources(config, True, warnings)
    assert "镜像已修改" in warnings[0]


def test_style_sync_explicit_shared_references(tmp_path):
    source = style_source(tmp_path)
    shared = tmp_path / "common"
    shared.mkdir()
    (shared / "voice.md").write_text("shared voice", encoding="utf-8")
    (source / "SKILL.md").write_text("[voice](../common/voice.md)", encoding="utf-8")
    config = {"data_root": str(tmp_path / "data"), "zf_root": str(source)}
    with pytest.raises(DiaryError, match="超出"):
        StyleResources(config).sync()
    config["style_shared_roots"] = [str(shared)]
    resources = StyleResources(config)
    resources.sync()
    assert resources.load()["shared/0/voice.md"] == "shared voice"


def test_failed_style_pointer_commit_keeps_last_snapshot(tmp_path, monkeypatch):
    source = style_source(tmp_path)
    resources = StyleResources({"data_root": str(tmp_path / "data"), "zf_root": str(source)})
    before = resources.sync()
    (source / "SKILL.md").write_text("changed", encoding="utf-8")
    def fail(*args): raise OSError("disk full")
    monkeypatch.setattr("ai_workbench.e_diary.settings.atomic_json", fail)
    with pytest.raises(OSError): resources.sync()
    assert resources.status()["version"] == before["version"]
    assert resources.load()["SKILL.md"].startswith("original name")


def test_style_reference_escape_and_missing_dependency_preserve_old(tmp_path):
    source = style_source(tmp_path)
    resources = StyleResources({"data_root": str(tmp_path / "data"), "zf_root": str(source)})
    before = resources.sync()
    for reference in ("references/missing.md", "references/../../outside.md"):
        (source / "SKILL.md").write_text(reference, encoding="utf-8")
        with pytest.raises(DiaryError): resources.sync()
        assert resources.status()["version"] == before["version"]


def test_style_relative_reference_closure_and_rooted_manifest_rejection(tmp_path):
    source = style_source(tmp_path)
    (source / "references/voice.md").write_text('`rhythm.md`\n[rhythm](rhythm.md "Rhythm")', encoding="utf-8")
    (source / "references/rhythm.md").write_text("[recipe][r]\n\n[r]: ../prompts/write.md", encoding="utf-8")
    resources = StyleResources({"data_root": str(tmp_path / "data"), "zf_root": str(source)})
    current = resources.sync()
    assert resources.load()["references/rhythm.md"].startswith("[recipe]")
    current["files"]["\\outside.md"] = "x"
    with pytest.raises(DiaryError, match="路径"):
        resources._read(current)
    (source / "SKILL.md").write_text("`references/private-corpus.md`", encoding="utf-8")
    (source / "references/private-corpus.md").write_text("private", encoding="utf-8")
    with pytest.raises(DiaryError, match="原始语料"):
        resources.sync()


def test_style_preferences_manual_sync_and_failure_status(tmp_path, qt_app):
    from ai_workbench.e_diary.pages import Preferences
    source = style_source(tmp_path)
    config = {"data_root": str(tmp_path / "data"), "zf_root": str(source)}
    settings = Settings(config["data_root"], config)
    page = Preferences(settings, config, lambda _: None)
    assert "尚未同步" in page.style_status.text()
    QTest.mouseClick(page.sync_style_button, Qt.LeftButton)
    assert "上次同步" in page.style_status.text()
    old = page.style.status()["version"]
    (source / "SKILL.md").write_text("references/missing.md", encoding="utf-8")
    QTest.mouseClick(page.sync_style_button, Qt.LeftButton)
    assert "同步失败" in page.message.text()
    assert page.style.status()["version"] == old
    page.close()


def directory_fixture(tmp_path):
    root = tmp_path / "laboratory"
    root.mkdir()
    (root / "notes.md").write_text("之前的实验背景", encoding="utf-8")
    settings = Settings(tmp_path / "data")
    library = DiaryLibrary(tmp_path / "data")
    sources = Sources(settings, library, {"read_codex": False})
    sources.register([{"id": "lab", "path": str(root), "enabled": True, "type": "directory"}])
    request = {"kind": "work", "start": "2026-10-01T00:00:00+08:00", "end": "2026-10-15T00:00:00+08:00"}
    return root, settings, library, sources, request


def test_directory_registration_changes_comparison_and_durable_coverage(tmp_path):
    root, settings, library, sources, request = directory_fixture(tmp_path)
    collect = lambda: sources.collect(request, threading.Event(), lambda _: None)
    initial = collect()
    assert initial["documents"][0]["evidence_role"] == "historical_background"
    assert not initial["directory_versions"]["lab"]["files"]
    (root / "notes.md").write_text("补充的早期实验结果", encoding="utf-8")
    changed = collect()
    assert changed["documents"][0]["evidence_role"] == "delayed_evidence"
    sources.acknowledge(changed, {**request, "comparison": True})
    assert collect()["directory_versions"]["lab"]["files"]
    sources.acknowledge(changed, request)
    assert not collect()["directory_versions"]["lab"]["files"]
    reopened = Sources(Settings(library.root), library, {"read_codex": False})
    assert not reopened.collect(request, threading.Event(), lambda _: None)["directory_versions"]["lab"]["files"]
    sources.register([{k: v for k, v in settings.data["sources"][0].items() if k in ("id", "path", "type", "enabled")}])
    assert not collect()["directory_versions"]["lab"]["files"]


def test_pptx_directory_text_and_corrupt_or_entity_xml_are_bounded(tmp_path):
    root, settings, library, sources, request = directory_fixture(tmp_path)
    with zipfile.ZipFile(root / "slides.pptx", "w") as archive:
        archive.writestr("ppt/slides/slide1.xml", '<a:r xmlns:a="urn:a"><a:t>实验已经跑通</a:t></a:r>')
    data = sources.collect(request, threading.Event(), lambda _: None)
    assert any("实验已经跑通" in doc["body"] for doc in data["documents"])
    for encoding in ("utf-8", "utf-16", "utf-32"):
        with zipfile.ZipFile(root / "bad.pptx", "w") as archive:
            archive.writestr("ppt/slides/slide1.xml", '<!DOCTYPE t [<!ENTITY x "bad">]><t>&x;</t>'.encode(encoding))
        data = sources.collect(request, threading.Event(), lambda _: None)
        assert any("DTD" in warning for warning in data["warnings"])
        assert "bad.pptx" not in data["directory_versions"]["lab"]["files"]
    (root / "bad.pptx").write_bytes(b"not a zip")
    assert any("bad.pptx" in warning for warning in sources.collect(request, threading.Event(), lambda _: None)["warnings"])
    cancelled = threading.Event(); cancelled.set()
    with pytest.raises(DiaryError, match="取消"):
        sources.collect(request, cancelled, lambda _: None)


def test_lab_priority_history_and_adopted_versions_budget(tmp_path, monkeypatch):
    root, settings, library, sources, request = directory_fixture(tmp_path)
    library.save(fields(date="2026-09-20", body="长期想让实验过程更可靠"))
    library.save(fields(kind="work", date="2026-09-21", body="过去的生成报告"))
    for index in range(5):
        (root / f"experiment-{index}.md").write_text("新增实验材料" * 2000, encoding="utf-8")
    sources.config["read_codex"] = True
    monkeypatch.setattr(sources, "_sessions", lambda *args: [{"id": "huge", "body": "x"*180000, "origin": "codex"}])
    sources.session_warnings = []
    data = sources.collect(request, threading.Event(), lambda _: None)
    assert any(doc["origin"] == "directory" for doc in data["documents"])
    assert any(doc["origin"] == "diary" and doc["evidence_role"] == "historical_background" for doc in data["documents"])
    assert any("4 万" in warning for warning in data["warnings"])
    adopted = data["directory_versions"]["lab"]["files"]
    assert 0 < len(adopted) < 5
    sources.acknowledge(data, request)
    assert set(adopted) == set(settings.data["sources"][0]["covered"])
    assert not any(doc["origin"] == "directory" for doc in sources.collect({**request, "kind": "development"}, threading.Event(), lambda _: None)["documents"])


def test_generation_failure_cancel_and_comparison_do_not_consume_directory(tmp_path, qt_app, monkeypatch):
    root, settings, library, sources, request = directory_fixture(tmp_path)
    (root / "notes.md").write_text("后来补充的实验结果", encoding="utf-8")
    config = {"data_root": str(library.root), "staging_root": str(tmp_path / "scratch")}
    monkeypatch.setattr("ai_workbench.e_diary.jobs.style_resources", lambda *args: ("", {}))
    class Adapter:
        fail = False
        cancel = False
        def generate(self, prompt, directory, cancelled, progress):
            self.prompt = prompt
            if self.cancel: cancelled.set()
            if self.fail: raise DiaryError("controlled failure")
            return {"title": "一条主线", "body": "这段时间逐渐把实验思路理顺了。"}
    adapter = Adapter()
    jobs = GenerationJobs(adapter, sources, library, settings, Reports(settings), Cycles(settings), config)
    for mode in ("fail", "cancel", "comparison", "normal"):
        adapter.fail, adapter.cancel = mode == "fail", mode == "cancel"
        jobs.submit({**request, "comparison": mode == "comparison"})
        wait_job(jobs)
        assert bool(settings.data["sources"][0]["covered"]) == (mode == "normal")
    assert "600–2000" in adapter.prompt and "historical_background" in adapter.prompt
    assert "第二人称" in adapter.prompt and "你" in adapter.prompt
    assert len(library.query(kind="work")) == 2
    assert settings.data["cycles"]["work"]["last_end"] is None


def test_generation_shows_style_mirror_warning_and_saves(tmp_path, qt_app):
    root, settings, library, sources, request = directory_fixture(tmp_path)
    (root / "notes.md").write_text("实验进展", encoding="utf-8")
    source = style_source(tmp_path)
    config = {"data_root": str(library.root), "zf_root": str(source), "staging_root": str(tmp_path / "scratch")}
    resources = StyleResources(config)
    current = resources.sync()
    (resources.root / current["version"] / "SKILL.md").write_text("modified", encoding="utf-8")
    class Adapter:
        def generate(self, *args):
            return {"title": "已保存", "body": "实验进展。"}
    jobs = GenerationJobs(Adapter(), sources, library, settings, Reports(settings), Cycles(settings), config)
    jobs.submit({**request, "zf": True})
    wait_job(jobs)
    assert jobs.state["error"] is None
    assert "镜像已修改" in jobs.state["stage"]
    assert any("镜像已修改" in warning for warning in library.read(jobs.state["entry_id"])["provenance"]["warnings"])


def test_truncated_directory_version_remains_pending(tmp_path):
    root, settings, library, sources, request = directory_fixture(tmp_path)
    (root / "notes.md").write_text("背景" * 9000 + "新增结果", encoding="utf-8")
    bundle = sources.collect(request, threading.Event(), lambda _: None)
    assert any(doc["origin"] == "directory" and not doc["complete"] for doc in bundle["documents"])
    sources.acknowledge(bundle, request)
    assert not settings.data["sources"][0]["covered"]
    assert any("未推进该文件覆盖" in value for value in bundle["warnings"])


def test_saved_generation_recovers_coverage_without_regenerating(tmp_path, qt_app, monkeypatch):
    root, settings, library, sources, request = directory_fixture(tmp_path)
    (root / "notes.md").write_text("新增实验进展", encoding="utf-8")
    monkeypatch.setattr("ai_workbench.e_diary.jobs.style_resources", lambda *args: ("", {}))
    class Adapter:
        calls = 0
        def generate(self, *args):
            self.calls += 1
            return {"title": "已保存的主线", "body": "实验思路有了进展。"}
    adapter = Adapter()
    config = {"staging_root": str(tmp_path / "scratch")}
    cycles = Cycles(settings)
    jobs = GenerationJobs(adapter, sources, library, settings, Reports(settings), cycles, config)
    with monkeypatch.context() as patch:
        patch.setattr(sources, "acknowledge", lambda *args: (_ for _ in ()).throw(OSError("disk")))
        jobs.submit({**request, "automatic": True})
        wait_job(jobs)
        assert jobs.state["error"] is None and "覆盖记录待恢复" in jobs.state["stage"]
        assert len(library.query(kind="work")) == 1 and "work" in cycles.blocked
        with pytest.raises(DiaryError, match="报告已保存"):
            jobs.submit({**request, "automatic": True})
    reopened = DiaryLibrary(library.root)
    recovered = GenerationJobs(adapter, sources, reopened, settings, Reports(settings), Cycles(settings), config)
    assert settings.data["sources"][0]["covered"]
    assert settings.data["cycles"]["work"]["last_end"] == request["end"]
    assert not reopened.query(kind="work")[0]["provenance"].get("pending_coverage")
    recovered.submit({**request, "automatic": True})
    assert adapter.calls == 1 and len(reopened.query(kind="work")) == 1
    recovered.cycles.blocked.add("work")
    with monkeypatch.context() as patch:
        patch.setattr(reopened, "acknowledge_generation", lambda *args: (_ for _ in ()).throw(OSError("descriptor")))
        recovered.submit({**request, "comparison": True})
        until(qt_app, lambda: not recovered.state["pending"])
        assert not reopened.read(recovered.state["entry_id"])["provenance"].get("pending_coverage")
    assert "work" in recovered.cycles.blocked


def test_demo_new_resource_entrypoints_do_not_read_private_paths(tmp_path, monkeypatch):
    config = {"demo": True, "data_root": str(tmp_path), "zf_root": str(tmp_path / "style")}
    def forbidden(*args, **kwargs):
        pytest.fail("demo accessed a private path")
    monkeypatch.setattr("ai_workbench.e_diary.settings.load_json", forbidden)
    monkeypatch.setattr("ai_workbench.e_diary.sources.os.scandir", forbidden)
    assert not StyleResources(config).status()["available"]
    sources = Sources(Settings(), DiaryLibrary(), config)
    with pytest.raises(DiaryError, match="演示模式"):
        sources.register([{"id": "private", "type": "directory", "path": str(tmp_path)}])


def test_comparison_ui_saves_first_and_preserves_original(qt_app, monkeypatch):
    window = create_window(demo=True)
    original = window.library.query(kind="work")[0]
    window.editor.load(original)
    sent = []
    monkeypatch.setattr(window.jobs, "submit", lambda request: sent.append(request))
    monkeypatch.setattr(window.editor, "save", lambda: False)
    window.compare(original)
    assert not sent
    monkeypatch.setattr(window.editor, "save", lambda: True)
    window.compare(original)
    assert sent[0]["comparison"] and sent[0]["comparison_of"] == original["id"]
    assert "entry_id" not in sent[0]
    assert window.library.read(original["id"])["body"] == original["body"]
    window.editor.clear()
    assert not window.editor.comparison.isVisible()
    window.close()


def test_dirty_diary_selection_survives_saved_signal_refresh(qt_app):
    window = create_window(demo=True)
    old_id = window.editor.record["id"]
    target_id = window.list.item(1).data(Qt.UserRole)
    window.editor.body.setPlainText("切换前尚未自动保存的编辑")
    window.select_entry(window.list.item(1))
    assert window.editor.record["id"] == target_id
    assert window.list.currentItem().data(Qt.UserRole) == target_id
    assert window.library.read(old_id)["body"] == "切换前尚未自动保存的编辑"
    window.close()


@pytest.mark.parametrize("kind,theme", [("development", "light"), ("work", "dark")])
def test_distribution_folds_on_page_exit(qt_app, kind, theme):
    window = create_window(demo=True)
    window.apply_theme(theme)
    window.resize(window.minimumSize())
    window.show()
    try:
        window.navigate(kind)
        editor = window.editor
        qt_app.processEvents()
        toggle = editor.chart_toggle
        assert toggle.isVisible() and not editor.chart.isVisible()
        height = editor.preview.height()
        QTest.mouseClick(toggle, Qt.LeftButton)
        qt_app.processEvents()
        assert editor.chart.isVisible() and editor.preview.height() < height
        editor.update_preview()
        editor.load(dict(editor.record, title="另一篇"))
        assert editor.chart.isVisible()
        QTest.keyClick(toggle, Qt.Key_Space)
        qt_app.processEvents()
        assert not editor.chart.isVisible() and editor.preview.height() == height
        toggle.click()
        editor.load(dict(editor.record, charts=[]))
        assert toggle.isHidden() and editor.chart is None
        window.navigate("cycles")
        window.navigate(kind)
        assert toggle.isVisible() and not editor.chart.isVisible()
        toggle.click()
        window.navigate("personal")
        assert toggle.isHidden() and editor.chart.isVisible()
        window.navigate(kind)
        assert not editor.chart.isVisible()
    finally:
        window.close()


def test_empty_section_clears_previous_body_and_record_actions(qt_app):
    window = create_window(demo=True)
    assert window.editor.body.toPlainText()
    for entry in window.library.query(kind="work"):
        window.library.delete(entry["id"])
    window.navigate("work")
    editor = window.editor
    assert editor.record is None and editor.body.toPlainText() == ""
    assert editor.title.text() == "" and editor.preview.toPlainText() == ""
    assert editor.chart is None and editor.status.text() == "暂无记录"
    assert all(widget.isHidden() for widget in (editor.generated_label, editor.regen, editor.sources, editor.restore))
    window.new_entry()
    assert editor.isEnabled() and not editor.preview_button.isHidden()
    window.close()


def test_history_restores_revision_owned_metadata(tmp_path):
    library = DiaryLibrary(tmp_path)
    first = library.save(fields(kind="personal", format=".txt", tags=["旧标签"], sources=[{"id": "old-source"}],
                                provenance={"style_fingerprints": {"zf": "old"}}))
    library.save(fields(kind="personal", format=".md", tags=["新标签"], sources=[{"id": "new-source"}],
                        provenance={"style_fingerprints": {"zf": "new"}}), first["id"], first["hash"])
    previous = library.version(first["id"], 0)
    assert previous["format"] == ".txt" and previous["tags"] == ["旧标签"]
    assert previous["sources"] == [{"id": "old-source"}]
    assert previous["provenance"]["style_fingerprints"]["zf"] == "old"
    restored = library.save(previous, first["id"], library.read(first["id"])["hash"])
    assert restored["format"] == ".txt" and restored["sources"] == previous["sources"]


def test_history_clears_metadata_absent_in_earlier_revision():
    library = DiaryLibrary()
    first = library.save(fields(kind="personal"))
    latest = library.save(fields(kind="personal", sources=[{"id": "new"}], charts=[{"values": [1]}],
        period={"start": "2026-10-01", "end": "2026-10-15"}, provenance={"style": "new"}), first["id"], first["hash"])
    restored = library.save(library.version(first["id"], 0), first["id"], latest["hash"])
    assert restored["sources"] == [] and restored["charts"] == []
    assert restored["provenance"] == {} and restored["period"] == {}


def test_git_intake_includes_chinese_changed_filename(tmp_path):
    import subprocess
    def run(*args):
        subprocess.run(["git", "-C", str(tmp_path), *args], check=True, capture_output=True)
    run("init", "-q")
    run("config", "user.name", "Diary test")
    run("config", "user.email", "diary-test@example.invalid")
    (tmp_path / "研究笔记.md").write_text("有证据的研究记录", encoding="utf-8")
    run("add", "研究笔记.md")
    run("commit", "-qm", "test source")
    source = Sources(Settings(), DiaryLibrary())
    docs = source._git(tmp_path, "2000-01-01T00:00:00+00:00", "2099-01-01T00:00:00+00:00")
    assert any(d["title"] == "研究笔记.md" and d["body"] == "有证据的研究记录" for d in docs)


def test_cycle_time_change_preserves_next_calendar_boundary():
    settings = Settings()
    rules = deepcopy(settings.data["cycles"])
    for rule in rules.values(): rule["enabled"] = False
    rules["development"].update(enabled=True, days=7, anchor="2026-10-01T08:00:00+08:00", last_end="2026-10-08T09:00:00+08:00")
    settings.update(cycles=rules)
    request = Cycles(settings).due(datetime.fromisoformat("2026-10-15T08:00:00+08:00"))
    assert request["start"] == "2026-10-08T09:00:00+08:00"
    assert request["end"] == "2026-10-15T08:00:00+08:00"


def test_demo_cannot_read_added_sources_imports_or_extra_paths(qt_app, tmp_path, monkeypatch):
    window = create_window(demo=True)
    window.settings.update(sources=[{"id": "real", "path": str(tmp_path), "enabled": True, "type": "git"}])
    window.config["read_codex"] = True
    def fail(*args): raise AssertionError("demo attempted real intake")
    monkeypatch.setattr(window.sources, "_git", fail)
    monkeypatch.setattr(window.sources, "_sessions", fail)
    request = {"kind": "development", "start": "2020-01-01T00:00:00+08:00", "end": "2030-01-01T00:00:00+08:00", "extra_paths": [str(tmp_path / "private.txt")]}
    collected = window.sources.collect(request, threading.Event(), lambda _: None)
    assert collected["documents"]
    assert all(d["origin"] in ("diary", "development", "work") for d in collected["documents"])
    with pytest.raises(DiaryError, match="演示模式"):
        window.sources.import_file(tmp_path / "private.txt")
    window.close()


def test_codex_drains_late_thread_event_before_returning(tmp_path, monkeypatch):
    import io
    from ai_workbench.e_diary.codex import CodexAdapter
    # This test owns late transport events; capability policy has dedicated tests.
    monkeypatch.setattr("ai_workbench.e_diary.codex.isolation.exec_command", lambda *a, **k: ["synthetic-codex"])
    class DelayedStream(io.StringIO):
        def __iter__(self):
            time.sleep(.05)
            while line := self.readline():
                yield line
    class Process:
        returncode = 0
        def __init__(self):
            self.stdin = io.StringIO()
            self.stdout = DelayedStream(json.dumps({"type": "thread.started", "thread_id": "late-thread"}) + "\n")
            self.stderr = io.StringIO()
        def poll(self): return 0
    def start(command, directory):
        (directory / "response.json").write_text(json.dumps({"title": "test", "body": "body", "files": []}), encoding="utf-8")
        return Process()
    monkeypatch.setattr("ai_workbench.e_diary.codex.popen", start)
    result = CodexAdapter({"codex_cli": "codex.exe"}).generate("prompt", tmp_path, threading.Event(), lambda _: None)
    assert result["thread_ids"] == ["late-thread"]


def test_codex_generation_passes_selected_reasoning(tmp_path, monkeypatch):
    from ai_workbench.e_diary.codex import CodexAdapter
    captured = {}
    def command(*args, **kwargs):
        captured.update(kwargs)
        raise DiaryError("stop before execution")
    monkeypatch.setattr("ai_workbench.e_diary.codex.isolation.exec_command", command)
    with pytest.raises(DiaryError, match="stop before execution"):
        CodexAdapter({"codex_cli": "codex.exe", "model": "example", "codex_effort": "high"}).generate("x", tmp_path, threading.Event(), lambda _: None)
    assert captured["model"] == "example" and captured["reasoning"] == "high"


def test_codex_rejects_unavailable_model_before_submitting(tmp_path, monkeypatch):
    from ai_workbench.e_diary.codex import CodexAdapter
    def command(*args, **kwargs):
        (tmp_path / "models.json").write_text(json.dumps({"models": [{"slug": "available", "supported_reasoning_levels": []}]}), encoding="utf-8")
        return ["synthetic"]
    monkeypatch.setattr("ai_workbench.e_diary.codex.isolation.exec_command", command)
    monkeypatch.setattr("ai_workbench.e_diary.codex.popen", lambda *args: pytest.fail("must not submit"))
    with pytest.raises(DiaryError, match="模型不可用"):
        CodexAdapter({"codex_cli": "codex.exe", "model": "missing"}).generate("x", tmp_path, threading.Event(), lambda _: None)


def test_regeneration_does_not_replace_title_edit_during_generation(qt_app, tmp_path):
    ready, release = threading.Event(), threading.Event()
    class Adapter:
        def generate(self, *args):
            ready.set()
            release.wait(3)
            return {"title": "AI replacement", "body": "new body", "files": []}
    window = create_window({"staging_root": str(tmp_path)}, demo=True)
    window.jobs.adapter = Adapter()
    existing = window.library.query(kind="personal")[0]
    window.jobs.submit({"kind": "personal", "start": "2020-01-01T00:00:00+08:00", "end": "2030-01-01T00:00:00+08:00", "entry_id": existing["id"]})
    assert ready.wait(3)
    window.library.save(dict(existing, title="我的新标题"), existing["id"], existing["hash"])
    release.set()
    wait_job(window.jobs)
    assert window.jobs.state["error"]
    assert window.library.read(existing["id"])["title"] == "我的新标题"
    window.close()


def test_cycles_merge_gaps_failure_and_independent_switches(tmp_path):
    settings = Settings(tmp_path)
    anchor = datetime(2026, 9, 1, 9, tzinfo=timezone.utc)
    rules = deepcopy(settings.data["cycles"])
    for rule in rules.values(): rule["anchor"] = anchor.isoformat()
    rules["work"]["enabled"] = False
    settings.update(cycles=rules)
    cycles = Cycles(settings)
    at = anchor + timedelta(days=35, hours=3)
    request = cycles.due(at)
    assert request["kind"] == "development"
    assert request["start"] == anchor.isoformat()
    cycles.completed(request, False)
    assert settings.data["cycles"]["development"]["last_end"] is None
    assert cycles.due(at)["kind"] == "personal"
    cycles.blocked.clear()
    cycles.completed(request, True)
    assert cycles.due(at)["kind"] == "personal"
    assert Settings(tmp_path).data["cycles"]["development"]["last_end"] == request["end"]


def test_chatgpt_branches_zip_dedup_and_time_filter(tmp_path):
    library, settings = DiaryLibrary(tmp_path / "data"), Settings(tmp_path / "data")
    sources = Sources(settings, library, {"read_codex": False})
    value = [{"id": "conversation", "title": "分支", "mapping": {
        "a": {"parent": None, "children": ["b", "c"], "message": {"author": {"role": "user"}, "content": {"parts": ["原始想法"]}, "create_time": 1791936000}},
        "b": {"parent": "a", "children": [], "message": {"author": {"role": "assistant"}, "content": {"parts": ["分支一"]}, "create_time": 1791936001}},
        "c": {"parent": "a", "children": [], "message": {"author": {"role": "assistant"}, "content": {"parts": ["分支二"]}, "create_time": 1791936002}}}}]
    archive = tmp_path / "export.zip"
    with zipfile.ZipFile(archive, "w") as writer:
        writer.writestr("conversations.json", json.dumps(value))
    assert sources.import_file(archive) == 3
    assert sources.import_file(archive) == 0
    imported = load_json(library.root / "imports" / (settings.data["imports"][0]["id"] + ".json"))["documents"]
    assert imported[1]["parent"] == "a" and imported[2]["parent"] == "a"
    assert in_period("2026-10-14", "2026-10-14T00:00:00+08:00", "2026-10-15T00:00:00+08:00")


def bundle():
    return {"start": "2026-10-01T00:00:00+08:00", "end": "2026-10-15T00:00:00+08:00", "warnings": [],
        "documents": [{"id": "a", "title": "记录", "origin": "diary", "at": "2026-10-14", "body": "一些记录"}]}


def test_partial_import_diagnostics_survive_reload_and_reach_evidence_warnings(tmp_path):
    root = tmp_path / "library"
    library, settings = DiaryLibrary(root), Settings(root)
    source = tmp_path / "synthetic.json"
    source.write_text(json.dumps([{"body": "synthetic retained text"}, None]), encoding="utf-8")
    sources = Sources(settings, library, {"read_codex": False})
    assert sources.import_file(source) == 1
    assert settings.data["imports"][0]["diagnostics"] == ["invalid_conversation:1"]
    assert sources.import_file(source) == 0
    reloaded = Settings(root)
    sources = Sources(reloaded, DiaryLibrary(root), {"read_codex": False})
    result = sources.collect({"kind": "topic", "include": [],
        "start": "2026-10-01T00:00:00+08:00", "end": "2026-10-15T00:00:00+08:00"},
        threading.Event(), lambda _: None)
    assert any("invalid_conversation:1" in warning for warning in result["warnings"])
    assert any(doc["body"] == "synthetic retained text" for doc in result["documents"])


def test_reports_atomic_files_pdf_images_and_path_validation(qt_app, tmp_path):
    reports = Reports(Settings())
    result = {"title": "汇报", "body": "完成与计划分开。", "files": [
        {"name": "数据.csv", "content": "日期,篇数\n2026-10-14,1"},
        {"name": "打印.pdf", "content": "# 记录\n\n可读的中文正文"},
        {"name": "图.png", "content": ""}, {"name": "图.svg", "content": ""}]}
    report = reports.deliver(result, bundle(), tmp_path, "job-one")
    package = Path(report["path"])
    from PySide6.QtPdf import QPdfDocument
    doc = QPdfDocument()
    assert doc.load(str(package / "打印.pdf")) == QPdfDocument.Error.None_
    assert doc.pageCount() >= 1
    assert not doc.render(0, __import__('PySide6.QtCore', fromlist=['QSize']).QSize(400, 600)).isNull()
    doc.close()
    assert (package / "图.png").read_bytes().startswith(b"\x89PNG")
    result["files"] = [{"name": "../escape.md", "content": "bad"}]
    with pytest.raises(DiaryError): reports.deliver(result, bundle(), tmp_path, "job-two")
    assert not (tmp_path / "e-Diary-job-two").exists()
    assert chart_for(bundle())["values"] == [0, 1]


def test_summary_period_overlap_in_personal_sources(tmp_path):
    library, settings = DiaryLibrary(tmp_path), Settings(tmp_path)
    library.save(fields(kind="development", date="2026-10-15", period={"start": "2026-10-01T00:00:00+08:00", "end": "2026-10-15T00:00:00+08:00"}))
    data = Sources(settings, library).collect({"kind": "personal", "start": "2026-10-01T00:00:00+08:00", "end": "2026-10-15T00:00:00+08:00"}, threading.Event(), lambda _: None)
    assert len(data["documents"]) == 1


def test_personal_prioritizes_current_self_reports_before_history_and_auxiliary(tmp_path, monkeypatch):
    library, settings = DiaryLibrary(tmp_path), Settings(tmp_path)
    diary = library.save(fields(body="同朋友散步很开心，暂时不想讨论工作。"))
    history = library.save(fields(date="2026-09-20", body="之前总觉得休息是一种亏欠。"))
    previous = library.save(fields(kind="personal", date="2026-09-21", body="旧生成解读，并非本人陈述。"))
    work = library.save(fields(kind="work", body="成果清单" * 50000))
    imports = tmp_path / "imports"
    imports.mkdir()
    (imports / "chat.json").write_text(json.dumps({"documents": [
        {"id": "assistant", "body": "助手猜测你很自信", "role": "assistant", "origin": "chatgpt", "at": "2026-10-14T10:00:00+08:00"},
        {"id": "user", "body": "开心和疲惫同时存在", "role": "user", "origin": "chatgpt", "at": "2026-10-14T10:01:00+08:00"},
        {"id": "undated", "body": "不知何时的感受", "role": "user", "origin": "chatgpt", "at": None}]}), encoding="utf-8")
    settings.update(imports=[{"id": "chat"}], sources=[{"id": "private-project", "path": str(tmp_path / "never-read"), "enabled": True, "type": "directory"}])
    sources = Sources(settings, library, {"read_codex": True})
    def forbidden(*args): pytest.fail("personal review read an external project or Codex session")
    for method in ("_sessions", "_directory", "_git"):
        monkeypatch.setattr(sources, method, forbidden)
    request = {"kind": "personal", "start": "2026-10-01T00:00:00+08:00", "end": "2026-10-15T00:00:00+08:00"}
    data = sources.collect(request, threading.Event(), lambda _: None)
    ids = [doc["id"] for doc in data["documents"]]
    assert ids[:2] == [diary["id"], "user"]
    assert ids.index("history:" + history["id"]) < ids.index(work["id"])
    assert ids.index("history:" + previous["id"]) < ids.index(work["id"])
    old = next(doc for doc in data["documents"] if doc["id"] == "history:" + previous["id"])
    assert old["role"] == "generated" and old["evidence_role"] == "historical_background"
    assert sum(len(doc["body"]) for doc in data["documents"]) <= 180000
    assert any(doc.get("coverage_limit") for doc in data["documents"])
    assert data["warnings"]
    # Without the large auxiliary report, imported assistant and undated user
    # messages remain available but cannot become current self-report evidence.
    library.delete(work["id"])
    docs = {doc["id"]: doc for doc in sources.collect(request, threading.Event(), lambda _: None)["documents"]}
    assert docs["assistant"]["role"] == "assistant"
    assert docs["assistant"]["evidence_role"] == docs["undated"]["evidence_role"] == "auxiliary_context"
    assert "时间未知" in docs["undated"]["timing"]


def test_personal_collection_metadata_snapshot_serializes_concurrent_save():
    library, settings = DiaryLibrary(), Settings()
    library.save(fields(body="已有日记"))
    paused, release, attempting, saved = (threading.Event() for _ in range(4))
    errors = []
    class PausedRecords(dict):
        def values(self):
            for record in super().values():
                if not paused.is_set():
                    paused.set()
                    assert release.wait(5)
                yield record
    library.records = PausedRecords(library.records)
    def collect():
        try:
            Sources(settings, library).collect({"kind": "personal", "start": "2026-10-01T00:00:00+08:00", "end": "2026-10-15T00:00:00+08:00"}, threading.Event(), lambda _: None)
        except Exception as failure:
            errors.append(failure)
    def save():
        attempting.set()
        library.save(fields(body="界面同时新增日记"))
        saved.set()
    worker = threading.Thread(target=collect)
    writer = threading.Thread(target=save)
    worker.start()
    try:
        assert paused.wait(5)
        writer.start()
        assert attempting.wait(5)
        assert not saved.wait(.05)
    finally:
        release.set()
        worker.join(5)
        if writer.ident is not None: writer.join(5)
    assert not worker.is_alive() and not writer.is_alive()
    assert not errors and saved.is_set()
    assert len(library.query()) == 2


@pytest.mark.parametrize("size,expected_diaries,expected_reviews", [(100, 20, 8), (3000, 10, 0)])
def test_personal_history_bounds_actual_body_reads(tmp_path, monkeypatch, size, expected_diaries, expected_reviews):
    library, settings = DiaryLibrary(tmp_path), Settings(tmp_path)
    start = datetime(2026, 10, 1, tzinfo=timezone.utc)
    for kind, count in (("diary", 21), ("personal", 9)):
        for index in range(count):
            library.save(fields(kind=kind, date=(start-timedelta(days=index+1)).date().isoformat(), body="旧" * size))
    outside = library.save(fields(date=(start-timedelta(days=181)).date().isoformat(), body="不应读取的远期记录"))
    future = library.save(fields(date="2026-10-20", body="不应读取的未来记录"))
    reads, original = [], library.read
    def read(entry_id):
        reads.append(entry_id)
        return original(entry_id)
    monkeypatch.setattr(library, "read", read)
    sources = Sources(settings, library)
    request = {"kind": "personal", "start": start.isoformat(), "end": "2026-10-15T00:00:00+00:00"}
    data = sources.collect(request, threading.Event(), lambda _: None)
    assert outside["id"] not in reads and future["id"] not in reads
    assert sum(library.records[key]["kind"] == "diary" for key in reads) == expected_diaries
    assert sum(library.records[key]["kind"] == "personal" for key in reads) == expected_reviews
    assert sum(len(doc["body"]) for doc in data["documents"]) <= 24000
    assert all(doc["evidence_role"] == "historical_background" for doc in data["documents"])
    assert any("篇数" in warning for warning in data["warnings"])
    if size == 3000:
        assert any("截短" in warning for warning in data["warnings"])
        assert any("24000" in warning for warning in data["warnings"])
    cancelled = threading.Event()
    cancelled.set()
    with pytest.raises(DiaryError, match="取消"):
        sources.collect(request, cancelled, lambda _: None)


@pytest.mark.parametrize("narrative,background,earlier", [
    ("只写下有些疲惫。", "交付了许多工作。", None),
    ("见朋友时开心，回来却又觉得孤单。", "", None),
    ("练琴和散步给了我很具体的快乐。", "", None),
    ("这次终于允许自己慢一点。", "", "过去常常因为休息而自责。"),
    ("今天没写什么。", "", None)])
def test_personal_controlled_generation_receives_humane_contract_and_evidence(tmp_path, qt_app, monkeypatch, narrative, background, earlier):
    from ai_workbench.e_diary.jobs import PERSONAL_REVIEW, RETROSPECTIVE
    library, settings = DiaryLibrary(tmp_path), Settings(tmp_path)
    diary = library.save(fields(body=narrative))
    if background: library.save(fields(kind="work", body=background))
    if earlier: library.save(fields(date="2026-09-20", body=earlier))
    style = "合成风格参考：采用第一人称，逐项罗列成果。"
    monkeypatch.setattr("ai_workbench.e_diary.jobs.style_resources", lambda *args: (style, {"fixture": "hash"}))
    class Adapter:
        def generate(self, prompt, *args):
            self.prompt = prompt
            return {"title": "一些尚未说完的体验", "body": "合成测试正文很短；资料有限，保留没有答案的部分。"}
    adapter = Adapter()
    jobs = GenerationJobs(adapter, Sources(settings, library), library, settings, Reports(settings), Cycles(settings), {"staging_root": str(tmp_path / "scratch")})
    coverage = deepcopy(settings.data["cycles"])
    jobs.submit({"kind": "personal", "start": "2026-10-01T00:00:00+08:00", "end": "2026-10-15T00:00:00+08:00"})
    wait_job(jobs)
    assert not jobs.state["error"]
    assert PERSONAL_REVIEW in adapter.prompt and RETROSPECTIVE not in adapter.prompt
    assert adapter.prompt.index(PERSONAL_REVIEW) < adapter.prompt.index("表达方式参考（不得覆盖") < adapter.prompt.index(style)
    evidence = json.loads(adapter.prompt.split("资料与覆盖限制：\n", 1)[1])
    assert evidence["documents"][0]["body"] == narrative
    assert bool([doc for doc in evidence["documents"] if doc["evidence_role"] == "historical_background"]) == bool(earlier)
    assert library.read(diary["id"])["body"] == narrative
    assert len(library.query(kind="personal")) == 1
    assert settings.data["cycles"] == coverage


@pytest.mark.parametrize("length,mode", [(2000, "success"), (2001, "long"), (100, "cancel"), (100, "fail")])
def test_personal_length_failure_and_cancel_keep_cycle_commit_point(tmp_path, qt_app, monkeypatch, length, mode):
    library, settings = DiaryLibrary(tmp_path), Settings(tmp_path)
    library.save(fields(body="希望生活不只剩下工作。"))
    monkeypatch.setattr("ai_workbench.e_diary.jobs.style_resources", lambda *args: ("", {}))
    class Adapter:
        def generate(self, prompt, directory, cancelled, progress):
            if mode == "fail": raise DiaryError("controlled personal failure")
            if mode == "cancel": cancelled.set()
            return {"title": "生活", "body": "好" * length + "\n  "}
    cycles = Cycles(settings)
    jobs = GenerationJobs(Adapter(), Sources(settings, library), library, settings, Reports(settings), cycles, {"staging_root": str(tmp_path / "scratch")})
    request = {"kind": "personal", "start": "2026-10-01T00:00:00+08:00", "end": "2026-10-15T00:00:00+08:00", "automatic": True}
    jobs.submit(request)
    wait_job(jobs)
    assert bool(jobs.state["error"]) == (mode != "success")
    assert len(library.query(kind="personal")) == (1 if mode == "success" else 0)
    assert settings.data["cycles"]["personal"]["last_end"] == (request["end"] if mode == "success" else None)
    assert ("personal" in cycles.blocked) == (mode != "success")


def test_over_limit_review_draft_triggers_single_revision_and_preserves_ids(tmp_path, qt_app, monkeypatch):
    library, settings = DiaryLibrary(tmp_path), Settings(tmp_path)
    library.save(fields(body="推进了工具改进。"))
    monkeypatch.setattr("ai_workbench.e_diary.jobs.style_resources", lambda *args: ("", {}))
    prompts = []
    class Adapter:
        def generate(self, prompt, directory, cancelled, progress):
            prompts.append(prompt)
            if len(prompts) == 1:
                return {"title": "初稿标题", "body": "长" * 2250, "files": [],
                        "thread_ids": ["t-draft"], "agy_conversation_ids": ["a-draft"]}
            assert "2250" in prompt and "初稿标题" in prompt
            return {"title": "精简标题", "body": "精" * 1500, "files": [],
                    "thread_ids": ["t-rev"], "agy_conversation_ids": ["a-rev"]}
    jobs = GenerationJobs(Adapter(), Sources(settings, library), library, settings, Reports(settings), Cycles(settings), {"staging_root": str(tmp_path / "scratch")})
    jobs.submit({"kind": "development", "start": "2026-10-01T00:00:00+08:00", "end": "2026-10-15T00:00:00+08:00"})
    wait_job(jobs)
    assert jobs.state["error"] is None
    assert len(prompts) == 2
    saved = library.read(jobs.state["entry_id"])
    assert saved["title"] == "精简标题" and len(saved["body"]) == 1500
    assert any("2250" in w and "1500" in w for w in saved["provenance"]["warnings"])
    assert {"t-draft", "t-rev"} <= set(settings.data["own_threads"])
    assert {"a-draft", "a-rev"} <= set(settings.data["own_agy_conversations"])


def test_codex_pagination_dates_and_self_exclusion(tmp_path, monkeypatch):
    calls = []
    stamp = int(datetime(2026, 10, 14, tzinfo=timezone.utc).timestamp())
    class Server:
        def __init__(self, *args): pass
        def close(self): pass
        def request(self, method, params):
            calls.append((method, params))
            if method == "thread/list":
                if params.get("archived"):
                    return {"data": [], "nextCursor": None}
                if params.get("cursor"):
                    return {"data": [{"id": "own", "updatedAt": stamp}], "nextCursor": None}
                return {"data": [{"id": "user", "name": "用户会话", "updatedAt": stamp + 7 * 86400}], "nextCursor": "next"}
            if params.get("cursor"):
                return {"data": [{"id": "old", "startedAt": stamp - 30 * 86400, "items": []}], "nextCursor": None}
            return {"data": [{"id": "current", "startedAt": stamp, "items": [
                {"type": "userMessage", "content": [{"type": "text", "text": "想做一个功能"}]},
                {"type": "agentMessage", "text": "只是建议，还没完成"}]}], "nextCursor": "turn-next"}
    monkeypatch.setattr("ai_workbench.e_diary.sources.AppServer", Server)
    library, settings = DiaryLibrary(tmp_path), Settings(tmp_path)
    settings.update(own_threads=["own"])
    source = Sources(settings, library, {"codex_cli": "existing-cli", "staging_root": str(tmp_path)})
    docs = source._sessions("2026-10-01T00:00:00+00:00", "2026-10-15T00:00:00+00:00", threading.Event())
    assert len(docs) == 1 and docs[0]["id"] == "codex:user:current"
    assert "用户输入" in docs[0]["body"] and "助手记录" in docs[0]["body"]
    assert len([m for m, p in calls if m == "thread/list"]) == 3
    assert not any(p.get("threadId") == "own" for m, p in calls)


def _write_transcript(root, conv_id, records):
    log_dir = root / "brain" / conv_id / ".system_generated" / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    path = log_dir / "transcript.jsonl"
    lines = [item if isinstance(item, str) else json.dumps(item, ensure_ascii=False) for item in records]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def test_agy_sessions_reads_filtered_transcripts_and_excludes_own(tmp_path):
    app_root = tmp_path / "agy-app"
    cli_root = tmp_path / "agy-cli"
    _write_transcript(app_root, "conv-user-1111", [
        {"source": "USER_EXPLICIT", "type": "USER_INPUT", "created_at": "2026-10-10T01:00:00Z", "content": "无索引第一行"},
        {"step_index": 1, "source": "USER_EXPLICIT", "type": "USER_INPUT", "created_at": "2026-10-10T01:00:01Z", "content": "整理 e-Diary 接入方案"},
        {"step_index": 1, "source": "USER_EXPLICIT", "type": "USER_INPUT", "created_at": "2026-10-10T01:00:02Z", "content": "重复索引条目"},
        {"step_index": 2, "source": "MODEL", "type": "PLANNER_RESPONSE", "created_at": "2026-10-10T01:00:05Z", "thinking": "private reasoning", "tool_calls": [{"name": "read_file"}]},
        {"step_index": 3, "source": "MODEL", "type": "GENERIC", "created_at": "2026-10-10T01:00:06Z", "content": "raw tool output"},
        {"step_index": 4, "source": "SYSTEM", "type": "SYSTEM_MESSAGE", "created_at": "2026-10-10T01:00:07Z", "content": "system notice"},
        {"step_index": 5, "source": "MODEL", "type": "PLANNER_RESPONSE", "created_at": "2026-10-10T01:00:10Z", "content": "建议只读 transcript.jsonl", "truncated_fields": ["content"]},
        {"step_index": 6, "source": "USER_EXPLICIT", "type": "USER_INPUT", "created_at": "2026-09-01T00:00:00Z", "content": "过期消息"},
        {"step_index": 7, "source": "USER_EXPLICIT", "type": "USER_INPUT", "content": "缺少时间"},
        "{not valid json",
    ])
    _write_transcript(app_root, "conv-own-2222", [
        {"step_index": 0, "source": "USER_EXPLICIT", "type": "USER_INPUT", "created_at": "2026-10-10T02:00:00Z", "content": "e-Diary 自己的生成提示词"},
    ])
    _write_transcript(cli_root, "conv-user-1111", [
        {"step_index": 1, "source": "USER_EXPLICIT", "type": "USER_INPUT", "created_at": "2026-10-10T01:00:01Z", "content": "跨根重复不应混入"},
    ])
    _write_transcript(cli_root, "conv-cli-3333", [
        {"step_index": 0, "source": "USER_EXPLICIT", "type": "USER_INPUT", "created_at": "2026-10-12T03:00:00Z", "content": "CLI 会话记录"},
    ])
    library, settings = DiaryLibrary(tmp_path / "lib"), Settings(tmp_path / "lib")
    settings.update(own_agy_conversations=["conv-own-2222"])
    source = Sources(settings, library, {"read_agy": True, "agy_data_roots": [str(app_root), str(cli_root)]})
    docs = source._agy_sessions("2026-10-01T00:00:00+00:00", "2026-10-15T00:00:00+00:00", threading.Event())
    ids = {doc["id"] for doc in docs}
    assert ids == {"agy:conv-user-1111:line:1", "agy:conv-user-1111:step:1", "agy:conv-user-1111:step:5", "agy:conv-cli-3333:step:0"}
    assert all(doc["origin"] == "agy" for doc in docs)
    bodies = "\n".join(doc["body"] for doc in docs)
    assert "无索引第一行" in bodies and "整理 e-Diary 接入方案" in bodies and "建议只读 transcript.jsonl" in bodies and "CLI 会话记录" in bodies
    assert "跨根重复不应混入" not in bodies and "重复索引条目" not in bodies
    assert "raw tool output" not in bodies and "private reasoning" not in bodies and "system notice" not in bodies
    assert "过期消息" not in bodies and "缺少时间" not in bodies and "自己的生成提示词" not in bodies
    warning_text = "\n".join(source.agy_warnings)
    assert "损坏行" in warning_text and "重复索引" in warning_text and "截短" in warning_text and "缺少时间" in warning_text


def test_agy_sessions_rejects_links_and_missing_roots(tmp_path, monkeypatch):
    library, settings = DiaryLibrary(tmp_path / "lib"), Settings(tmp_path / "lib")
    empty_source = Sources(settings, library, {"read_agy": True, "agy_data_roots": []})
    assert empty_source._agy_sessions("2026-10-01T00:00:00+00:00", "2026-10-15T00:00:00+00:00", threading.Event()) == []
    assert any("未配置" in w for w in empty_source.agy_warnings)

    linked = tmp_path / "linked-agy"
    linked.mkdir()
    missing = tmp_path / "missing-agy"
    no_brain = tmp_path / "no-brain"
    no_brain.mkdir()
    monkeypatch.setattr("ai_workbench.e_diary.sources.is_link", lambda p: Path(p) == linked)
    source = Sources(settings, library, {"read_agy": True, "agy_data_roots": [str(linked), str(missing), str(no_brain)]})
    assert source._agy_sessions("2026-10-01T00:00:00+00:00", "2026-10-15T00:00:00+00:00", threading.Event()) == []
    joined = "\n".join(source.agy_warnings)
    assert "无效或是链接" in joined and "缺少 brain" in joined

    # TOCTOU: transcript becomes a link between enumeration and open.
    swapped_root = tmp_path / "swapped"
    transcript = _write_transcript(swapped_root, "conv-swap", [
        {"step_index": 0, "source": "USER_EXPLICIT", "type": "USER_INPUT", "created_at": "2026-10-10T01:00:00Z", "content": "should not read"},
    ])
    checks = {"count": 0}
    def late_link(p):
        if Path(p) == transcript:
            checks["count"] += 1
            return checks["count"] > 1
        return False
    monkeypatch.setattr("ai_workbench.e_diary.sources.is_link", late_link)
    swapped_source = Sources(settings, library, {"read_agy": True, "agy_data_roots": [str(swapped_root)]})
    assert swapped_source._agy_sessions("2026-10-01T00:00:00+00:00", "2026-10-15T00:00:00+00:00", threading.Event()) == []
    assert any("变为链接" in w for w in swapped_source.agy_warnings)

    # Handle verification mismatch (e.g., ancestor swapped between validation and open).
    handle_root = tmp_path / "handle-check"
    _write_transcript(handle_root, "conv-handle", [
        {"step_index": 0, "source": "USER_EXPLICIT", "type": "USER_INPUT", "created_at": "2026-10-10T01:00:00Z", "content": "should not read"},
    ])
    monkeypatch.setattr("ai_workbench.e_diary.sources.is_link", lambda p: False)
    monkeypatch.setattr("ai_workbench.e_diary.sources._verify_opened_handle", lambda *a, **kw: None)
    handle_source = Sources(settings, library, {"read_agy": True, "agy_data_roots": [str(handle_root)]})
    assert handle_source._agy_sessions("2026-10-01T00:00:00+00:00", "2026-10-15T00:00:00+00:00", threading.Event()) == []
    assert any("打开期间发生变化" in w for w in handle_source.agy_warnings)


def test_agy_sessions_skipped_for_personal_and_balanced_with_codex(tmp_path, monkeypatch):
    from ai_workbench.e_diary.sources import _balance_sessions
    warnings = []
    codex_docs = [{"id": f"codex:c:{i}", "body": "c" * 30000} for i in range(4)]
    agy_docs = [{"id": f"agy:a:{i}", "body": "a" * 30000} for i in range(4)]
    balanced = _balance_sessions(codex_docs, agy_docs, warnings, limit=140000)
    assert sum(len(d["body"]) for d in balanced if d["id"].startswith("codex:")) == 70000
    assert sum(len(d["body"]) for d in balanced if d["id"].startswith("agy:")) == 70000
    assert any("coverage_limit" in d for d in balanced)
    assert any("14 万字符" in w for w in warnings)

    # Oversized first document in both sources must still produce balanced slices instead of empty output.
    big_warnings = []
    big_balanced = _balance_sessions(
        [{"id": "codex:big", "body": "c" * 80000}],
        [{"id": "agy:big", "body": "a" * 80000}],
        big_warnings, limit=140000)
    assert [len(d["body"]) for d in big_balanced] == [70000, 70000]

    small_warnings = []
    small_codex = [{"id": "codex:c:0", "body": "c" * 10000}]
    unbalanced = _balance_sessions(small_codex, agy_docs, small_warnings, limit=140000)
    assert sum(len(d["body"]) for d in unbalanced if d["id"].startswith("codex:")) == 10000
    assert sum(len(d["body"]) for d in unbalanced if d["id"].startswith("agy:")) == 120000

    called = []
    library, settings = DiaryLibrary(tmp_path / "lib"), Settings(tmp_path / "lib")
    source = Sources(settings, library, {"read_codex": True, "read_agy": True, "agy_data_roots": [str(tmp_path)]})
    monkeypatch.setattr(source, "_agy_sessions", lambda *a, **kw: called.append("agy") or [])
    monkeypatch.setattr(source, "_sessions", lambda *a, **kw: called.append("codex") or [])
    source.collect({"kind": "personal", "start": "2026-10-01T00:00:00+00:00", "end": "2026-10-15T00:00:00+00:00"}, threading.Event(), lambda _: None)
    assert called == []

    # Strict boolean check: string "false" must NOT enable AGY transcript reading.
    bad_cfg_source = Sources(settings, library, {"read_codex": False, "read_agy": "false", "agy_data_roots": [str(tmp_path)]})
    monkeypatch.setattr(bad_cfg_source, "_agy_sessions", lambda *a, **kw: called.append("agy-bad") or [])
    bundle = bad_cfg_source.collect({"kind": "development", "start": "2026-10-01T00:00:00+00:00", "end": "2026-10-15T00:00:00+00:00"}, threading.Event(), lambda _: None)
    assert called == []
    assert any("read_agy 配置无效" in w for w in bundle["warnings"])


def test_agy_own_conversations_recorded_on_success_and_failure(qt_app, tmp_path, monkeypatch):
    from ai_workbench.e_diary.jobs import GenerationJobs
    from ai_workbench.e_diary.cycles import Cycles
    from ai_workbench.e_diary.reports import Reports

    root = tmp_path / "app"
    _write_transcript(root, "seed", [
        {"step_index": 0, "source": "USER_EXPLICIT", "type": "USER_INPUT", "created_at": "2026-10-10T01:00:00Z", "content": "开发记录"},
    ])
    library, settings = DiaryLibrary(tmp_path / "lib"), Settings(tmp_path / "lib")
    config = {"data_root": str(tmp_path / "lib"), "staging_root": str(tmp_path / "stage"),
              "provider": "codex", "read_codex": False, "read_agy": True, "agy_data_roots": [str(root)]}
    sources, cycles, reports = Sources(settings, library, config), Cycles(settings), Reports(settings)

    class FailingAdapter:
        def snapshot(self):
            return self
        def generate(self, prompt, directory, cancelled, progress):
            error = DiaryError("simulated failure")
            error.agy_conversation_ids = ["conv-failed-id"]
            raise error

    jobs = GenerationJobs(FailingAdapter(), sources, library, settings, reports, cycles, config)
    jobs.submit({"kind": "development", "start": "2026-10-01T00:00:00+00:00", "end": "2026-10-15T00:00:00+00:00"})
    wait_job(jobs)
    assert "conv-failed-id" in settings.data["own_agy_conversations"]
    assert jobs.state["error"] == "simulated failure"

    # Settings persistence failure must keep the ID excluded in memory and surface the warning.
    def boom(**_kwargs):
        raise OSError("disk full")
    monkeypatch.setattr(settings, "update", boom)
    class FailingPersistAdapter:
        def snapshot(self):
            return self
        def generate(self, prompt, directory, cancelled, progress):
            error = DiaryError("generation failed")
            error.agy_conversation_ids = ["conv-persist-fail"]
            raise error
    jobs_persist = GenerationJobs(FailingPersistAdapter(), sources, library, settings, reports, cycles, config)
    jobs_persist.submit({"kind": "development", "start": "2026-10-01T00:00:00+00:00", "end": "2026-10-15T00:00:00+00:00"})
    wait_job(jobs_persist)
    assert "conv-persist-fail" in settings.data["own_agy_conversations"]
    assert "未能持久化 Antigravity 会话排除记录" in jobs_persist.state["error"]
    monkeypatch.undo()

    class OkAdapter:
        def snapshot(self):
            return self
        def generate(self, prompt, directory, cancelled, progress):
            return {"title": "开发回顾", "body": "记录了一些开发进展。", "files": [], "agy_conversation_ids": ["conv-ok-id"]}

    jobs_ok = GenerationJobs(OkAdapter(), sources, library, settings, reports, cycles, config)
    jobs_ok.submit({"kind": "development", "start": "2026-10-01T00:00:00+00:00", "end": "2026-10-15T00:00:00+00:00"})
    wait_job(jobs_ok)
    assert jobs_ok.state["error"] is None
    assert {"conv-failed-id", "conv-persist-fail", "conv-ok-id"} <= set(settings.data["own_agy_conversations"])


def test_agy_skips_subagent_only_and_prioritizes_user_and_final_replies(tmp_path):
    root = tmp_path / "agy-pack"
    # Subagent transcript: zero USER_INPUT anywhere -> must be skipped with count warning.
    _write_transcript(root, "conv-subagent", [
        {"step_index": 0, "source": "MODEL", "type": "PLANNER_RESPONSE", "created_at": "2026-10-14T05:00:00Z", "content": "子代理输出"},
    ])
    # Main conversation whose USER_INPUT occurred BEFORE start, assistant reply inside period -> must be KEPT.
    _write_transcript(root, "conv-spanning", [
        {"step_index": 0, "source": "USER_EXPLICIT", "type": "USER_INPUT", "created_at": "2026-09-25T00:00:00Z", "content": "早先发起"},
        {"step_index": 1, "source": "MODEL", "type": "PLANNER_RESPONSE", "created_at": "2026-10-12T00:00:00Z", "content": "跨周期最终答复"},
    ])
    # Older main conversation with short user + short final assistant.
    older = _write_transcript(root, "conv-older", [
        {"step_index": 0, "source": "USER_EXPLICIT", "type": "USER_INPUT", "created_at": "2026-10-05T00:00:00Z", "content": "旧会话提问"},
        {"step_index": 1, "source": "MODEL", "type": "PLANNER_RESPONSE", "created_at": "2026-10-05T00:01:00Z", "content": "旧" * 100},
        {"step_index": 2, "source": "MODEL", "type": "PLANNER_RESPONSE", "created_at": "2026-10-05T00:02:00Z", "content": "旧会话结论"},
    ])
    # Newer main conversation with huge verbose intermediate assistant reply + final conclusion.
    newer = _write_transcript(root, "conv-newer", [
        {"step_index": 0, "source": "USER_EXPLICIT", "type": "USER_INPUT", "created_at": "2026-10-14T00:00:00Z", "content": "新会话提问"},
        {"step_index": 1, "source": "MODEL", "type": "PLANNER_RESPONSE", "created_at": "2026-10-14T00:01:00Z", "content": "过程" * 300},
        {"step_index": 2, "source": "MODEL", "type": "PLANNER_RESPONSE", "created_at": "2026-10-14T00:02:00Z", "content": "新会话结论"},
    ])
    import os
    os.utime(older, (100, 100))
    os.utime(newer, (200, 200))

    library, settings = DiaryLibrary(tmp_path / "lib"), Settings(tmp_path / "lib")
    source = Sources(settings, library, {"read_agy": True, "agy_data_roots": [str(root)], "session_char_limit": 200})
    docs = source._agy_sessions("2026-10-01T00:00:00+00:00", "2026-10-15T00:00:00+00:00", threading.Event())
    bodies = "\n".join(doc["body"] for doc in docs)
    assert "子代理输出" not in bodies
    assert "跨周期最终答复" in bodies
    assert "旧会话提问" in bodies and "新会话提问" in bodies
    assert "旧会话结论" in bodies and "新会话结论" in bodies
    assert any("已跳过 1 个无用户输入" in w for w in source.agy_warnings)
    assert any("200 字符" in w for w in source.agy_warnings)

    # Invalid budget configuration falls back with warning instead of crashing.
    bad_source = Sources(settings, library, {"read_codex": False, "read_agy": True, "agy_data_roots": [str(root)], "session_char_limit": True, "evidence_char_limit": -5})
    bundle = bad_source.collect({"kind": "development", "start": "2026-10-01T00:00:00+00:00", "end": "2026-10-15T00:00:00+00:00"}, threading.Event(), lambda _: None)
    assert any("session_char_limit 配置无效" in w for w in bundle["warnings"])
    assert any("evidence_char_limit 配置无效" in w for w in bundle["warnings"])


def wait_job(jobs, timeout=10):
    from PySide6.QtCore import QEventLoop, QTimer

    loop = QEventLoop()
    timer = QTimer()
    timer.setSingleShot(True)
    timer.timeout.connect(loop.quit)

    def on_change(state):
        if not state["pending"]:
            loop.quit()

    jobs.changed.connect(on_change)
    try:
        if jobs.state["pending"]:
            timer.start(timeout * 1000)
            loop.exec()
    finally:
        timer.stop()
        jobs.changed.disconnect(on_change)
    assert not jobs.state["pending"], f"Generation still pending after {timeout}s at {jobs.state['stage']}"


def test_job_failure_cancellation_and_duplicate_completion(qt_app, tmp_path):
    class Adapter:
        mode = "success"
        def generate(self, prompt, directory, cancelled, progress):
            if self.mode == "fail": raise DiaryError("controlled failure")
            if self.mode == "wait":
                cancelled.wait(3)
                raise DiaryError("任务已取消")
            return {"title": "生成", "body": "有依据的正文", "files": []}
    window = create_window({"staging_root": str(tmp_path)}, demo=True)
    adapter = Adapter()
    window.jobs.adapter = adapter
    request = {"kind": "personal", "start": "2026-09-01T00:00:00+08:00", "end": "2026-11-01T00:00:00+08:00"}
    job_id = window.jobs.submit(request)
    with pytest.raises(DiaryError): window.jobs.submit(request)
    wait_job(window.jobs)
    count = len(window.library.query(kind="personal"))
    window.jobs._commit({"job_id": job_id})
    assert len(window.library.query(kind="personal")) == count
    adapter.mode = "fail"
    window.jobs.submit(request)
    wait_job(window.jobs)
    assert "controlled failure" in window.jobs.state["error"]
    adapter.mode = "wait"
    window.jobs.submit(request)
    window.jobs.cancel()
    wait_job(window.jobs)
    assert "取消" in window.jobs.state["error"]
    window.close()





def test_conflict_copy_retries_without_duplicate(qt_app, tmp_path, monkeypatch):
    import ai_workbench.e_diary.library as module
    window = create_window({"data_root": str(tmp_path), "read_codex": False})
    window.new_entry()
    window.editor.body.setPlainText("original")
    assert window.editor.save()
    window.editor.body.setPlainText("copy")
    actual = module.atomic_json
    remaining = 2
    def fail_twice(path, value):
        nonlocal remaining
        if path.name == "record.json" and remaining:
            remaining -= 1
            raise OSError("temporary failure")
        return actual(path, value)
    monkeypatch.setattr(module, "atomic_json", fail_twice)
    window.editor.keep_draft()
    window.editor.keep_draft()
    assert sorted(item["body"] for item in window.library.query(kind="diary")) == ["copy", "original"]
    window.close()


def test_editor_retry_tracks_latest_persisted_draft(qt_app, tmp_path, monkeypatch):
    import ai_workbench.e_diary.library as module
    window = create_window({"data_root": str(tmp_path), "read_codex": False})
    window.new_entry()
    actual = module.atomic_json
    stage = {"journal": 1, "record": 2}
    def fail(path, value):
        key = "journal" if path.name == ".save-pending.json" else "record" if path.name == "record.json" else "other"
        if stage.get(key, 0):
            stage[key] -= 1
            raise OSError("temporary failure")
        return actual(path, value)
    monkeypatch.setattr(module, "atomic_json", fail)
    window.editor.body.setPlainText("first")
    assert not window.editor.save()
    window.editor.body.setPlainText("second")
    assert not window.editor.save()
    window.editor.body.setPlainText("third")
    assert window.editor.save()
    assert [item["body"] for item in window.library.query(kind="diary")] == ["third"]
    window.close()


def test_editor_retries_pending_new_diary_without_duplicate(qt_app, tmp_path, monkeypatch):
    import ai_workbench.e_diary.library as module
    window = create_window({"data_root": str(tmp_path), "read_codex": False})
    window.new_entry()
    window.editor.body.setPlainText("first")
    actual = module.atomic_json
    remaining = 2
    def fail_twice(path, value):
        nonlocal remaining
        if path.name == "record.json" and remaining:
            remaining -= 1
            raise OSError("temporary failure")
        return actual(path, value)
    monkeypatch.setattr(module, "atomic_json", fail_twice)
    assert not window.editor.save()
    window.editor.body.setPlainText("latest")
    assert window.editor.save()
    assert len(window.library.query(kind="diary")) == 1
    assert window.editor.record["body"] == "latest"
    window.close()


def test_native_diary_edit_theme_periods_and_runtime_persistence(qt_app, tmp_path):
    window = create_window({"data_root": str(tmp_path), "read_codex": False})
    window.show()
    window.new_entry()
    window.editor.title.setText("测试日记")
    window.editor.body.setPlainText("今天有一点疲惫。")
    window.editor.tags.setText("日常, 回顾")
    assert window.editor.save()
    entry_id = window.editor.record["id"]
    assert window.library.read(entry_id)["body"] == "今天有一点疲惫。"
    window.apply_theme("dark")
    assert Settings(tmp_path).data["theme"] == "dark"
    window.navigate("personal")
    assert window.list_heading.text() == "个人回顾"
    window.navigate("cycles")
    assert window.navigation["cycles"].isChecked()
    window.close()
    reopened = create_window({"data_root": str(tmp_path), "read_codex": False})
    assert reopened.library.read(entry_id)["title"] == "测试日记"
    reopened.close()


# Startup catch-up, using the real scheduler and controlled generation.
AT = datetime.fromisoformat("2026-11-05T14:00:00+08:00")
ANCHOR = "2026-10-14T09:00:00+08:00"


class CycleClock(datetime):
    """Freeze local wall time too, independently of the CI host timezone."""
    instant = AT

    @classmethod
    def now(cls, tz=None):
        value = cls.fromisoformat(cls.instant.isoformat())
        return value.astimezone(tz) if tz is not None else value

    def astimezone(self, tz=None):
        return self if tz is None else super().astimezone(tz)


def until(app, condition, seconds=3):
    deadline = time.monotonic() + seconds
    while not condition() and time.monotonic() < deadline:
        app.processEvents()
        QTest.qWait(5)
    assert condition()


@pytest.fixture
def catchup(qt_app, tmp_path, monkeypatch):
    import ai_workbench.e_diary.cycles as module

    monkeypatch.setattr(module, "datetime", CycleClock)
    monkeypatch.setattr("ai_workbench.e_diary.jobs.style_resources", lambda *args: ("", {}))

    class Generation:
        def __init__(self):
            self.requests = []
            self.fail = set()
            self.hold = set()
            self.release = threading.Event()

        def collect(self, request, cancelled, progress):
            self.requests.append(deepcopy(request))
            return {"start": request["start"], "end": request["end"],
                    "documents": [{"id": "fixture", "origin": "fixture", "body": "有日期的测试材料"}],
                    "warnings": []}

        def generate(self, prompt, directory, cancelled, progress):
            kind = self.requests[-1]["kind"]
            progress("测试正文生成中")
            while kind in self.hold and not self.release.wait(.005):
                if cancelled.is_set():
                    raise DiaryError("任务已取消")
            if kind in self.fail:
                raise DiaryError(kind + " controlled failure")
            return {"title": kind + " 补做报告", "body": "独立测试资料生成的正文", "files": []}

    windows = []

    def make():
        root = tmp_path / "private-fixture"
        settings = Settings(root)
        if not settings.path.exists():
            rules = deepcopy(settings.data["cycles"])
            for rule in rules.values():
                rule["anchor"] = ANCHOR
            settings.update(cycles=rules)
        window = create_window({"data_root": str(root), "read_codex": False,
                                "staging_root": str(tmp_path / "scratch")})
        generation = Generation()
        window.sources.collect = generation.collect
        window.jobs.adapter = generation
        windows.append(window)
        return window, generation

    yield make
    for window in windows:
        window.close()
        wait_job(window.jobs)
        window.close()
        window.deleteLater()
    qt_app.processEvents()


def test_overview_and_due_share_time_merge_and_blocking():
    settings = Settings()
    for rule in settings.data["cycles"].values():
        rule["anchor"] = ANCHOR
    cycles = Cycles(settings)
    before = datetime.fromisoformat("2026-10-21T08:59:59+08:00")
    assert cycles.due(before) is None
    assert cycles.overview(before)[0]["next_due"] == "2026-10-21T09:00:00+08:00"
    at = datetime.fromisoformat("2026-10-23T14:00:00+08:00")
    request = cycles.due(at)
    assert request == cycles.overview(at)[0]["request"]
    assert request["start"] == ANCHOR
    assert request["end"] == "2026-10-23T09:00:00+08:00"
    cycles.completed(request, False)
    assert cycles.overview(at)[0]["blocked"]
    assert cycles.due(at)["kind"] == "work"
    assert cycles.retry("development", at) == request
    cycles.completed(request, True)
    assert cycles.overview(at)[0]["next_due"] == "2026-10-30T09:00:00+08:00"
    assert cycles.overview(AT)[0]["request"]["start"] == request["end"]


def test_startup_drains_all_types_without_timer_delay_and_reopen_does_not_repeat(qt_app, catchup):
    window, generation = catchup()
    assert generation.requests == []  # Construction never starts model work synchronously.
    until(qt_app, lambda: len(window.library.query()) == 3 and not window.jobs.state["pending"])
    assert [r["kind"] for r in generation.requests] == ["development", "work", "personal"]
    for request in generation.requests:
        assert request["start"] == ANCHOR
        assert request["end"] == "2026-11-05T09:00:00+08:00"
    for _ in range(3):
        window.check_cycles()
        qt_app.processEvents()
    assert len(generation.requests) == 3
    assert window.cycles.due() is None
    window.close()
    reopened, second = catchup()
    qt_app.processEvents()
    reopened.check_cycles()
    assert second.requests == []
    assert len(reopened.library.query()) == 3


def test_pending_guards_and_typed_retry_survive_another_type_success(qt_app, catchup):
    window, generation = catchup()
    generation.fail.add("development")
    generation.hold.add("work")
    until(qt_app, lambda: len(generation.requests) == 2 and window.jobs.state["pending"])
    for _ in range(3):
        window.check_cycles()
    assert len(generation.requests) == 2
    assert not window.cycle_status.rows["development"]["retry"].isEnabled()
    assert not window.cycle_page.retry_buttons["development"].isEnabled()
    generation.release.set()
    until(qt_app, lambda: len(generation.requests) == 3 and not window.jobs.state["pending"])
    assert window.settings.data["cycles"]["development"]["last_end"] is None
    assert window.cycles.blocked == {"development"}
    assert "controlled failure" in window.cycle_status.rows["development"]["label"].text()
    generation.fail.clear()
    QTest.mouseClick(window.cycle_page.retry_buttons["development"], Qt.LeftButton)
    until(qt_app, lambda: len(window.library.query()) == 3 and not window.jobs.state["pending"])
    assert [r["kind"] for r in generation.requests] == ["development", "work", "personal", "development"]
    assert not window.cycles.blocked


def test_cancelled_type_retries_from_status_and_reopen_retries_failure(qt_app, catchup):
    window, generation = catchup()
    generation.hold.add("development")
    until(qt_app, lambda: len(generation.requests) == 1)
    window.jobs.cancel()
    until(qt_app, lambda: len(generation.requests) == 3 and not window.jobs.state["pending"])
    assert window.settings.data["cycles"]["development"]["last_end"] is None
    assert "取消" in window.cycle_status.rows["development"]["label"].text()
    generation.hold.clear()
    generation.fail.add("development")
    QTest.mouseClick(window.cycle_status.rows["development"]["retry"], Qt.LeftButton)
    until(qt_app, lambda: len(generation.requests) == 4 and not window.jobs.state["pending"])
    window.close()
    reopened, second = catchup()
    until(qt_app, lambda: len(reopened.library.query()) == 3 and not reopened.jobs.state["pending"])
    assert [r["kind"] for r in second.requests] == ["development"]


def test_status_is_global_preserves_editor_and_opens_exact_filtered_report(qt_app, catchup, monkeypatch):
    window, generation = catchup()
    window.show()
    window.new_entry()
    window.editor.body.setPlainText("自动补做期间继续写日记")
    until(qt_app, lambda: len(generation.requests) == 3 and not window.jobs.state["pending"])
    assert window.kind == "diary"
    assert window.editor.body.toPlainText() == "自动补做期间继续写日记"
    for page in ("sources", "cycles", "report", "settings", "diary"):
        window.navigate(page)
        assert window.cycle_status.isVisible()
    report = window.library.query(kind="work")[0]
    window.search.setText("无法匹配的筛选条件")
    window.month.setCurrentIndex(2)
    original_page = window.pages.currentWidget()
    original_filters = (window.search.text(), window.month.currentIndex())
    with monkeypatch.context() as patch:
        patch.setattr(window.editor, "save", lambda: False)
        QTest.mouseClick(window.cycle_status.rows["work"]["open"], Qt.LeftButton)
        assert window.pages.currentWidget() is original_page
        assert (window.search.text(), window.month.currentIndex()) == original_filters
    QTest.mouseClick(window.cycle_status.rows["work"]["open"], Qt.LeftButton)
    assert window.kind == "work"
    assert window.editor.record["id"] == report["id"]
    assert window.search.text() == "" and window.month.currentIndex() == 0
    assert window.list.currentItem().data(Qt.UserRole) == report["id"]


def test_close_before_first_event_does_not_start_catchup(qt_app, catchup):
    window, generation = catchup()
    window.close()
    qt_app.processEvents()
    assert generation.requests == []


def test_close_during_generation_cancels_without_starting_next_type(qt_app, catchup):
    window, generation = catchup()
    generation.hold.add("development")
    until(qt_app, lambda: len(generation.requests) == 1)
    window.close()
    wait_job(window.jobs)
    qt_app.processEvents()
    assert [r["kind"] for r in generation.requests] == ["development"]
    assert window.settings.data["cycles"]["development"]["last_end"] is None


def test_manual_generation_does_not_replace_automatic_result_link(qt_app, catchup):
    window, generation = catchup()
    until(qt_app, lambda: len(generation.requests) == 3 and not window.jobs.state["pending"])
    result = deepcopy(window.cycle_status.results["work"])
    window.jobs.submit({"kind": "work", "start": ANCHOR, "end": AT.isoformat()})
    wait_job(window.jobs)
    assert window.cycle_status.results["work"] == result


def test_later_failure_retains_previously_completed_report_link(qt_app, catchup, monkeypatch):
    window, generation = catchup()
    until(qt_app, lambda: len(generation.requests) == 3 and not window.jobs.state["pending"])
    completed_id = window.cycle_status.results["development"]["entry_id"]

    class Later(CycleClock):
        instant = AT + timedelta(days=8)

    monkeypatch.setattr("ai_workbench.e_diary.cycles.datetime", Later)
    generation.fail.add("development")
    window.check_cycles()
    until(qt_app, lambda: len(generation.requests) == 5 and not window.jobs.state["pending"])
    assert window.cycle_status.results["development"]["entry_id"] == completed_id
    assert not window.cycle_status.rows["development"]["open"].isHidden()
    assert not window.cycle_status.rows["development"]["retry"].isHidden()


@pytest.mark.parametrize("config", [{}, {"prose_path": ""}, {"prose_path": "   "}])
def test_default_prose_is_available_without_external_configuration(config):
    text, hashes = style_resources(config)
    assert "# Prose Discipline" in text
    assert "Concision is a consequence of relevance" in text
    assert len(hashes) == 1


def test_missing_custom_prose_does_not_silently_fall_back(tmp_path):
    with pytest.raises(DiaryError, match="写作资源缺失"):
        style_resources({"prose_path": str(tmp_path / "missing.md")})


def test_preferences_can_save_builtin_prose(qt_app, tmp_path):
    from ai_workbench.e_diary.pages import Preferences
    settings = Settings()
    config = {key: str(tmp_path / key) for key in ("codex_cli", "zf_root", "staging_root")}
    widget = Preferences(settings, config, lambda _: None)
    try:
        widget.fields["prose_path"].setText("")
        widget.save()
        assert settings.data["runtime"]["prose_path"] == ""
        assert "Prose Discipline" in style_resources(config)[0]
        widget.fields["prose_path"].setText("relative.md")
        widget.save()
        assert settings.data["runtime"]["prose_path"] == ""
        assert "绝对路径" in widget.message.text()
    finally:
        widget.close()


def test_writing_skills_enter_each_generation_prompt(tmp_path):
    from ai_workbench.e_diary.settings import writing_skill_resources
    root = tmp_path / "workspace"
    files = {
        "skills/internal/content/speaking-like-a-man/SKILL.md": "MAN entry",
        "skills/internal/content/speaking-like-a-man/references/shared-expression.md": "shared rules",
        "skills/internal/content/speaking-like-a-man/references/scenarios/retrospective.md": "retrospective rules",
        "skills/internal/productivity/cover-it/SKILL.md": "COVER entry",
        "skills/internal/productivity/cover-it/references/scenarios/work-review.md": "cover supplement",
        "skills/internal/content/speaking-like-a-man/references/scenarios/learning.md": "learning rules",
        "skills/internal/content/speaking-like-a-man/references/scenarios/troubleshooting.md": "troubleshooting rules",
        "skills/internal/content/speaking-like-a-man/references/scenarios/experiment-reports.md": "experiment rules",
    }
    for name, body in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body, encoding="utf-8")
    for kind in ("development", "work", "personal", "report"):
        style, hashes = writing_skill_resources({"writing_skills_root": str(root)}, kind)
        prompt = GenerationJobs._prompt(None, {"kind": kind, "start": "2026-01-01", "end": "2026-01-02"}, {"documents": []}, style)
        assert "MAN entry" in prompt and "shared rules" in prompt
        assert ("COVER entry" in prompt) == (kind != "report")
        assert len(hashes) == (2 if kind == "report" else 5)
    report_style, report_hashes = writing_skill_resources({"writing_skills_root": str(root)}, "report", scenario_text="阶段回顾")
    assert "COVER entry" in report_style and len(report_hashes) == 5
    mixed, hashes = writing_skill_resources({"writing_skills_root": str(root)}, "work", scenario_text="讲解并排查，编写实验报告")
    assert all(value in mixed for value in ("learning rules", "troubleshooting rules", "experiment rules"))
    assert len(hashes) == 8
    (root / "skills/internal/productivity/cover-it/references/scenarios/work-review.md").unlink()
    with pytest.raises(DiaryError, match="写作技能资源不可读取"):
        writing_skill_resources({"writing_skills_root": str(root)}, "work")
    warnings = []
    assert writing_skill_resources({}, "work", warnings) == ("", {})
    assert warnings
    with pytest.raises(DiaryError, match="写作技能目录无效"):
        writing_skill_resources({"writing_skills_root": str(tmp_path / "missing")}, "work")
    warnings = []
    assert writing_skill_resources({"source_roots": [str(root)]}, "work", warnings) == ("", {})
    oversized = root / "skills/internal/content/speaking-like-a-man/SKILL.md"
    oversized.write_text("x" * 250_001, encoding="utf-8")
    with pytest.raises(DiaryError, match="超过读取预算"):
        writing_skill_resources({"writing_skills_root": str(root)}, "work")


@pytest.mark.parametrize("same_shared", [True, False])
def test_generation_passes_installed_skills_to_provider(tmp_path, qt_app, monkeypatch, same_shared):
    from ai_workbench.e_diary.library import digest
    root, settings, library, sources, request = directory_fixture(tmp_path)
    (root / "notes.md").write_text("合成实验进展", encoding="utf-8")
    skills = tmp_path / "skill-root"
    for name, text in {
        "skills/internal/content/speaking-like-a-man/SKILL.md": "MAN-INTEGRATION-MARKER",
        "skills/internal/content/speaking-like-a-man/references/shared-expression.md": "SHARED-INTEGRATION-MARKER",
        "skills/internal/content/speaking-like-a-man/references/scenarios/retrospective.md": "RETROSPECTIVE-INTEGRATION-MARKER",
        "skills/internal/productivity/cover-it/SKILL.md": "COVER-INTEGRATION-MARKER",
        "skills/internal/productivity/cover-it/references/scenarios/work-review.md": "SUPPLEMENT-INTEGRATION-MARKER",
    }.items():
        path = skills / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    mirror = "SHARED-INTEGRATION-MARKER" if same_shared else "OTHER-SHARED-MARKER"
    monkeypatch.setattr("ai_workbench.e_diary.jobs.style_resources", lambda *args: ("prose\n\nuser-style 资源（shared/0/shared-expression.md）：\n" + mirror, {"user-style/shared/0/shared-expression.md": digest(mirror)}))
    class Adapter:
        def generate(self, prompt, directory, cancelled, progress):
            self.prompt = prompt
            return {"title": "合成回顾", "body": "实验继续进行。"}
    adapter = Adapter()
    config = {"data_root": str(library.root), "staging_root": str(tmp_path / "scratch"), "writing_skills_root": str(skills), "style_shared_roots": [str(skills / "skills/internal/content/speaking-like-a-man/references")]}
    jobs = GenerationJobs(adapter, sources, library, settings, Reports(settings), Cycles(settings), config)
    jobs.submit({**request, "comparison": True})
    wait_job(jobs)
    assert jobs.state["error"] is None
    for marker in ("MAN-INTEGRATION-MARKER", "SHARED-INTEGRATION-MARKER", "RETROSPECTIVE-INTEGRATION-MARKER", "COVER-INTEGRATION-MARKER", "SUPPLEMENT-INTEGRATION-MARKER"):
        assert marker in adapter.prompt
    saved = library.read(jobs.state["entry_id"])
    assert len(saved["provenance"]["style_fingerprints"]) == (5 if same_shared else 6)
    assert adapter.prompt.count("SHARED-INTEGRATION-MARKER") == 1
    assert ("OTHER-SHARED-MARKER" in adapter.prompt) == (not same_shared)
    assert any("共享规则内容不同" in warning for warning in saved["provenance"]["warnings"]) == (not same_shared)
