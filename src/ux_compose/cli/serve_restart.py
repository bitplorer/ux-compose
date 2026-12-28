"""One-shot Channel restart for a running ``serve dev``.

Not a clock. Not a sticky flag. ``uxcompose serve restart-channel``
writes a one-run token into ``.uxcompose-serve-dev.restart``, which the
origin polls. The origin replaces only the channel worker and writes that
token with ``started``, then ``ok`` or ``fail <why>``, into
``.uxcompose-serve-dev.result``. ``ok`` means that the new worker answers.
The command accepts only a result carrying its own token. It sends no signal:
the number in a leftover ``.uxcompose-serve-dev.pid`` can belong to a stranger.
"""
from __future__ import annotations

import os
import re
import secrets
import sys
import time
import uuid
from pathlib import Path

PID_NAME = ".uxcompose-serve-dev.pid"
RESULT_NAME = ".uxcompose-serve-dev.result"
REQUEST_NAME = ".uxcompose-serve-dev.restart"
ANSWER_TIMEOUT_S = 10.0  # for "started"; the start itself may take as long as it needs
_TOKEN = re.compile(r"\A[0-9a-f]{32}\Z")
_REPLACE_TRIES = 100  # x 10 ms: bounded, far past any reader's open window


def pid_path(cwd: str | None = None) -> Path:
    return Path(cwd or os.getcwd()) / PID_NAME


def restart_result_path(cwd: str | None = None) -> Path:
    return Path(cwd or os.getcwd()) / RESULT_NAME


def restart_request_path(cwd: str | None = None) -> Path:
    return Path(cwd or os.getcwd()) / REQUEST_NAME


def _require_token(token: str) -> str:
    if not isinstance(token, str) or _TOKEN.fullmatch(token) is None:
        raise ValueError("restart token must be 32 hex characters")
    return token


def _atomic_write(path: Path, text: str) -> None:
    tmp = path.with_name(f"{path.name}.{uuid.uuid4().hex}.tmp")
    tmp.write_text(text, encoding="utf-8")
    try:
        # Windows refuses a replace while another process has the target open
        # (a poller reading it, or a concurrent replace); that lasts microseconds.
        for _ in range(_REPLACE_TRIES - 1):
            try:
                os.replace(tmp, path)
                return
            except PermissionError:
                time.sleep(0.01)
        os.replace(tmp, path)
    except Exception:
        tmp.unlink(missing_ok=True)
        raise


def _read(path: Path) -> str | None:
    """File text, or None when missing, damaged, or briefly locked by a Windows replace."""
    try:
        return path.read_text(encoding="utf-8").strip()
    except (OSError, UnicodeDecodeError):
        return None


def write_restart_request(cwd: str | None, token: str, *, fresh: bool = False) -> None:
    """Publish the token for the restart the origin is about to run."""
    _atomic_write(restart_request_path(cwd), _require_token(token) + (" fresh\n" if fresh else "\n"))


def read_restart_request(cwd: str | None = None) -> tuple[str, bool] | None:
    """The token, and whether the stored state goes."""
    token, _, word = (_read(restart_request_path(cwd)) or "").partition(" ")
    if _TOKEN.fullmatch(token) is None or word not in ("", "fresh"):
        return None
    return token, word == "fresh"


def write_restart_result(cwd: str | None, token: str, status: str) -> None:
    """Atomically publish ``started``, ``ok`` or ``fail <why>`` for this token."""
    _atomic_write(restart_result_path(cwd), f"{_require_token(token)} {status}\n")


def restart_status(cwd: str | None, token: str) -> str | None:
    """What the result file says about this token; None when it has another one."""
    said, _, status = (_read(restart_result_path(cwd)) or "").partition(" ")
    return status if said == token else None


def _drop_result(cwd: str | None) -> bool:
    try:
        restart_result_path(cwd).unlink()
    except FileNotFoundError:
        return True
    except OSError:
        return False
    return True


def write_pid(cwd: str) -> Path:
    path = pid_path(cwd)
    path.write_text(str(os.getpid()), encoding="utf-8")
    return path


def clear_pid(cwd: str) -> None:
    path = pid_path(cwd)
    try:
        if path.is_file() and path.read_text(encoding="utf-8").strip() == str(os.getpid()):
            path.unlink()
    except OSError:
        return


def _pid_alive(pid: int) -> bool:
    """POSIX: signal 0. Windows: os.kill would terminate it, so ask the kernel."""
    if sys.platform != "win32":
        try:
            os.kill(pid, 0)
        except OSError:
            return False
        return True
    import ctypes
    from ctypes import wintypes

    kernel32 = ctypes.windll.kernel32
    # Default c_int would truncate a 64-bit HANDLE.
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    kernel32.GetExitCodeProcess.argtypes = (wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD))
    kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)
    handle = kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        return False
    code = wintypes.DWORD()
    ok = kernel32.GetExitCodeProcess(handle, ctypes.byref(code))
    kernel32.CloseHandle(handle)
    return bool(ok) and code.value == 259  # STILL_ACTIVE


def restart_channel(*, cwd: str | None = None, fresh: bool = False, timeout: float = ANSWER_TIMEOUT_S) -> int:
    """Ask a running serve dev origin for a new Channel worker. Fail closed.

    Origin must say within ``timeout`` seconds that it has started. Then this
    waits until the new worker answers, however long the app takes to load.
    """
    path = pid_path(cwd)
    if not path.is_file():
        print(
            "serve restart-channel: no running serve dev in this directory "
            f"(missing {path.name})",
            file=sys.stderr,
        )
        return 1
    try:
        pid = int(path.read_text(encoding="utf-8").strip())
    except ValueError:
        print("serve restart-channel: pidfile is not an integer", file=sys.stderr)
        return 1
    if pid <= 0:
        print("serve restart-channel: pidfile is not an integer", file=sys.stderr)
        return 1
    if not _pid_alive(pid):
        print("serve restart-channel: pidfile is stale — no such process", file=sys.stderr)
        try:
            path.unlink()
        except OSError:
            pass
        return 1
    if not _drop_result(cwd):
        print(
            "serve restart-channel: could not remove the previous result",
            file=sys.stderr,
        )
        return 1
    token = secrets.token_hex(16)
    try:
        write_restart_request(cwd, token, fresh=fresh)
    except OSError:
        print(
            "serve restart-channel: could not write the restart request",
            file=sys.stderr,
        )
        return 1
    deadline = time.monotonic() + timeout
    while True:
        status = restart_status(cwd, token)
        if status == "ok":
            state = "the stored state was cleared" if fresh else "the stored state is kept (--fresh clears it)"
            print(f"serve restart-channel: the new Channel worker answers; {state}")
            return 0
        if status and status.startswith("fail"):
            print(f"serve restart-channel: {status[5:]}", file=sys.stderr)
            return 1
        if status == "started":
            if _pid_alive(pid):
                time.sleep(0.05)
                continue
            print("serve restart-channel: serve dev ended before the new worker answered", file=sys.stderr)
            return 1
        if time.monotonic() >= deadline:
            print(
                f"serve restart-channel: no running serve dev answered within {timeout:g}s; "
                f"{path.name} may be left over from one that was killed",
                file=sys.stderr,
            )
            return 1
        time.sleep(0.05)
