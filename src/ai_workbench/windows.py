"""Windows process identity and the two concrete launch/stop implementations."""
import json
import os
import re
import subprocess
import shlex
import shutil
from dataclasses import dataclass
from pathlib import Path
from datetime import datetime, timezone

# Allow the provider's 180-second graceful drain plus CLI initialization.
HERMES_STOP_COMMAND_TIMEOUT = 240

HIDDEN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
DETACHED = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)


@dataclass(frozen=True)
class Identity:
    pid: int
    created: str
    executable: str
    command: str
    parent_pid: int = 0

    @classmethod
    def from_row(cls, row):
        return cls(int(row["ProcessId"]), str(row["CreationDate"]), row.get("ExecutablePath") or "",
                   row.get("CommandLine") or "", int(row.get("ParentProcessId") or 0))


def canonical(path: str) -> str:
    return os.path.normcase(str(Path(path).resolve()))


def creation_seconds(value: str) -> float:
    if value.startswith("/Date("):
        return int(value.split("(", 1)[1].split(")", 1)[0]) / 1000
    return datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()


def command_arguments(command: str) -> list[str]:
    if os.name != "nt":
        return shlex.split(command)
    import ctypes
    from ctypes import wintypes
    count = ctypes.c_int()
    shell = ctypes.WinDLL("shell32", use_last_error=True)
    shell.CommandLineToArgvW.argtypes = [wintypes.LPCWSTR, ctypes.POINTER(ctypes.c_int)]
    shell.CommandLineToArgvW.restype = ctypes.POINTER(wintypes.LPWSTR)
    argv = shell.CommandLineToArgvW(command, ctypes.byref(count))
    if not argv:
        return []
    try:
        return [argv[i] for i in range(count.value)]
    finally:
        kernel = ctypes.WinDLL("kernel32")
        kernel.LocalFree.argtypes = [wintypes.HLOCAL]
        kernel.LocalFree(ctypes.cast(argv, wintypes.HLOCAL))


