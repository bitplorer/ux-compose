"""Integration: ``uxcompose serve dev`` on this OS, end to end.

create-app, serve dev, GET / and /hello, one click through
``/ux-channel/action``, a ``routes/hello.py`` edit the ui worker reloads
while the channel worker keeps its pid, ``serve restart-channel``, then
a clean stop: the origin exits and the ui and channel ports bind again
(no worker left behind).

Runs on Linux, macOS and Windows. Windows stops it with CTRL_BREAK
(the Ctrl-Break key); POSIX with SIGINT (Ctrl-C).
"""
from __future__ import annotations

import json
import os
import re
import signal
import socket
import subprocess
import sys
import time
from contextlib import contextmanager
from pathlib import Path

import httpx
import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from ux_compose.cli.serve_restart import _pid_alive
from ux_compose.scaffold import create_app
from tests.intent_from_control import intent_from_control

WINDOWS = sys.platform == "win32"
# Every wait ends on its signal or when serve dev exits: this only decides when a hang fails.
HANG = 240


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _binds(port: int) -> bool:
    with socket.socket() as s:
        if not WINDOWS:  # Windows SO_REUSEADDR would bind over a live listener
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            s.bind(("127.0.0.1", port))
        except OSError:
            return False
        return True


@contextmanager
def _held(pid: int):
    """Keep the number `pid` for its process, also after that ends, so `_pid_alive`
    never answers for a stranger. Windows gives a number away at once, but not
    while a handle is open."""
    if not WINDOWS:
        yield
        return
    import _winapi

    handle = _winapi.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    try:
        yield
    finally:
        _winapi.CloseHandle(handle)


def _wait(fn, timeout: float, what: str, log: Path, proc: subprocess.Popen):
    deadline = time.time() + timeout
    while time.time() < deadline and proc.poll() is None:
        try:
            out = fn()
        except httpx.HTTPError:
            out = None
        if out:
            return out
        time.sleep(0.3)
    pytest.fail(f"{what} within {timeout}s\n{log.read_text(errors='replace')}")


@contextmanager
def _taken(port: int, log: Path, proc: subprocess.Popen):
    """Another program has the port, from the moment it is free."""
    with socket.socket() as other:
        def bound() -> bool:
            try:
                other.bind(("127.0.0.1", port))
            except OSError:
                return False
            return True

        _wait(bound, HANG, "the free port", log, proc)
        yield


def _start(tmp_path: Path, change=lambda root: None):
    root = create_app(tmp_path / "demo", name="demo", level="auto", host="auto").resolve()
    change(root)
    port = _free_port()
    log = tmp_path / "serve.log"
    env = {**os.environ, "UX_CHANNEL_SECRET": "only-for-tests-0123456789-abcdefghijklmnop", "PYTHONUNBUFFERED": "1"}
    env.pop("DEBUG", None)
    with log.open("wb") as out:
        proc = subprocess.Popen(
            [sys.executable, "-m", "ux_compose.cli", "serve", "dev", "--port", str(port)],
            cwd=root,
            env=env,
            stdout=out,
            stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL,
            start_new_session=not WINDOWS,
            creationflags=getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0),
        )
    return root, port, log, env, proc


def _kill_tree(proc: subprocess.Popen) -> None:
    """Last resort: end serve dev and everything it started."""
    if WINDOWS:
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)], capture_output=True)
    else:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    proc.wait(timeout=30)


def _stop(proc: subprocess.Popen) -> bool:
    """Stop serve dev as a user does (Ctrl-Break / Ctrl-C). If it does not
    stop, reap its whole tree anyway, so a failed run leaves no workers."""
    if proc.poll() is not None:
        return True
    try:
        os.kill(proc.pid, signal.CTRL_BREAK_EVENT if WINDOWS else signal.SIGINT)
        proc.wait(timeout=HANG)
        return True
    except (OSError, subprocess.TimeoutExpired):
        _kill_tree(proc)
        return False


