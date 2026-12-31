"""origin / ui / channel routing — no live servers."""
from __future__ import annotations

import ast
import os
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from ux_compose.cli.serve_dev import (
    CHANNEL_PATH_PREFIX,
    RELOAD_EXCLUDES,
    RELOAD_INCLUDES,
    listen_loopback,
    ui_command,
    worker_bind,
    worker_for,
)
from ux_compose.cli.serve_restart import PID_NAME, _pid_alive, pid_path, restart_channel


def test_channel_paths_stay_on_channel_worker():
    assert worker_for("/ux-channel") == "channel"
    assert worker_for("/ux-channel/action") == "channel"
    assert worker_for("/ux-channel/static/ux-channel.js") == "channel"


def test_ui_keeps_routes_css_and_hmr():
    assert worker_for("/hello") == "ui"
    assert worker_for("/css/output.css") == "ui"
    assert worker_for("/__uxcompose/hmr") == "ui"
    assert worker_for("/") == "ui"


def test_ui_reload_ignores_css():
    assert "*.py" in RELOAD_INCLUDES
    assert "*.css" in RELOAD_EXCLUDES
    assert "assets/*" in RELOAD_EXCLUDES


def test_channel_prefix_is_narrow():
    assert CHANNEL_PATH_PREFIX == "/ux-channel"


def test_cli_has_no_dead_names():
    cli = (ROOT / "src" / "ux_compose" / "cli" / "__init__.py").read_text(encoding="utf-8")
    serve = (ROOT / "src" / "ux_compose" / "cli" / "serve_dev.py").read_text(encoding="utf-8")
    assert "devstack" not in cli
    assert "glue_factory" not in cli
    assert "--one-process" not in cli
    assert "hmr:asgi_factory" in serve
    assert "start_css_watcher:" not in cli
    assert "start_css_watcher:" not in serve
    assert "start_tailwind_watch" in serve
    assert "start_tailwind_watch" not in cli


def test_hmr_module_does_not_spawn_watchers():
    src = (ROOT / "src" / "ux_compose" / "hmr.py").read_text(encoding="utf-8")
    tree = ast.parse(src)
    names = {n.name for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)}
    assert "start_watcher" not in names
    assert "Popen" not in src


def test_dead_names_are_gone():
    src = (ROOT / "src" / "ux_compose" / "cli" / "serve_dev.py").read_text(encoding="utf-8")
    assert "glue_factory" not in src
    assert "devstack" not in src
    assert "backend_for" not in src
    assert "owner_for" not in src
    assert "public_asgi" not in src
    assert "PAGES_URL" not in src
    assert 'return "pages"' not in src
    assert 'return "X"' not in src
    assert 'return "Y"' not in src


def test_a_worker_does_not_get_the_port_of_the_origin(monkeypatch):
    with listen_loopback() as held:
        origin = held.getsockname()[1]
    given = [origin]

    class Socket(socket.socket):  # the system gives any free port, so also this one
        def bind(self, address):
            super().bind((address[0], given.pop() if given else address[1]))

    monkeypatch.setattr("ux_compose.cli.serve_dev.socket.socket", Socket)
    with listen_loopback(besides=origin) as worker:
        assert not given and worker.getsockname()[1] != origin


def test_listen_loopback_owns_the_port():
    sock = listen_loopback()
    try:
        host, port = sock.getsockname()
        assert host == "127.0.0.1"
        assert port > 0
        other = listen_loopback()
        try:
            assert other.getsockname()[1] != port
        finally:
            other.close()
    finally:
        sock.close()


def test_workers_inherit_a_held_fd():
    src = (ROOT / "src" / "ux_compose" / "cli" / "serve_dev.py").read_text(encoding="utf-8")
    assert "def listen_loopback" in src
    assert "--fd" in src
    assert "pick_loopback_port" not in src
    assert "port + 1" not in src
    assert "origin_asgi" in src
    assert "worker_for" in src
    assert "UXCOMPOSE_UI_URL" in src
    assert "prepare_shared_state" in src
    assert "UX_CHANNEL_STATE_FILE" in src
    assert "REDIS_URL" in src
    assert "session lives with Channel" in src or "ch.shared" in src