class WindowsProcesses:
    def __init__(self, config: dict):
        self.config = config

    def _scheduled_hermes(self, tool: str) -> bool:
        return tool == "hermes" and self.config.get("hermes_launch_mode") == "scheduled_task"

    def _query(self, script: str) -> list[Identity]:
        result = subprocess.run(
            [shutil.which("pwsh.exe") or "powershell.exe", "-NoProfile", "-NonInteractive", "-Command", "[Console]::OutputEncoding=[System.Text.Encoding]::UTF8; " + script],
            capture_output=True, encoding="utf-8-sig", errors="replace", timeout=12, creationflags=HIDDEN,
        )
        if result.returncode:
            raise RuntimeError("无法读取本机进程状态")
        rows = json.loads(result.stdout.strip() or "[]")
        if isinstance(rows, dict):
            rows = [rows]
        return [Identity.from_row(row) for row in rows]

    def identity(self, pid: int) -> Identity | None:
        rows = self._query(f"Get-CimInstance Win32_Process -Filter 'ProcessId = {int(pid)}' | Select-Object ProcessId,ParentProcessId,CreationDate,ExecutablePath,CommandLine | ConvertTo-Json -Compress")
        return rows[0] if rows else None

    def matches(self, tool: str, identity: Identity) -> bool:
        command = identity.command.replace("\\", "/")
        executable = canonical(identity.executable) if identity.executable else ""
        if tool == "commander":
            return executable == canonical(self.config["node"]) and bool(re.search(
                r"@wonderwhy-er/desktop-commander/dist/index\.js[\"']?\s+remote(?:\s|$)", command,
            ))
        # Windows venv launchers create a base-interpreter child. The module
        # command plus the profile PID record disambiguates that child.
        configured_python = Path(self.config["hermes_pythonw"])
        base_python = configured_python.parent.parent / "pyvenv.cfg"
        allowed = {canonical(str(configured_python))}
        if base_python.is_file():
            for line in base_python.read_text(encoding="utf-8").splitlines():
                if line.startswith("home = "):
                    home = Path(line.partition(" = ")[2])
                    allowed.update(canonical(str(home / name)) for name in ("python.exe", "pythonw.exe"))
        actual = command_arguments(identity.command)
        module_command = actual[1:] == ["-m", "hermes_cli.main", "gateway", "run"]
        launcher = self.config.get("hermes_exe")
        launcher_command = False
        if self.config.get("hermes_launch_mode") == "launcher" and launcher:
            direct = len(actual) == 3 and canonical(actual[0]) == canonical(str(launcher)) and actual[1:] == ["gateway", "run"]
            trampoline = (len(actual) == 5 and actual[1] == "-I"
                          and canonical(actual[2]) == canonical(str(launcher)) and actual[3:] == ["gateway", "run"])
            launcher_command = direct or trampoline
            allowed.add(canonical(str(launcher)))
            expected = self.config.get("hermes_runtime_argv")
            if isinstance(expected, list) and expected:
                if actual and canonical(actual[0]) == canonical(expected[0]) and actual[1:] == expected[1:]:
                    launcher_command = True
                    allowed.add(canonical(expected[0]))
        return (module_command or launcher_command) and executable in allowed and self._hermes_record_matches(identity)

    def _hermes_record_matches(self, identity: Identity) -> bool:
        from .storage import read_json
        return self._hermes_identity_matches_record(
            identity, read_json(Path(self.config["hermes_home"]) / "gateway.pid")
        )

    @staticmethod
    def _hermes_identity_matches_record(identity: Identity, record: dict) -> bool:
        if record.get("pid") != identity.pid:
            return False
        expected_start = record.get("start_time")
        if expected_start is not None:
            try:
                actual_start = round(creation_seconds(identity.created) * 100)
                if abs(actual_start - int(expected_start)) > 1:
                    return False
            except (ValueError, TypeError, OverflowError):
                return False
        # A matching current command and the current profile's PID record
        # permit the base-interpreter child; never adopt another profile.
        return record.get("kind") == "hermes-gateway"

    def discover(self, tool: str) -> Identity | None:
        if self._scheduled_hermes(tool):
            from .storage import read_json
            record = read_json(Path(self.config["hermes_home"]) / "gateway.pid")
            pid = record.get("pid")
            if type(pid) is not int or pid <= 0 or type(record.get("start_time")) is not int:
                return None
            identity = self.identity(pid)
            # Session 0 hides the image and command line from a standard user.
            # The restricted profile's PID and creation time identify its gateway.
            if identity and self._hermes_identity_matches_record(identity, record):
                if not identity.executable or canonical(identity.executable) == canonical(self.config["hermes_pythonw"]):
                    return identity
            return None
        pattern = "@wonderwhy-er.*desktop-commander.*index\\.js.*remote" if tool == "commander" else "gateway\\s+run"
        rows = self._query("Get-CimInstance Win32_Process | Where-Object { $_.Name -match '^(node|python|pythonw|hermes)\\.exe$' -and $_.CommandLine -match '" + pattern + "' } | Select-Object ProcessId,ParentProcessId,CreationDate,ExecutablePath,CommandLine | ConvertTo-Json -Compress")
        matches = [row for row in rows if self.matches(tool, row)]
        if tool == "commander":
            parents = {row.pid: row for row in matches}
            matches = [
                row for row in matches
                if not self._commander_threadpool_child(row, parents.get(row.parent_pid))
            ]
        if tool == "hermes":
            recorded = [row for row in matches if self._hermes_record_matches(row)]
            if recorded:
                matches = recorded
        if len(matches) > 1:
            raise RuntimeError("检测到多个匹配实例，无法安全选择控制目标")
        return matches[0] if matches else None

    @staticmethod
    def _commander_threadpool_child(child: Identity, parent: Identity | None) -> bool:
        if parent is None:
            return False
        try:
            if creation_seconds(parent.created) > creation_seconds(child.created):
                return False
        except (ValueError, TypeError, OverflowError, OSError):
            return False
        args = command_arguments(child.command)
        parent_args = command_arguments(parent.command)
        return (
            len(args) >= 4 and len(parent_args) >= 3
            and f"--desktop-commander-threadpool-launcher-pid={parent.pid}" in args[3:]
            and canonical(args[1]) == canonical(parent_args[1])
        )

    def launch(self, tool: str) -> subprocess.Popen | None:
        if self._scheduled_hermes(tool):
            result = subprocess.run(
                ["schtasks.exe", "/Run", "/TN", self.config["hermes_task_name"]],
                capture_output=True, timeout=15, creationflags=HIDDEN,
            )
            if result.returncode:
                raise RuntimeError(f"无法启动 Hermes 计划任务（退出码 {result.returncode}）")
            return None  # The scheduler owns the process. Observe the bound profile for readiness.
        if tool == "commander":
            command = f'"{os.environ.get("COMSPEC", "cmd.exe")}" /d /s /c ""{self.config["npx"]}" -y @wonderwhy-er/desktop-commander@latest remote"'
            env = dict(os.environ)
            if any(env.get(name) for name in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy")):
                # Modern Node fetch requires opt-in to honor inherited proxies.
                env.setdefault("NODE_USE_ENV_PROXY", "1")
            return subprocess.Popen(command, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, creationflags=HIDDEN | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0))
        env = dict(os.environ, HERMES_HOME=self.config["hermes_home"], PYTHONUTF8="1", PYTHONIOENCODING="utf-8", HERMES_GATEWAY_DETACHED="1", VIRTUAL_ENV=str(Path(self.config["hermes_pythonw"]).parent.parent))
        if self.config.get("hermes_launch_mode") == "launcher":
            command = [self.config["hermes_exe"], "gateway", "run"]
            env["HERMES_DISABLE_LAZY_INSTALLS"] = "1"
            for variable in ("VIRTUAL_ENV", "PYTHONPATH", "PYTHONHOME"):
                env.pop(variable, None)
        else:
            command = [self.config["hermes_pythonw"], "-m", "hermes_cli.main", "gateway", "run"]
        return subprocess.Popen(command, cwd=self.config["hermes_home"], env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=HIDDEN | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0))

    def kill_exact(self, identity: Identity) -> None:
        current = self.identity(identity.pid)
        if current != identity:
            raise RuntimeError("进程身份已变化，未执行停止")
        result = subprocess.run(["taskkill.exe", "/PID", str(identity.pid), "/T", "/F"], capture_output=True, creationflags=HIDDEN, timeout=15)
        if result.returncode and self.identity(identity.pid) is not None:
            raise RuntimeError("目标进程未能停止")

    def stop(self, tool: str, identity: Identity) -> None:
        if self._scheduled_hermes(tool):
            from .storage import atomic_json, read_json
            root = Path(self.config["hermes_home"])
            record = read_json(root / "gateway.pid")
            if self.identity(identity.pid) != identity or not self._hermes_identity_matches_record(identity, record):
                raise RuntimeError("进程身份已变化，未执行停止")
            if type(record.get("start_time")) is not int:
                raise RuntimeError("Hermes 计划任务未记录进程启动时间")
            atomic_json(root / ".gateway-planned-stop.json", {
                "target_pid": identity.pid, "target_start_time": record["start_time"],
                "stopper_pid": os.getpid(), "written_at": datetime.now(timezone.utc).isoformat(),
            })
            self._wait_for_scheduled_task_ready()
            return
        if self.identity(identity.pid) != identity or not self.matches(tool, identity):
            raise RuntimeError("进程身份已变化，未执行停止")
        if tool == "commander":
            self.kill_exact(identity)
        else:
            env = dict(os.environ, HERMES_HOME=self.config["hermes_home"], PYTHONIOENCODING="utf-8",
                       HERMES_DISABLE_LAZY_INSTALLS="1")
            try:
                result = subprocess.run([self.config["hermes_exe"], "gateway", "stop"], cwd=self.config["hermes_home"], env=env, capture_output=True, timeout=HERMES_STOP_COMMAND_TIMEOUT, creationflags=HIDDEN)
            except subprocess.TimeoutExpired:
                # The command may have completed its stop before a helper timed out.
                if self.identity(identity.pid) is None:
                    return
                raise RuntimeError(f"Hermes 停止命令超时（{HERMES_STOP_COMMAND_TIMEOUT} 秒）；请核对后台状态后重试") from None
            if result.returncode and self.identity(identity.pid) is not None:
                raise RuntimeError(f"Hermes 停止命令失败（退出码 {result.returncode}）")

    def _wait_for_scheduled_task_ready(self) -> None:
        script = """
$ErrorActionPreference = 'Stop'
$path = $env:MUTI_AI_HERMES_TASK
$split = $path.LastIndexOf([char]92)
$folder = if ($split -gt 0) { $path.Substring(0, $split) } else { '\\' }
$name = $path.Substring($split + 1)
$scheduler = New-Object -ComObject 'Schedule.Service'
$scheduler.Connect()
$tasks = $scheduler.GetFolder($folder)
$deadline = [DateTime]::UtcNow.AddSeconds([int]$env:MUTI_AI_HERMES_STOP_SECONDS)
do {
    $state = $tasks.GetTask($name).State
    if ($state -eq 3) { exit 0 }
    if ($state -notin 2,4) { exit 1 }
    Start-Sleep -Milliseconds 250
} while ([DateTime]::UtcNow -lt $deadline)
exit 1
"""
        result = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
            env=dict(os.environ, MUTI_AI_HERMES_TASK=self.config["hermes_task_name"],
                     MUTI_AI_HERMES_STOP_SECONDS=str(HERMES_STOP_COMMAND_TIMEOUT)),
            capture_output=True, timeout=HERMES_STOP_COMMAND_TIMEOUT + 5, creationflags=HIDDEN,
        )
        if result.returncode:
            raise RuntimeError("Hermes 计划任务尚未退出，暂时无法重新启动")
