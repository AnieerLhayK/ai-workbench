"""Opt-in Antigravity CLI (agy) generation adapter shared by e-Chatter and e-Diary."""
from __future__ import annotations

import json
import os
from pathlib import Path
import queue
import shutil
import subprocess
import tempfile
import threading
import time

from .codex import SCHEMA, reply_prefix
from .files import ChatterError


DENY_SETTINGS = {
    "permissions": {
        "deny": [
            "command(*)",
            "file(*)",
            "read(*)",
            "write(*)",
            "edit(*)",
            "shell(*)",
            "mcp(*)",
        ]
    }
}

NO_TOOLS_GUARD = (
    "Do not invoke any tools, read files, search the web, or run commands. "
    "Use only the supplied input and return only valid JSON matching the required schema."
)


def confirm_submission(material):
    """Ask on the Qt thread for this request only. Never persist consent."""
    from PySide6.QtWidgets import QApplication, QMessageBox

    choice = QMessageBox.warning(
        QApplication.activeWindow(), "确认本次发送至 Antigravity CLI",
        f"本次会发送{material}。发送前无法核验工具是否已完全禁用。"
        "即使设置了拒绝权限，发现工具调用时也可能已经执行，且会话可能留存。"
        "如需严格隔离，请取消并改用 Codex 或支持的 DeepSeek Harness。是否仍要发送？",
        QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
        QMessageBox.StandardButton.Cancel,
    )
    return choice == QMessageBox.StandardButton.Yes


def executable(cli=None) -> str:
    if cli:
        path = Path(cli)
        if not path.is_absolute() or not path.is_file():
            raise ChatterError("指定的 Antigravity CLI（agy）入口不存在，请检查路径")
        return str(path)
    found = shutil.which("agy.exe") or shutil.which("agy.cmd") or shutil.which("agy")
    if not found:
        raise ChatterError("未找到本机 Antigravity CLI（agy）入口，请先安装或在设置中指定路径")
    return found


def _creationflags() -> int:
    return getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0


