"""A refused channel secret is one clear line, and serve dev shares one secret."""
from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

import pytest

from ux_compose.cli.serve_channel import STANDBY_ENV
from ux_compose.cli.serve_dev import dev_session_env
from ux_compose.cli.serve_restart import write_restart_request
from ux_compose.doctor import secret_readiness
from ux_compose.scaffold import create_app

SECRET = "explicit-secret-0123456789abcdef"
_SCRUB = ("DEBUG", "UX_CHANNEL_SECRET", "UX_BEHAVIOR_SECRET", "REDIS_URL", "PYTHONPATH")


_MISSING = (
    "Channel secret refused: attach() requires UX_CHANNEL_SECRET or "
    "UX_BEHAVIOR_SECRET outside dev; the public dev secret is not accepted"
)
_SHORT = (
    "Channel secret refused: ux_channel refuses the channel secret: The secret can be guessed. Production "
    'needs 32 or more random characters: python -c "import secrets; print(secrets.token_urlsafe(48))"'
)


@pytest.mark.parametrize(
    "env, line",
    [
        ({}, _MISSING),
        ({"DEBUG": ""}, _MISSING),
        ({"DEBUG": "0"}, _MISSING),
        ({"DEBUG": "false"}, _MISSING),
        ({"DEBUG": "1"}, None),
        ({"DEBUG": " True "}, None),
        ({"DEBUG": "on"}, None),
        ({"DEBUG": "false", "UX_CHANNEL_SECRET": SECRET}, None),
        ({"UX_BEHAVIOR_SECRET": SECRET}, None),
        ({"UX_CHANNEL_SECRET": "x" * 31}, _SHORT),
        ({"UX_CHANNEL_SECRET": "x" * 32}, _SHORT),
        ({"DEBUG": "1", "UX_CHANNEL_ENV": "production"}, _MISSING),
        ({"UX_CHANNEL_ENV": "development"}, None),
    ],
)
def test_secret_readiness_truth_table(env, line):
    assert secret_readiness(env) == line


@pytest.mark.parametrize(
    "env",
    [
        {},
        {"UX_CHANNEL_SECRET": "x" * 31},
        {"UX_CHANNEL_SECRET": "dev-secret-key-32chars-minimum!!!!"},
        {"DEBUG": "1", "UX_CHANNEL_SECRET": "short"},
        {"DEBUG": "1", "REDIS_URL": "redis://127.0.0.1:1"},
        {"UX_CHANNEL_SECRET": SECRET},
        {"DEBUG": "1"},
    ],
)
def test_secret_readiness_is_ux_behaviors_attach_rule(env):
    """No rule lives here: the line is attach_secret_problem's, the check attach() runs."""
    from ux_behavior.wire import attach_secret_problem

    problem = attach_secret_problem(env)
    assert secret_readiness(env) == (problem and f"Channel secret refused: {problem}")


def test_secret_readiness_defaults_to_process_env(monkeypatch):
    for name in _SCRUB:
        monkeypatch.delenv(name, raising=False)
    assert secret_readiness() == _MISSING
    monkeypatch.setenv("DEBUG", "yes")
    assert secret_readiness() is None


def test_dev_session_env_mints_one_secret_for_both_workers():
    env = dev_session_env({})
    assert (env["DEBUG"], env["UX_CHANNEL_ENV"]) == ("1", "development")
    assert len(env["UX_CHANNEL_SECRET"]) >= 16
    # One dict per serve dev session: ui and channel both get this one.
    assert dev_session_env({})["UX_CHANNEL_SECRET"] != env["UX_CHANNEL_SECRET"]


@pytest.mark.parametrize("name", ["UX_CHANNEL_SECRET", "UX_BEHAVIOR_SECRET"])
def test_dev_session_env_keeps_an_explicit_secret(name):
    env = dev_session_env({name: SECRET})
    assert env == {"DEBUG": "1", "UX_CHANNEL_ENV": "development"}


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def test_serve_prod_without_secret_exits_2_with_one_line(tmp_path):
    app_dir = create_app(tmp_path / "demo", name="demo")
    env = {k: v for k, v in os.environ.items() if k not in _SCRUB}
    env["PYTHONPATH"] = str(ROOT / "src")
    cmd = [sys.executable, "-P", "-m", "ux_compose.cli", "serve", "prod",
           "--host", "127.0.0.1", "--port", str(_free_port())]
    proc = subprocess.run(cmd, cwd=app_dir, env=env, capture_output=True, text=True, timeout=30)
    out = proc.stdout + proc.stderr
    assert proc.returncode == 2, out
    # Refused before uvicorn starts, not after a startup failure.
    assert "Started server process" not in out
    assert "Uvicorn running" not in out
    assert _MISSING in proc.stderr
    assert "Traceback" not in out


