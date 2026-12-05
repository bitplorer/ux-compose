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
from pathlib import Path

import httpx
import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from ux_compose.cli.serve_restart import _pid_alive
from ux_compose.scaffold import create_app
from tests.intent_from_control import intent_from_control

WINDOWS = sys.platform == "win32"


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


def test_serve_dev_click_reload_and_clean_stop(tmp_path):
    root = create_app(tmp_path / "demo", name="demo", level="auto", host="auto").resolve()
    port = _free_port()
    base = f"http://127.0.0.1:{port}"
    log = tmp_path / "serve.log"
    env = {**os.environ, "UX_CHANNEL_SECRET": "s" * 32, "PYTHONUNBUFFERED": "1"}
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
    try:
        with httpx.Client(base_url=base, timeout=10) as client:
            _wait(lambda: client.get("/").status_code == 200, 90, "GET / 200", log, proc)
            text = log.read_text(errors="replace")
            ports = [int(p) for p in re.findall(r"(?:ui|channel) http://127\.0\.0\.1:(\d+)", text)]
            assert len(ports) == 2, text
            channel_pid = int(re.search(r"\(stable, pid (\d+)\)", text).group(1))

            def click() -> None:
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

            click()

            hello = root / "routes" / "hello.py"
            hello.write_text(
                hello.read_text(encoding="utf-8").replace('"+1"', '"+1 reloaded"'),
                encoding="utf-8",
            )
            _wait(
                lambda: "+1 reloaded" in client.get("/hello").text,
                60,
                "ui worker reload after a hello.py edit",
                log,
                proc,
            )
            # ADR 0005: a ui reload never touches the channel worker.
            assert _pid_alive(channel_pid), log.read_text(errors="replace")
            assert "channel worker restarted" not in log.read_text(errors="replace")
            click()

            # restart-channel is the one explicit way to restart it.
            done = subprocess.run(
                [sys.executable, "-m", "ux_compose.cli", "serve", "restart-channel"],
                cwd=root,
                env=env,
                capture_output=True,
                text=True,
                timeout=60,
            )
            assert done.returncode == 0, done.stdout + done.stderr
            _wait(
                lambda: "channel worker restarted" in log.read_text(errors="replace"),
                30,
                "channel restart",
                log,
                proc,
            )
            assert not _pid_alive(channel_pid)
            click()
    finally:
        if proc.poll() is None:
            os.kill(proc.pid, signal.CTRL_BREAK_EVENT if WINDOWS else signal.SIGINT)
        try:
            proc.wait(timeout=30)
        except subprocess.TimeoutExpired:
            proc.kill()
            pytest.fail(f"serve dev did not stop\n{log.read_text(errors='replace')}")
    deadline = time.time() + 10
    while time.time() < deadline and not all(_binds(p) for p in [port, *ports]):
        time.sleep(0.2)
    assert all(_binds(p) for p in [port, *ports]), log.read_text(errors="replace")