def test_restart_channel_helpers(tmp_path):
    assert PID_NAME == ".uxcompose-serve-dev.pid"
    path = pid_path(str(tmp_path))
    assert path.name == PID_NAME
    assert restart_channel(cwd=str(tmp_path)) == 1
    path.write_text("not-a-pid", encoding="utf-8")
    assert restart_channel(cwd=str(tmp_path)) == 1
    path.write_text("99999999", encoding="utf-8")
    assert restart_channel(cwd=str(tmp_path)) == 1
    assert not path.exists()


def test_origin_keeps_channel_socket_for_restart():
    src = (ROOT / "src" / "ux_compose" / "cli" / "serve_dev.py").read_text(encoding="utf-8")
    assert "write_pid" in src
    assert "_swap_channel" in src
    assert "channel_sock.close()" not in src.split("def run")[1].split("finally:")[0]


def test_posix_worker_inherits_the_held_fd(monkeypatch):
    monkeypatch.setattr(sys, "platform", "linux")
    sock = listen_loopback()
    try:
        bind, fds = worker_bind(sock)
        assert bind == ["--fd", str(sock.fileno())]
        assert fds == (sock.fileno(),)
        assert sock.fileno() != -1  # still held
    finally:
        sock.close()


def test_win32_worker_gets_a_port_and_no_pass_fds(monkeypatch):
    monkeypatch.setattr(sys, "platform", "win32")
    sock = listen_loopback()
    port = sock.getsockname()[1]
    bind, fds = worker_bind(sock)
    assert bind == ["--host", "127.0.0.1", "--port", str(port)]
    assert fds == ()
    assert sock.fileno() == -1  # closed, so the worker can bind it


def test_posix_ui_reloads_with_uvicorn(monkeypatch):
    monkeypatch.setattr(sys, "platform", "linux")
    cmd = ui_command("py", ["--fd", "7"], [".", "routes"])
    assert cmd[:3] == ["py", "-m", "uvicorn"]
    assert "--reload" in cmd and "--fd" in cmd
    assert cmd[cmd.index("--reload-include") + 1] == "*.py"
    assert cmd[-4:] == ["--reload-dir", ".", "--reload-dir", "routes"]


def test_win32_ui_reloads_with_watchfiles_on_py_only(monkeypatch):
    monkeypatch.setattr(sys, "platform", "win32")
    cmd = ui_command("py", ["--host", "127.0.0.1", "--port", "5"], [".", "routes"])
    assert cmd[:3] == ["py", "-m", "watchfiles"]
    assert cmd[cmd.index("--filter") + 1] == "python"
    assert "--reload" not in cmd and "--fd" not in cmd
    args = cmd[cmd.index("--args") + 1]
    # hmr:asgi_factory behind the worker identity check (worker_state)
    assert args == "ux_compose.cli.serve_dev:ui_worker --factory --reset-contextvars --host 127.0.0.1 --port 5"
    assert cmd[-3:] == ["uvicorn.main", ".", "routes"]


def test_restart_channel_asks_by_token(tmp_path, monkeypatch):
    from ux_compose.cli import serve_restart as mod

    monkeypatch.setattr(mod, "_pid_alive", lambda pid: True)
    monkeypatch.setattr(mod.os, "kill", lambda *a: pytest.fail("os.kill must not run"))
    pid_path(str(tmp_path)).write_text("4242", encoding="utf-8")

    def origin() -> None:  # what serve_dev's poll thread does
        for _ in range(100):
            asked = mod.take_restart_request(str(tmp_path))
            if asked:
                mod.write_restart_result(str(tmp_path), asked[0], "ok")
                return
            time.sleep(0.02)

    threading.Thread(target=origin, daemon=True).start()
    assert restart_channel(cwd=str(tmp_path), timeout=5) == 0


