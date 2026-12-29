"""Owner decisions that were previously left open."""
from __future__ import annotations

import logging
import signal
import subprocess
import sys
import threading
import time
import warnings
from pathlib import Path

import pytest

from ux_compose.helpers import morph_play
from ux_compose.routing.asgi import DirectoryASGI
from ux_compose.routing.core import (
    DirectoryRoutes,
    RouteRecord,
    apply_html_document,
)


def test_morph_play_requires_component():
    """0.2.0: no deprecated empty-patch path; component is required."""
    with pytest.raises(TypeError, match="component"):
        morph_play("box", {"v": "1"})


def test_morph_play_explicit_none_component_raises():
    """component=None would morph an empty patch and clear the node."""
    with pytest.raises(TypeError, match="requires a component"):
        morph_play("box", {"v": "1"}, component=None)


def test_morph_play_component_renders_that_fragment():
    class Box:
        def render(self):
            return "<html><body><div id='box'>n=3</div></body></html>"

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always", DeprecationWarning)
        ops = morph_play("box", {"v": "1"}, component=Box())
    patch = ops[0].payload["patch"]
    assert "n=3" in patch
    assert "<html>" not in patch
    assert not any(issubclass(item.category, DeprecationWarning) for item in caught)


def test_stream_error_after_first_byte_is_logged_and_not_sent(tmp_path: Path, caplog):
    from tests.asgi_http import asgi_http

    class StreamPage:
        def render(self):
            def gen():
                yield "<div>a</div>"
                raise RuntimeError("boom-mid-stream")

            return gen()

    core = DirectoryRoutes(tmp_path)
    core.records = [
        RouteRecord(
            method="GET",
            path="/g",
            name="StreamPage",
            page_cls=StreamPage,
            kind="page",
        )
    ]
    with caplog.at_level(logging.ERROR):
        status, _headers, body = asgi_http(DirectoryASGI(core), "/g")
    assert status == 200
    assert b"<div>a</div>" in body
    assert b"Error:" not in body
    assert b"boom-mid-stream" not in body
    assert "boom-mid-stream" in caplog.text


def test_apply_html_document_logs_and_keeps_the_fragment(caplog):
    def shell(child=None):
        raise RuntimeError("shell-broke")

    fragment = '<div id="x">kept</div><script>alert(1)</script>'
    with caplog.at_level(logging.ERROR):
        out = apply_html_document(shell, fragment)
    assert out == '<div id="x">kept</div>'
    assert "shell-broke" in caplog.text


def _serve_dev_that(monkeypatch, tmp_path: Path, answers):
    """A living pid whose origin runs ``answers(mod)`` once it has the request."""
    from ux_compose.cli import serve_restart as mod

    mod.pid_path(str(tmp_path)).write_text("4242", encoding="utf-8")
    monkeypatch.setattr(mod, "_pid_alive", lambda pid: True)
    ask = mod.write_restart_request

    def then_answer(cwd, token, fresh):
        ask(cwd, token, fresh=fresh)
        threading.Thread(target=answers, args=(mod,), daemon=True).start()

    monkeypatch.setattr(mod, "write_restart_request", then_answer)
    return mod


def test_restart_channel_keeps_an_answer_that_comes_at_once(tmp_path: Path, monkeypatch):
    """Origin can answer before the command runs its next line."""
    from ux_compose.cli import serve_restart as mod

    mod.pid_path(str(tmp_path)).write_text("4242", encoding="utf-8")
    monkeypatch.setattr(mod, "_pid_alive", lambda pid: True)
    monkeypatch.setattr(
        mod, "write_restart_request", lambda cwd, token, fresh: mod.write_restart_result(cwd, token, "ok")
    )
    assert mod.restart_channel(cwd=str(tmp_path), timeout=0.5) == 0


def test_restart_channel_says_why_the_new_worker_did_not_start(tmp_path: Path, monkeypatch, capsys):
    cwd = str(tmp_path)
    mod = _serve_dev_that(
        monkeypatch,
        tmp_path,
        lambda m: m.write_restart_result(cwd, m.take_restart_request(cwd)[0], "fail NameError: x (routes/a.py, line 3)"),
    )
    assert mod.restart_channel(cwd=cwd, timeout=10) == 1
    assert "NameError: x (routes/a.py, line 3)" in capsys.readouterr().err