def _run_serve_dev(tmp_path, monkeypatch, fake_origin, state="ours", css_watch=False, exit_code=lambda n: None,
                   said=("", {}), **options):
    """serve_dev.run with fake workers; ``fake_origin(spawned)`` stands in for the origin.

    ``exit_code(n)`` is what the n-th spawned worker's ``poll()`` returns (None: alive).
    ``said``: why the app does not load, or "", and the files it ran.
    """
    import uvicorn

    from ux_compose.cli import serve_dev

    for name in _SCRUB:
        monkeypatch.delenv(name, raising=False)
    spawned: list[tuple[list[str], dict]] = []

    class _Proc:
        pid = 0

        def __init__(self, n: int):
            self.returncode = exit_code(n)

        def poll(self):
            return self.returncode

    def fake_spawn(cmd, *, cwd, extra_env=None, pass_fds=()):
        env = dict(extra_env or {})
        spawned.append((cmd, env))
        proc = _Proc(len(spawned))
        if STANDBY_ENV in env and proc.returncode is None:  # it has loaded the app
            with socket.create_connection(("127.0.0.1", int(env[STANDBY_ENV])), timeout=5) as line:
                line.sendall(json.dumps({"key": env[serve_dev.WORKER_KEY_ENV], "error": said[0], "files": said[1]}).encode() + b"\n")
        return proc

    monkeypatch.setattr(serve_dev, "_spawn", fake_spawn)
    monkeypatch.setattr(serve_dev, "_stop", lambda *procs: None)
    monkeypatch.setattr(serve_dev, "worker_state", state if callable(state) else lambda port, key: state)
    monkeypatch.setattr(serve_dev, "_watch_workers", lambda *a: None)
    monkeypatch.setattr(serve_dev, "prepare_shared_state", lambda root: None)
    monkeypatch.setattr(serve_dev, "drop_shared_state", lambda root: None)
    monkeypatch.setattr(serve_dev, "clear_shared_state", lambda: True)
    monkeypatch.setattr(serve_dev, "_ask_loaded", lambda port: None)

    def origin(*_a, **kwargs):
        assert kwargs["reset_contextvars"] is True
        fake_origin(spawned)

    monkeypatch.setattr(uvicorn, "run", origin)
    try:
        rc = serve_dev.run(
            app_ref="app:asgi", host="127.0.0.1", port=_free_port(),
            reload_dirs=["."], cwd=str(tmp_path), css_watch=css_watch, **options,
        )
    finally:
        # A restart thread outliving its test would call the next test's patched hooks.
        for t in threading.enumerate():
            if t.name == "serve-dev-channel":
                t.join(timeout=10)
    return rc, spawned


def _wait_spawns(spawned, n: int) -> None:
    deadline = time.monotonic() + 5
    while len(spawned) < n and time.monotonic() < deadline:
        time.sleep(0.05)


def _ask_restart(tmp_path) -> None:
    """Ask for one channel restart, as `serve restart-channel` does: a new request token."""
    write_restart_request(str(tmp_path), "ab" * 16)


def test_origin_answers_for_the_tunnel_and_the_names_the_developer_gave(tmp_path, monkeypatch):
    from types import SimpleNamespace

    from ux_compose.cli import serve_dev, tunnel

    handle = SimpleNamespace(
        provider="ngrok", process=None, public_url="https://ab12.ngrok.example", close=lambda: None
    )
    monkeypatch.setattr(tunnel, "wait_for_health", lambda *a, **k: "/")
    monkeypatch.setattr(tunnel, "start_tunnel", lambda *a, **k: handle)
    answered = []
    monkeypatch.setattr(serve_dev, "make_origin_asgi", lambda *, hosts, gate: answered.append(hosts))

    def fake_origin(spawned):
        deadline = time.monotonic() + 5
        while "ab12.ngrok.example" not in answered[0] and time.monotonic() < deadline:
            time.sleep(0.01)

    rc, _ = _run_serve_dev(tmp_path, monkeypatch, fake_origin, tunnel="ngrok", allow_hosts=["MyPC.local"])
    assert rc == 0
    assert answered == [{"127.0.0.1", "mypc.local", "ab12.ngrok.example"}]


def test_run_gives_both_workers_and_the_respawn_one_session_env(tmp_path, monkeypatch):
    """serve_dev.run hands the same dev_session_env to ui, channel and a channel respawn."""

    def fake_origin(spawned):
        _ask_restart(tmp_path)
        _wait_spawns(spawned, 3)

    rc, spawned = _run_serve_dev(tmp_path, monkeypatch, fake_origin)
    assert rc == 0
    assert len(spawned) == 3, spawned
    secrets_seen = {env.get("UX_CHANNEL_SECRET") for _cmd, env in spawned}
    assert len(secrets_seen) == 1 and None not in secrets_seen
    assert all(env.get("DEBUG") == "1" for _cmd, env in spawned)
    assert "UX_CHANNEL_SECRET" not in os.environ