def test_token_file_survives_a_poller_reading_during_replace(tmp_path):
    """Windows refuses os.replace onto a file another thread has open, and the
    open fails during a replace. Neither side may raise: the origin's poll
    thread would die, and restart-channel would time out for the session."""
    from ux_compose.cli import serve_restart as mod

    stop = threading.Event()
    errors: list[BaseException] = []

    def poller() -> None:
        while not stop.is_set():
            try:
                mod.restart_status(str(tmp_path), "ab" * 16)
            except BaseException as exc:
                errors.append(exc)
                return

    t = threading.Thread(target=poller, daemon=True)
    t.start()
    try:
        for i in range(200):
            mod.write_restart_result(str(tmp_path), "ab" * 16, f"fail {i}")
    finally:
        stop.set()
        t.join(5)
    assert errors == []
    assert mod.restart_status(str(tmp_path), "ab" * 16) == "fail 199"


def test_stop_ends_a_child_and_its_grandchild(tmp_path):
    """Teardown works on this OS (Windows has no killpg) and stops the whole tree,
    like the ui reloader and its worker, or the Tailwind watcher."""
    from tests.integration.test_serve_dev_smoke import _held
    from ux_compose.cli.serve_dev import _spawn, _stop

    out = tmp_path / "grandchild.pid"
    code = (
        "import pathlib, subprocess, sys, time;"
        "g = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)']);"
        f"pathlib.Path({str(out)!r}).write_text(str(g.pid)); time.sleep(60)"
    )
    child = _spawn([sys.executable, "-c", code], cwd=str(tmp_path))
    for _ in range(200):
        if out.is_file() and out.read_text():
            break
        time.sleep(0.05)
    grandchild = int(out.read_text())
    with _held(grandchild):
        _stop(child)
        assert child.poll() is not None
        for _ in range(100):
            if not _pid_alive(grandchild):
                break
            time.sleep(0.05)
        assert not _pid_alive(grandchild)


@pytest.mark.skipif(sys.platform != "win32", reason="Job Object + NtResumeProcess are Windows only")
def test_a_failed_resume_kills_the_suspended_worker_and_says_so(tmp_path, monkeypatch):
    """A worker left suspended would look alive to the watcher forever."""
    from ux_compose.cli import serve_dev

    started = []
    real_popen = subprocess.Popen
    monkeypatch.setattr(subprocess, "Popen", lambda *a, **k: started.append(real_popen(*a, **k)) or started[-1])
    monkeypatch.setattr(serve_dev, "_nt_resume", lambda handle: -0x3FFFFFFF, raising=False)  # 0xC0000001
    with pytest.raises(OSError, match="could not resume"):
        serve_dev._spawn([sys.executable, "-c", "import time; time.sleep(60)"], cwd=str(tmp_path))
    assert started and started[0].poll() is not None


def test_the_tailwind_watch_starts_suspended_until_it_is_in_the_job(tmp_path, monkeypatch):
    """A node_modules/.bin tailwind.cmd starts node.exe; it must not run before the job join."""
    from types import SimpleNamespace

    from tests.unit.test_secret_readiness import _run_serve_dev
    from ux_compose import tailwind
    from ux_compose.cli import serve_dev

    if sys.platform == "win32":
        try:
            serve_dev._children_job()
        except OSError as exc:
            pytest.skip(f"no Job Object on this runner: {exc}")
    seen = {}
    watcher = object()
    css = (tmp_path / "input.css", tmp_path / "out" / "output.css")
    monkeypatch.setattr(tailwind, "discover_css_io", lambda root: css)
    monkeypatch.setattr(
        tailwind, "resolve_tailwind", lambda **kw: SimpleNamespace(argv=["tailwindcss"], source="test")
    )

    def fake_popen(cmd, **kw):
        seen["popen"] = (cmd, kw)
        return watcher

    # The real start_tailwind_watch runs; only the OS spawn is replaced.
    monkeypatch.setattr(subprocess, "Popen", fake_popen)
    monkeypatch.setattr(
        serve_dev, "_join_job", lambda proc, resume=False: seen.setdefault("joined", (proc, resume))
    )
    rc, _spawned = _run_serve_dev(tmp_path, monkeypatch, lambda spawned: None, css_watch=True)
    assert rc == 0
    cmd, kw = seen["popen"]
    assert "--watch=always" in cmd
    if sys.platform == "win32":
        assert kw["creationflags"] == serve_dev._CREATE_SUSPENDED == 0x4
    else:
        assert kw["creationflags"] == 0 and kw["start_new_session"] is True
    assert seen["joined"] == (watcher, True)