def _ports(log: Path) -> tuple[list[int], int]:
    text = log.read_text(errors="replace")
    ports = [int(p) for p in re.findall(r"(?:ui|channel) http://127\.0\.0\.1:(\d+)", text)]
    assert len(ports) == 2, text
    return ports, int(re.search(r"nothing is open, pid (\d+)\)", text).group(1))


def test_serve_dev_click_reload_and_clean_stop(tmp_path):
    root, port, log, env, proc = _start(tmp_path)
    base = f"http://127.0.0.1:{port}"
    try:
        with httpx.Client(base_url=base, timeout=HANG) as client:
            _wait(lambda: client.get("/").status_code == 200, HANG, "GET / 200", log, proc)
            ports, channel_pid = _ports(log)

            def click() -> str:
                page = client.get("/hello")
                assert page.status_code == 200
                intent = intent_from_control(page.text, "hello.inc")
                assert intent["cap"], page.text
                hit = client.post(
                    "/ux-channel/action",
                    content=json.dumps({"v": "1", **intent}),
                    headers={"content-type": "application/ux-channel+json"},
                )
                assert hit.status_code == 200, hit.text
                return re.search(r"tabular-nums[^>]*>(\d+)<", client.get("/hello").text).group(1)

            def said(text: str):
                return lambda: text in log.read_text(errors="replace")

            def restart_channel(code: int, *args: str) -> str:
                run = subprocess.run(
                    [sys.executable, "-m", "ux_compose.cli", "serve", "restart-channel", *args],
                    cwd=root,
                    env=env,
                    capture_output=True,
                    text=True,
                    timeout=HANG,
                )
                said = run.stdout + run.stderr
                assert run.returncode == code, f"{said}\n{log.read_text(errors='replace')}"
                return said

            assert click() == "1"

            # A save changes the page and the action. Nothing is open: a new Channel, the same state.
            hello = root / "routes" / "hello.py"
            good = hello.read_text(encoding="utf-8")
            better = good.replace('"+1"', '"+10"').replace("int(self.n or 0) + 1", "int(self.n or 0) + 10")
            with _held(channel_pid):
                hello.write_text(better, encoding="utf-8")
                _wait(said("channel worker restarted"), HANG, "a Channel with the new code", log, proc)
                assert not _pid_alive(channel_pid)
            _wait(lambda: "+10" in client.get("/hello").text, HANG, "the new page", log, proc)
            assert click() == "11"

            # Code that does not start leaves the Channel up; the command says why.
            hello.write_text(better + "\nnope\n", encoding="utf-8")
            _wait(said("The new code does not start. NameError"), HANG, "the reason", log, proc)
            assert client.get("/ux-channel/static/ux-channel.js").status_code == 200
            why = restart_channel(1)
            assert "name 'nope' is not defined" in why and "hello.py, line" in why, log.read_text(errors="replace")
            restart_channel(1, "--fresh")  # and the state stays, see "21"

            hello.write_text(better, encoding="utf-8")
            _wait(lambda: client.get("/hello").status_code == 200, HANG, "the repaired page", log, proc)
            restart_channel(0)
            assert click() == "21"  # it answers at once, with the state
            restart_channel(0, "--fresh")
            assert click() == "10"
    finally:
        stopped = _stop(proc)
    assert stopped, f"serve dev did not stop\n{log.read_text(errors='replace')}"
    deadline = time.time() + 60  # the workers are gone already or outlive it
    while time.time() < deadline and not all(_binds(p) for p in [port, *ports]):
        time.sleep(0.2)
    assert all(_binds(p) for p in [port, *ports]), log.read_text(errors="replace")


