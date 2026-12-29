"""One-shot Channel restart for a running ``serve dev``.

Not a clock. Not a sticky flag. ``uxcompose serve restart-channel``
writes ``.uxcompose-serve-dev.restart-<token>``, which the origin polls. The
origin takes the request by removing that file, replaces only the channel
worker and writes ``started``, then ``ok`` or ``fail <why>``, into
``.uxcompose-serve-dev.result-<token>``. ``ok`` means that the new worker
answers. A command that gives up removes its request. Only one of the two can
remove it, so no request runs after its command has said that it failed.
It sends no signal: the number in a leftover ``.uxcompose-serve-dev.pid`` can
belong to a stranger.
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
RESULT_NAME = ".uxcompose-serve-dev.result-"  # + token
REQUEST_NAME = ".uxcompose-serve-dev.restart-"  # + token
ANSWER_TIMEOUT_S = 10.0  # until origin takes the request; the start itself may take as long as it needs
_TOKEN = re.compile(r"\A[0-9a-f]{32}\Z")
_REPLACE_TRIES = 100  # x 10 ms: bounded, far past any reader's open window


def pid_path(cwd: str | None = None) -> Path:
    return Path(cwd or os.getcwd()) / PID_NAME


def restart_result_path(cwd: str | None, token: str) -> Path:
    return Path(cwd or os.getcwd()) / (RESULT_NAME + _require_token(token))


def restart_request_path(cwd: str | None, token: str) -> Path:
    return Path(cwd or os.getcwd()) / (REQUEST_NAME + _require_token(token))


def _require_token(token: str) -> str:
    if not isinstance(token, str) or _TOKEN.fullmatch(token) is None:
        raise ValueError("restart token must be 32 hex characters")
    return token


def _atomic_write(path: Path, text: str) -> None:
    tmp = path.with_name(f"{path.name}.{uuid.uuid4().hex}.tmp")
    try:
        tmp.write_text(text, encoding="utf-8")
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


def _remove(path: Path) -> bool:
    """True for the one who removed it; False when it is gone, or held by another program."""
    try:
        path.unlink()
    except OSError:
        return False
    return True


def write_restart_request(cwd: str | None, token: str, *, fresh: bool = False) -> None:
    """Ask origin for a restart."""
    _atomic_write(restart_request_path(cwd, token), "fresh\n" if fresh else "\n")


def take_restart_request(cwd: str | None = None) -> tuple[str, bool] | None:
    """The token of a request, and whether the stored state goes. It is now the caller's to answer."""
    for path in Path(cwd or os.getcwd()).glob(REQUEST_NAME + "*"):
        token, word = path.name.removeprefix(REQUEST_NAME), _read(path)
        if _TOKEN.fullmatch(token) and word in ("", "fresh") and _remove(path):
            return token, word == "fresh"
    return None


def write_restart_result(cwd: str | None, token: str, status: str) -> None:
    """Atomically publish ``started``, ``ok`` or ``fail <why>`` for this token."""
    _atomic_write(restart_result_path(cwd, token), f"{status}\n")


def restart_status(cwd: str | None, token: str) -> str | None:
    """What origin says about this token; None when it has not said anything."""
    return _read(restart_result_path(cwd, token))


def clear_restart_files(cwd: str) -> None:
    """A new serve dev: what commands left behind that were killed."""
    for name in (REQUEST_NAME, RESULT_NAME):
        for path in Path(cwd).glob(name + "*"):
            _remove(path)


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

    Origin must take the request within ``timeout`` seconds. Then this waits
    until the new worker answers, however long the app takes to load.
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
    token = secrets.token_hex(16)
    try:
        write_restart_request(cwd, token, fresh=fresh)
    except OSError:
        print(
            "serve restart-channel: could not write the restart request",
            file=sys.stderr,
        )
        return 1
    try:
        return _wait_for_result(cwd, token, pid, fresh=fresh, timeout=timeout)
    finally:  # also after Ctrl-C
        _remove(restart_request_path(cwd, token))
        _remove(restart_result_path(cwd, token))


def _wait_for_result(cwd: str | None, token: str, pid: int, *, fresh: bool, timeout: float) -> int:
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
        if not _pid_alive(pid):
            print("serve restart-channel: serve dev ended before the new worker answered", file=sys.stderr)
            return 1
        # Not removed: origin has taken it, so its answer comes.
        if time.monotonic() >= deadline and _remove(restart_request_path(cwd, token)):
            print(
                f"serve restart-channel: no running serve dev answered within {timeout:g}s; "
                f"{PID_NAME} may be left over from one that was killed",
                file=sys.stderr,
            )
            return 1
        time.sleep(0.05)