def test_restart_channel_reports_success_only_when_the_new_worker_answers(tmp_path: Path, monkeypatch):
    """A slow start is no failure: after "started" the time limit does not count."""
    cwd = str(tmp_path)
    ready = threading.Event()

    def slowly(mod):
        token, fresh = mod.take_restart_request(cwd)
        assert fresh
        mod.write_restart_result(cwd, token, "started")
        time.sleep(0.6)
        ready.set()
        mod.write_restart_result(cwd, token, "ok")

    mod = _serve_dev_that(monkeypatch, tmp_path, slowly)
    assert mod.restart_channel(cwd=cwd, fresh=True, timeout=0.3) == 0
    assert ready.is_set()


def test_restart_channel_ends_when_serve_dev_ends_first(tmp_path: Path, monkeypatch):
    cwd = str(tmp_path)

    def dies(mod):
        mod.write_restart_result(cwd, mod.take_restart_request(cwd)[0], "started")
        time.sleep(0.1)
        monkeypatch.setattr(mod, "_pid_alive", lambda pid: False)

    mod = _serve_dev_that(monkeypatch, tmp_path, dies)
    assert mod.restart_channel(cwd=cwd, timeout=10) == 1


def test_two_commands_at_once_have_an_answer_each(tmp_path: Path, monkeypatch, capsys):
    cwd = str(tmp_path)
    from ux_compose.cli import serve_restart as mod

    mod.pid_path(cwd).write_text("4242", encoding="utf-8")
    monkeypatch.setattr(mod, "_pid_alive", lambda pid: True)
    codes: dict[bool, int] = {}

    def ask(fresh: bool) -> None:
        codes[fresh] = mod.restart_channel(cwd=cwd, fresh=fresh, timeout=30)

    commands = [threading.Thread(target=ask, args=(fresh,)) for fresh in (False, True)]
    for command in commands:
        command.start()
    taken: list[tuple[str, bool]] = []
    while len(taken) < 2 and any(command.is_alive() for command in commands):
        if asked := mod.take_restart_request(cwd):
            taken.append(asked)
    for token, _fresh in taken:
        mod.write_restart_result(cwd, token, "started")
    for token, fresh in taken:
        mod.write_restart_result(cwd, token, "ok" if fresh else "fail no")
    for command in commands:
        command.join(30)
    assert codes == {False: 1, True: 0}
    assert [path.name for path in tmp_path.iterdir()] == [mod.PID_NAME]


@pytest.mark.parametrize("fresh", [False, True])
def test_a_command_that_gives_up_takes_its_request_back(tmp_path: Path, monkeypatch, capsys, fresh):
    """Else serve dev would clear the state after the command has said that it failed."""
    from ux_compose.cli import serve_restart as mod

    mod.pid_path(str(tmp_path)).write_text("4242", encoding="utf-8")
    monkeypatch.setattr(mod, "_pid_alive", lambda pid: True)
    assert mod.restart_channel(cwd=str(tmp_path), fresh=fresh, timeout=0) == 1
    assert "no running serve dev answered" in capsys.readouterr().err
    assert mod.take_restart_request(str(tmp_path)) is None


def test_a_request_that_was_taken_is_waited_for_also_after_the_time_limit(tmp_path: Path, monkeypatch):
    """Origin has it but could not write "started" yet."""
    cwd = str(tmp_path)
    late = threading.Event()

    def held(mod):
        token, _fresh = mod.take_restart_request(cwd)
        late.wait(30)
        mod.write_restart_result(cwd, token, "ok")

    mod = _serve_dev_that(monkeypatch, tmp_path, held)
    remove = mod._remove

    def refused(path):
        done = remove(path)
        if not done:
            late.set()  # the command wanted to give up, and could not
        return done

    monkeypatch.setattr(mod, "_remove", refused)
    assert mod.restart_channel(cwd=cwd, timeout=0.3) == 0