def test_a_broken_first_start_is_repaired_and_a_dead_channel_comes_back(tmp_path):
    good = []

    def break_it(root: Path) -> None:
        hello = root / "routes" / "hello.py"
        good.append(hello.read_text(encoding="utf-8"))
        hello.write_text(good[0] + "\nnope\n", encoding="utf-8")

    root, port, log, env, proc = _start(tmp_path, break_it)

    def channels() -> list[int]:
        """The pid of each Channel worker that came after the first start."""
        said = log.read_text(errors="replace")
        return [int(pid) for pid in re.findall(r"channel worker restarted \S+ \(pid (\d+)\)", said)]

    try:
        with httpx.Client(base_url=f"http://127.0.0.1:{port}", timeout=HANG) as client:
            reason = "The new code does not start. NameError"
            _wait(lambda: reason in log.read_text(errors="replace"), HANG, "the reason", log, proc)
            script = "/ux-channel/static/ux-channel.js"
            _wait(lambda: client.get(script).status_code == 503, HANG, "an answer of origin", log, proc)
            (root / "routes" / "hello.py").write_text(good[0], encoding="utf-8")
            _wait(lambda: client.get("/hello").status_code == 200, HANG, "the repaired page", log, proc)
            _wait(channels, HANG, "the Channel", log, proc)

            os.kill(channels()[0], signal.SIGTERM)
            if WINDOWS:  # elsewhere origin holds the port
                at = re.search(r"channel worker restarted http://127\.0\.0\.1:(\d+)", log.read_text(errors="replace"))
                with _taken(int(at[1]), log, proc):
                    waits = "The new worker starts when it is free"
                    _wait(lambda: waits in log.read_text(errors="replace"), HANG, "the wait", log, proc)
                    assert len(channels()) == 1
            _wait(lambda: len(channels()) == 2, HANG, "the Channel again", log, proc)
            assert client.get(script).status_code == 200
    finally:
        stopped = _stop(proc)
    assert stopped, f"serve dev did not stop\n{log.read_text(errors='replace')}"


@pytest.mark.skipif(not WINDOWS, reason="Windows gives a pid away as soon as its last handle closes")
def test_a_held_pid_is_not_given_away():
    import _winapi

    proc = subprocess.Popen([sys.executable, "-c", "input()"], stdin=subprocess.PIPE)
    with _held(proc.pid):
        proc.kill()
        proc.wait()
        proc._handle.Close()  # as serve does with the old worker
        # Raises when the number is free. A new process could have it then.
        _winapi.CloseHandle(_winapi.OpenProcess(0x1000, False, proc.pid))
        assert not _pid_alive(proc.pid)
    proc.stdin.close()


@pytest.mark.skipif(not WINDOWS, reason="Windows Job Object; a SIGKILLed POSIX origin leaves its workers")
def test_a_hard_killed_origin_takes_its_workers_with_it(tmp_path):
    """TerminateProcess on origin (a test timeout, Task Manager, a killed
    parent) runs no teardown. The workers must still go with it."""
    root, port, log, env, proc = _start(tmp_path)
    try:
        with httpx.Client(base_url=f"http://127.0.0.1:{port}", timeout=HANG) as client:
            _wait(lambda: client.get("/").status_code == 200, HANG, "GET / 200", log, proc)
        ports, channel_pid = _ports(log)
        pidfile = root / ".uxcompose-serve-dev.pid"
        _wait(pidfile.is_file, HANG, "origin pidfile", log, proc)
        origin = int(pidfile.read_text(encoding="utf-8"))  # origin itself, not a venv launcher
        with _held(channel_pid):
            subprocess.run(["taskkill", "/F", "/PID", str(origin)], capture_output=True, check=True)
            deadline = time.time() + 60  # the job object kills them at once
            while time.time() < deadline and (
                _pid_alive(channel_pid) or not all(_binds(p) for p in ports)
            ):
                time.sleep(0.2)
            assert not _pid_alive(channel_pid), "channel worker outlived origin"
        assert all(_binds(p) for p in ports), "a worker still holds its port"
    finally:
        _stop(proc)