def _terminate(process: subprocess.Popen) -> None:
    if process.poll() is not None:
        return
    try:
        if os.name == "nt":
            subprocess.run(
                ["taskkill", "/PID", str(process.pid), "/T", "/F"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=_creationflags(),
                timeout=15,
            )
        else:
            process.kill()
        process.wait(timeout=15)
    except Exception:
        pass


def parse_models(output: str) -> list[dict]:
    models = []
    seen = set()
    for line in output.splitlines():
        if "\t" not in line:
            continue
        model_id, name = line.split("\t", 1)
        model_id, name = model_id.strip(), name.strip()
        if not model_id or model_id in seen:
            continue
        seen.add(model_id)
        models.append({"id": model_id, "name": name or model_id, "default": not models, "efforts": []})
    return models


def _clean_conversation(exe: str, conversation_id: str) -> bool:
    if not conversation_id:
        return True
    try:
        completed = subprocess.run(
            [exe, "conversations", "clean", "-y", conversation_id],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=_creationflags(),
            timeout=20,
        )
        return completed.returncode == 0
    except Exception:
        return False


class Agy:
    def __init__(
        self,
        root=None,
        cli=None,
        *,
        output_schema=None,
        persist_session=False,
        transient_root=None,
        writing_policy=None,
    ):
        self.root = Path(root) if root else None
        self.cli = cli or None
        self.output_schema = output_schema
        self.persist_session = bool(persist_session)
        self.transient_root = Path(transient_root) if transient_root else None
        self.writing_policy = writing_policy
        self.lock = threading.RLock()
        self.jobs: set[subprocess.Popen] = set()
        self._login_process: subprocess.Popen | None = None

    def _exe(self) -> str:
        return executable(self.cli)

    def account(self, cancelled=None) -> dict:
        if cancelled is not None and cancelled.is_set():
            raise ChatterError("请求已取消")
        try:
            exe = self._exe()
        except ChatterError as error:
            return {"connected": False, "label": str(error), "models": []}
        try:
            status = subprocess.run(
                [exe, "login", "--status"],
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                creationflags=_creationflags(),
                timeout=20,
            )
        except (OSError, subprocess.TimeoutExpired):
            return {"connected": False, "label": "无法检查 Antigravity CLI 登录状态", "models": []}
        if status.returncode != 0:
            return {"connected": False, "label": "Antigravity CLI 尚未登录，请先完成登录", "models": []}
        if cancelled is not None and cancelled.is_set():
            raise ChatterError("请求已取消")
        timed_out = False
        models = []
        for attempt in range(2):
            if cancelled is not None and cancelled.is_set():
                raise ChatterError("请求已取消")
            try:
                listed = subprocess.run(
                    [exe, "models"],
                    stdin=subprocess.DEVNULL,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    creationflags=_creationflags(),
                    timeout=25,
                )
            except subprocess.TimeoutExpired:
                timed_out = True
                if attempt == 0:
                    continue
                return {"connected": False, "label": "已登录，但拉取模型列表超时，请点击刷新重试", "models": []}
            except OSError:
                return {"connected": False, "label": "已登录，但无法启动模型列表查询", "models": []}
            if listed.returncode == 0:
                models = parse_models(listed.stdout)
                if models:
                    return {"connected": True, "label": f"Antigravity CLI 已连接（{len(models)} 个可用模型）", "models": models}
                break
            err_text = (listed.stderr or "").lower()
            if "timed out" in err_text or "timeout" in err_text:
                timed_out = True
                if attempt == 0:
                    continue
                break
            break
        if timed_out:
            return {"connected": False, "label": "已登录，但拉取模型列表超时，请点击刷新重试", "models": []}
        return {"connected": False, "label": "未能获取 Antigravity 可用模型列表，请点击刷新重试", "models": []}

    def authenticate(self, action: str, **values) -> dict:
        if action not in ("login", "cancel", "logout"):
            raise ChatterError("未知认证操作")
        exe = self._exe()
        if action == "cancel":
            with self.lock:
                proc, self._login_process = self._login_process, None
            if proc is not None:
                _terminate(proc)
            return {"cancelled": True}
        if action == "logout":
            with self.lock:
                proc, self._login_process = self._login_process, None
            if proc is not None:
                _terminate(proc)
            try:
                result = subprocess.run(
                    [exe, "logout"],
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    creationflags=_creationflags(),
                    timeout=20,
                )
            except (OSError, subprocess.TimeoutExpired) as error:
                raise ChatterError("Antigravity 退出登录失败，请稍后重试") from error
            if result.returncode != 0:
                raise ChatterError("Antigravity 退出登录失败，请稍后重试")
            return {"connected": False}
        with self.lock:
            if self._login_process is not None and self._login_process.poll() is None:
                return {"pending": True}
            try:
                self._login_process = subprocess.Popen(
                    [exe, "login"],
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    creationflags=_creationflags(),
                )
            except OSError as error:
                raise ChatterError("无法启动 Antigravity 登录流程") from error
        return {"pending": True}

    def _build_prompt(self, request: dict) -> str:
        payload = request["payload"]
        if self.writing_policy is not None:
            policy = self.writing_policy
            body = payload["user"] if isinstance(payload, dict) and isinstance(payload.get("user"), str) else json.dumps(payload, ensure_ascii=False)
        else:
            policy_root = Path(__file__).with_name("resources")
            policy = (policy_root / "policy.md").read_text(encoding="utf-8")
            role = payload.get("role", "chat")
            if role != "chat":
                policy += "\n\n" + (policy_root / "skills" / role / "SKILL.md").read_text(encoding="utf-8")
            body = json.dumps(payload, ensure_ascii=False)
        return f"{policy}\n\n{NO_TOOLS_GUARD}\n\n{body}"

    def generate(self, request: dict, cancelled, emit) -> dict:
        if cancelled.is_set():
            raise ChatterError("生成已取消，未保存不完整结果")
        exe = self._exe()
        execution = request.get("execution") or {}
        model = execution.get("model") or request.get("model")
        if not model:
            raise ChatterError("未指定 Antigravity 模型，请在设置中选择模型")
        base = self.transient_root or self.root
        if base is not None:
            base.mkdir(parents=True, exist_ok=True)
        temp = tempfile.TemporaryDirectory(prefix="agy-run-", dir=str(base) if base is not None else None)
        process = None
        conversation_id = ""
        try:
            workdir = Path(temp.name)
            schema_path = workdir / "schema.json"
            settings_path = workdir / "settings.json"
            schema_path.write_text(json.dumps(self.output_schema or SCHEMA, ensure_ascii=False), encoding="utf-8")
            settings_path.write_text(json.dumps(DENY_SETTINGS, ensure_ascii=False), encoding="utf-8")
            command = [
                exe,
                "--model",
                model,
                "--no-server",
                "--disable-slash-commands",
                "--input-format",
                "stream-json",
                "--output-format",
                "stream-json",
                "--json-schema",
                str(schema_path),
                "--settings",
                str(settings_path),
                "--print-timeout",
                "900s",
            ]
            if execution.get("effort"):
                command += ["--effort", execution["effort"]]
            process = subprocess.Popen(
                command,
                cwd=str(workdir),
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace",
                creationflags=_creationflags(),
            )
            with self.lock:
                self.jobs.add(process)
            events: queue.Queue = queue.Queue()

            def read_stdout():
                try:
                    assert process.stdout is not None
                    for line in process.stdout:
                        line = line.strip()
                        if not line:
                            continue
                        try:
                            events.put(json.loads(line))
                        except ValueError:
                            continue
                finally:
                    events.put(None)

            def drain_stderr():
                assert process.stderr is not None
                for _ in process.stderr:
                    pass

            reader = threading.Thread(target=read_stdout, daemon=True)
            drainer = threading.Thread(target=drain_stderr, daemon=True)
            reader.start()
            drainer.start()

            prompt = self._build_prompt(request)
            assert process.stdin is not None
            try:
                process.stdin.write(json.dumps({"event": "user", "message": {"content": prompt}}, ensure_ascii=False) + "\n")
                process.stdin.flush()
                process.stdin.close()
            except OSError as error:
                raise ChatterError("无法向 Antigravity CLI 提交请求") from error

            streamed = ""
            actual_model = model
            seen_conversation_ids: list[str] = []

            def record_conversation_id(value):
                nonlocal conversation_id
                if not value or not isinstance(value, str):
                    return
                conversation_id = value
                if value not in seen_conversation_ids:
                    seen_conversation_ids.append(value)
                if request.get("execution") is not None:
                    request["execution"]["conversation_id"] = conversation_id
                    request["execution"]["conversation_ids"] = list(seen_conversation_ids)

            deadline = time.monotonic() + 900
            while time.monotonic() < deadline:
                if cancelled.is_set():
                    _terminate(process)
                    raise ChatterError("生成已取消，未保存不完整结果")
                try:
                    message = events.get(timeout=0.2)
                except queue.Empty:
                    continue
                if message is None:
                    try:
                        code = process.wait(timeout=1)
                    except subprocess.TimeoutExpired:
                        code = None
                    detail = f"（退出码 {code}）" if code is not None else ""
                    raise ChatterError(f"Antigravity CLI 在返回结果前提前结束{detail}，请检查登录和网络")
                kind = message.get("event")
                if kind == "init":
                    record_conversation_id(message.get("conversation_id"))
                    init_model = (message.get("init") or {}).get("model")
                    if init_model:
                        actual_model = init_model
                elif kind == "step_update":
                    update = message.get("step_update") or {}
                    record_conversation_id(update.get("conversation_id"))
                    if update.get("step_type") == "tool":
                        _terminate(process)
                        raise ChatterError("Antigravity 触发了应用范围之外的工具，结果未提交")
                    if update.get("step_type") == "agent_response" and update.get("text_delta"):
                        streamed += update["text_delta"]
                        emit(reply_prefix(streamed))
                elif kind == "result":
                    res = message.get("result") or {}
                    record_conversation_id(res.get("conversation_id"))
                    if res.get("status") != "SUCCESS":
                        raise ChatterError("Antigravity 未完成请求，请检查登录、额度和模型配置")
                    if request.get("execution") is not None:
                        request["execution"]["actual_model"] = actual_model
                    structured = res.get("structured_output")
                    if isinstance(structured, dict):
                        return structured
                    raw = res.get("response") or streamed
                    try:
                        parsed = json.loads(raw)
                    except ValueError as error:
                        raise ChatterError("Antigravity 返回格式无效，未提交结果") from error
                    if not isinstance(parsed, dict):
                        raise ChatterError("Antigravity 返回格式无效，未提交结果")
                    return parsed
            _terminate(process)
            raise ChatterError("Antigravity 生成超时，已有记录已保留")
        finally:
            if process is not None:
                _terminate(process)
                with self.lock:
                    self.jobs.discard(process)
                for stream in (process.stdin, process.stdout, process.stderr):
                    try:
                        if stream and not stream.closed:
                            stream.close()
                    except OSError:
                        pass
            if seen_conversation_ids and request.get("execution") is not None:
                request["execution"]["conversation_id"] = conversation_id
                request["execution"]["conversation_ids"] = list(seen_conversation_ids)
            if seen_conversation_ids and not self.persist_session:
                cleaned_all = all(bool(_clean_conversation(exe, cid)) for cid in seen_conversation_ids)
                if request.get("execution") is not None:
                    request["execution"]["conversation_cleaned"] = cleaned_all
            try:
                temp.cleanup()
            except OSError:
                pass

    def close(self) -> None:
        with self.lock:
            processes = list(self.jobs)
            if self._login_process is not None:
                processes.append(self._login_process)
                self._login_process = None
            self.jobs.clear()
        for proc in processes:
            _terminate(proc)