def _jumping_clock(monkeypatch) -> None:
    """serve_dev's clock moves 60s per read: any wall-clock budget runs out at once."""
    from types import SimpleNamespace

    from ux_compose.cli import serve_dev

    clock = [0.0]

    def tick() -> float:
        clock[0] += 60
        return clock[0]

    monkeypatch.setattr(serve_dev, "time", SimpleNamespace(time=tick, monotonic=tick, sleep=time.sleep))


def _restart_done(monkeypatch):
    """An Event set when serve_dev has answered a restart request (after its last print)."""
    import threading

    from ux_compose.cli import serve_dev

    done = threading.Event()
    write = serve_dev.write_restart_result

    def written(cwd, token, status):
        write(cwd, token, status)
        if status != "started":
            done.set()

    monkeypatch.setattr(serve_dev, "write_restart_result", written)
    return done


def test_slow_workers_are_waited_for_not_failed(tmp_path, monkeypatch, capsys):
    """A cold start on a loaded machine outlasts any fixed budget. The workers
    first answer on the ninth ask; the notice repeats while they start."""
    _jumping_clock(monkeypatch)
    asks: list[int] = []

    def state(port, key):
        asks.append(port)
        return "ours" if len(asks) > 8 else "closed"

    rc, spawned = _run_serve_dev(tmp_path, monkeypatch, lambda spawned: None, state=state)
    err = capsys.readouterr().err
    assert rc == 0, err
    assert len(spawned) == 2
    assert err.count("serve-dev: ui and channel worker still starting after ") >= 2, err


def test_a_restart_request_has_its_answer_also_when_the_file_was_held(tmp_path, monkeypatch, capsys):
    """Each write fails once, as when a virus scanner holds the new file."""
    from ux_compose.cli import serve_dev
    from ux_compose.cli.serve_restart import restart_status

    write, failed = serve_dev.write_restart_result, set()

    def held_once(cwd, token, status):
        if status not in failed:
            failed.add(status)
            raise PermissionError("held")
        write(cwd, token, status)

    monkeypatch.setattr(serve_dev, "write_restart_result", held_once)
    done = _restart_done(monkeypatch)

    def fake_origin(spawned):
        _ask_restart(tmp_path)
        assert done.wait(10), "the request was never answered"
        assert restart_status(str(tmp_path), "ab" * 16) == "ok"

    rc, spawned = _run_serve_dev(tmp_path, monkeypatch, fake_origin)
    assert rc == 0 and len(spawned) == 3, capsys.readouterr().err


def test_a_slow_channel_restart_is_waited_for(tmp_path, monkeypatch, capsys):
    """The respawned channel first answers on its eighth ask; no budget fails it."""
    _jumping_clock(monkeypatch)
    done = _restart_done(monkeypatch)
    asks: list[int] = []

    def state(port, key):
        asks.append(port)  # asks 1-2: the first bind of ui and channel
        return "ours" if len(asks) <= 2 or len(asks) > 9 else "closed"

    def fake_origin(spawned):
        _ask_restart(tmp_path)
        assert done.wait(10), "restart never finished"

    rc, spawned = _run_serve_dev(tmp_path, monkeypatch, fake_origin, state=state)
    out, err = capsys.readouterr()
    assert rc == 0, err
    assert len(spawned) == 3
    assert "serve-dev: channel worker restarted" in out
    assert "serve-dev: channel worker (restart) still starting after " in err


def test_a_channel_that_dies_during_its_restart_ends_the_wait(tmp_path, monkeypatch, capsys):
    """The respawned channel exits before it ever answers: the restart stops waiting."""
    done = _restart_done(monkeypatch)
    asks: list[int] = []

    def state(port, key):
        asks.append(port)
        return "ours" if len(asks) <= 2 else "closed"

    def fake_origin(spawned):
        _ask_restart(tmp_path)
        assert done.wait(10), "restart kept waiting on a dead worker"

    rc, spawned = _run_serve_dev(
        tmp_path, monkeypatch, fake_origin, state=state, exit_code=lambda n: 3 if n == 3 else None
    )
    err = capsys.readouterr().err
    assert rc == 0, err
    assert "It ended with exit code 3" in err