def test_ctrl_c_takes_the_request_back(tmp_path: Path, monkeypatch):
    from ux_compose.cli import serve_restart as mod

    def interrupted(cwd, token):
        raise KeyboardInterrupt

    mod.pid_path(str(tmp_path)).write_text("4242", encoding="utf-8")
    monkeypatch.setattr(mod, "_pid_alive", lambda pid: True)
    monkeypatch.setattr(mod, "restart_status", interrupted)
    with pytest.raises(KeyboardInterrupt):
        mod.restart_channel(cwd=str(tmp_path), fresh=True)
    assert mod.take_restart_request(str(tmp_path)) is None


def test_a_new_serve_dev_does_not_run_an_old_request(tmp_path: Path):
    from ux_compose.cli import serve_restart as mod

    mod.write_restart_request(str(tmp_path), "ab" * 16, fresh=True)
    mod.write_restart_result(str(tmp_path), "cd" * 16, "ok")
    mod.clear_restart_files(str(tmp_path))
    assert list(tmp_path.iterdir()) == []


def test_a_leftover_pid_file_does_not_hurt_a_stranger(tmp_path: Path, monkeypatch, capsys):
    """After a killed serve dev its number can belong to any program. SIGUSR1 ended that one."""
    from ux_compose.cli import serve_restart as mod

    # On Windows any signal number ends a process, so the test means the same there.
    monkeypatch.setattr(signal, "SIGUSR1", getattr(signal, "SIGUSR1", 10), raising=False)
    stranger = subprocess.Popen([sys.executable, "-c", "input()"], stdin=subprocess.PIPE)
    path = mod.pid_path(str(tmp_path))
    path.write_text(str(stranger.pid), encoding="utf-8")
    try:
        assert mod.restart_channel(cwd=str(tmp_path), timeout=0.2) == 1
    finally:
        stranger.communicate(b"\n")
    assert stranger.returncode == 0  # it ended by itself
    err = capsys.readouterr().err
    assert "no running serve dev answered" in err and path.name in err
    assert path.exists()  # it may be the file of a serve dev that is only slow


def test_a_damaged_restart_request_is_no_request(tmp_path: Path):
    """An exception here would end origin's poll thread."""
    from ux_compose.cli import serve_restart as mod

    mod.restart_request_path(str(tmp_path), "ab" * 16).write_bytes(b"\xff\xfe")
    assert mod.take_restart_request(str(tmp_path)) is None


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX file modes")
def test_the_restart_request_is_as_private_as_the_pid_file(tmp_path: Path):
    from ux_compose.cli import serve_restart as mod

    pid = mod.write_pid(str(tmp_path))
    mod.write_restart_request(str(tmp_path), "ab" * 16)
    request = mod.restart_request_path(str(tmp_path), "ab" * 16)
    assert request.parent == pid.parent
    assert (request.stat().st_mode, request.stat().st_uid) == (pid.stat().st_mode, pid.stat().st_uid)


def test_result_writes_use_a_distinct_tmp_name(tmp_path: Path, monkeypatch):
    from ux_compose.cli import serve_restart as mod

    arrived = threading.Condition()
    release = threading.Event()
    names: list[str] = []
    errors: list[BaseException] = []
    real_replace = mod.os.replace

    def blocking_replace(src, dst):
        with arrived:
            names.append(Path(src).name)
            arrived.notify_all()
            while len(names) < 2:
                if not arrived.wait(timeout=2):
                    raise TimeoutError("the other result write did not arrive")
        if not release.wait(timeout=2):
            raise TimeoutError("result writes were not released")
        return real_replace(src, dst)

    monkeypatch.setattr(mod.os, "replace", blocking_replace)

    def write(status: str) -> None:
        try:
            mod.write_restart_result(str(tmp_path), "ab" * 16, status)
        except BaseException as exc:
            errors.append(exc)

    first = threading.Thread(target=write, args=("started",))
    second = threading.Thread(target=write, args=("ok",))
    first.start()
    second.start()
    with arrived:
        while len(names) < 2:
            assert arrived.wait(timeout=2)
    release.set()
    first.join(timeout=2)
    second.join(timeout=2)
    assert errors == []
    # Windows refuses one of two concurrent replaces; the retry reuses its tmp name.
    assert len(set(names)) == 2
    assert mod.restart_status(str(tmp_path), "ab" * 16) in {"started", "ok"}