@pytest.fixture
def app_here(tmp_path, monkeypatch):
    """The folder of an app, on a machine where the port is free."""
    from importlib import import_module

    (tmp_path / "app.py").write_text("asgi = None\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(import_module("ux_compose.doctor"), "port_problem", lambda host, port: None)


def test_serve_dev_listens_on_this_machine_only_by_default(app_here, monkeypatch):
    """Dev mode shows errors and trace pages. ``serve prod`` listens everywhere."""
    import uvicorn

    from ux_compose.cli import serve, serve_dev

    monkeypatch.setenv("UX_CHANNEL_SECRET", "only-for-tests-0123456789-abcdefghijklmnop")
    hosts = []
    monkeypatch.setattr(serve_dev, "run", lambda **kwargs: hosts.append(kwargs["host"]) or 0)
    monkeypatch.setattr(uvicorn, "run", lambda *args, **kwargs: hosts.append(kwargs["host"]))
    for args in (["dev"], ["dev", "--host", "0.0.0.0"], ["prod"]):
        assert serve.main(args) == 0
    assert hosts == ["127.0.0.1", "0.0.0.0", "0.0.0.0"]


def test_serve_dev_watches_only_folders_that_exist_by_default(app_here, monkeypatch):
    """uvicorn and watchfiles stop for a missing one: an app in apps/x has no ./routes."""
    from ux_compose.cli import serve, serve_dev

    watched = []
    monkeypatch.setattr(serve_dev, "run", lambda **kwargs: watched.append(kwargs["reload_dirs"]) or 0)
    assert serve.main(["dev"]) == serve.main(["dev", "--reload-dir", "mine"]) == 0
    assert watched == [["."], ["mine"]]


@pytest.mark.parametrize(
    "args, url",
    [([], "http://127.0.0.1:8080"), (["--host", "::1"], "http://[::1]:8080"),
     (["--host", "[::1]"], "http://[::1]:8080")],
)
def test_serve_prints_a_url_a_browser_can_open(app_here, monkeypatch, capsys, args, url):
    """--host defaults to 0.0.0.0, a bind address; the printed URL is 127.0.0.1.
    An IPv6 host keeps its brackets."""
    import uvicorn

    from ux_compose.cli import serve

    monkeypatch.setenv("UX_CHANNEL_SECRET", "only-for-tests-0123456789-abcdefghijklmnop")
    monkeypatch.setattr(uvicorn, "run", lambda *a, **k: None)
    assert serve.main(["prod", *args]) == 0
    out = capsys.readouterr().out
    assert url in out
    assert "0.0.0.0" not in out


def test_serve_prod_resets_the_context_of_each_request(app_here, monkeypatch):
    import uvicorn

    from ux_compose.cli import serve

    seen: dict = {}
    monkeypatch.setenv("UX_CHANNEL_SECRET", "only-for-tests-0123456789-abcdefghijklmnop")
    monkeypatch.setattr(uvicorn, "run", lambda *a, **k: seen.update(k))
    assert serve.main(["prod"]) == 0
    assert seen["reset_contextvars"] is True


def test_serve_dev_resets_the_context_of_each_request(tmp_path, monkeypatch):
    """Origin (asserted in _run_serve_dev) and both workers."""
    from tests.unit.test_secret_readiness import _run_serve_dev

    rc, spawned = _run_serve_dev(tmp_path, monkeypatch, lambda spawned: None)
    assert rc == 0
    assert len(spawned) == 2
    for cmd, _env in spawned:
        assert "--reset-contextvars" in " ".join(cmd)


def test_pid_alive_sees_live_and_dead_processes():
    assert _pid_alive(os.getpid())
    proc = subprocess.Popen([sys.executable, "-c", "pass"])
    proc.wait()
    assert not _pid_alive(proc.pid)