def test_an_app_that_does_not_load_at_the_first_start_keeps_origin_up(tmp_path, monkeypatch, capsys):
    origins = []
    rc, _ = _run_serve_dev(
        tmp_path, monkeypatch, origins.append, state="closed", said=("NameError: nope", {str(tmp_path / "page.py"): "x"})
    )
    assert (rc, len(origins)) == (0, 1)
    assert "The new code does not start. NameError: nope." in capsys.readouterr().err


def test_a_worker_that_ran_no_file_of_the_app_ends_serve_dev(tmp_path, monkeypatch, capsys):
    """A wrong folder or a wrong app name: there is no file whose save could repair it."""
    rc, _ = _run_serve_dev(
        tmp_path, monkeypatch, lambda spawned: pytest.fail("origin must not start"),
        state="closed", exit_code=lambda n: 1 if n == 1 else None,
    )
    assert rc == 1
    assert "channel worker exited 1" in capsys.readouterr().err


def _watch(monkeypatch, ui_poll) -> list:
    """Run _watch_workers once against fakes; return the stop signals it sent."""
    import threading
    from types import SimpleNamespace

    from ux_compose.cli import serve_dev

    sent: list = []
    monkeypatch.setattr(serve_dev.signal, "raise_signal", lambda sig: sent.append(sig))
    monkeypatch.setattr(serve_dev.os, "kill", lambda pid, sig: sent.append(sig))
    stopping = threading.Event()
    ui = SimpleNamespace(poll=lambda: ui_poll(stopping))
    errors: list[BaseException] = []

    def watch() -> None:
        try:
            serve_dev._watch_workers(ui, stopping)
        except BaseException as exc:
            errors.append(exc)

    # A watcher that never returns fails here instead of wedging the run.
    thread = threading.Thread(target=watch, daemon=True)
    thread.start()
    thread.join(timeout=10)
    hung = thread.is_alive()
    stopping.set()  # let a hung watcher exit before the signal fakes are undone
    thread.join(timeout=10)
    assert not hung, "_watch_workers did not return"
    assert not thread.is_alive(), "_watch_workers ignored stopping"
    if errors:
        raise errors[0]
    return sent


def test_a_ui_death_stops_the_origin(monkeypatch):
    sent = _watch(monkeypatch, lambda stopping: 1)
    assert len(sent) == 1


def test_a_ui_that_lives_does_not_stop_the_origin(monkeypatch):
    polls: list[int] = []

    def ui_alive(stopping):
        polls.append(1)
        if len(polls) == 3:
            stopping.set()
        return None

    assert _watch(monkeypatch, ui_alive) == []
    assert len(polls) == 3


def test_a_stale_request_token_does_not_restart_the_channel(tmp_path, monkeypatch):
    """The polled request file may hold a token from an earlier session. Only a new token restarts the channel."""
    write_restart_request(str(tmp_path), "ab" * 16)

    def fake_origin(spawned):
        time.sleep(1)  # five poll ticks: the stale token must not fire
        write_restart_request(str(tmp_path), "cd" * 16)
        _wait_spawns(spawned, 3)
        time.sleep(0.6)  # room for an extra restart to show up

    rc, spawned = _run_serve_dev(tmp_path, monkeypatch, fake_origin)
    assert rc == 0
    assert len(spawned) == 3, spawned  # channel, ui, one respawn


def test_the_worker_key_reaches_only_the_workers(tmp_path, monkeypatch):
    """Tailwind --watch and the tunnel inherit os.environ; the key must not be there."""
    from ux_compose import tailwind
    from ux_compose.cli.serve_dev import WORKER_KEY_ENV

    monkeypatch.delenv(WORKER_KEY_ENV, raising=False)
    seen: dict[str, str | None] = {}

    def fake_tailwind_watch(cwd, **kw):
        seen["tailwind"] = os.environ.get(WORKER_KEY_ENV)

    def fake_origin(spawned):
        seen["origin"] = os.environ.get(WORKER_KEY_ENV)  # what a tunnel child would inherit

    monkeypatch.setattr(tailwind, "start_tailwind_watch", fake_tailwind_watch)
    rc, spawned = _run_serve_dev(tmp_path, monkeypatch, fake_origin, css_watch=True)
    assert rc == 0
    assert seen == {"tailwind": None, "origin": None}
    keys = {env.get(WORKER_KEY_ENV) for _cmd, env in spawned}
    assert len(keys) == 1 and None not in keys  # channel and ui share one per-run key


def test_a_port_taken_by_another_process_stops_serve_dev(tmp_path, monkeypatch, capsys):
    """Windows bind gap: page GETs and cookies must never go to a squatter."""
    rc, spawned = _run_serve_dev(
        tmp_path, monkeypatch, lambda spawned: pytest.fail("origin must not start"), state="foreign"
    )
    assert rc == 1
    assert "another process took the ui worker port" in capsys.readouterr().err
