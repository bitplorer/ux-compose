"""How ``serve dev`` gives the Channel new code.

A save must not end a call or a stream that is open, and an author must not
click old code without knowing it. So origin replaces the Channel worker when
its code changed and nothing is open. Else the old worker keeps running, and
the terminal and the page say so.

The worker records the files it runs (``LoadedCode``). Origin compares them
with the disk (``changes``), lets requests wait at the ``Gate``, and swaps the
workers (``ChannelKeeper``). The new worker loads the app first and takes the
port only when origin says so, so code that does not start leaves the old
worker alone.

Development only: ``serve prod`` does not import this module.
"""
from __future__ import annotations

import functools
import hashlib
import hmac
import json
import logging
import os
import socket
import sys
import threading
import traceback
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any

RELOAD_DIRS_ENV = "UXCOMPOSE_RELOAD_DIRS"
STANDBY_ENV = "UXCOMPOSE_STANDBY_PORT"
LOADED_PATH = "/__uxcompose/loaded"
QUIET_S = 0.8  # a formatter or a branch switch saves many files: one restart after the last

WORKER_KEY_ENV = "UXCOMPOSE_WORKER_KEY"  # the workers prove with it that they are ours
PROOF_HEADER = b"x-uxcompose-origin"

OLD_CODE = (
    "The code changed. Clicks still run the old code, because a call or a stream is open: "
    "run `uxcompose serve restart-channel`."
)


# The author's error can name files and values: only this computer gets it.
FOR_OTHERS = "The app has an error: look at the terminal of `uxcompose serve dev`."


def origin_proof(key: str) -> str:
    """Origin's proof to the worker. Not the key: another process may have taken the port."""
    return hmac.new(key.encode(), b"origin", hashlib.sha256).hexdigest()


def note_for(note: str, *, here: bool) -> str:
    """What a page may know; ``here``: its browser runs on this computer."""
    return note if here or note in ("", OLD_CODE) else FOR_OTHERS


def _norm(path: str) -> str:
    return os.path.normcase(os.path.abspath(path))


@functools.lru_cache(maxsize=4096)
def _content(path: str, mtime_ns: int, size: int) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _digest(path: str) -> str:
    try:
        st = os.stat(path)
        return _content(path, st.st_mtime_ns, st.st_size)
    except OSError:
        return "gone"


def _beside(folder: str, roots: Iterable[str]) -> set[str]:
    """The ``.py`` files in ``folder``, where a new page or component would appear."""
    # shortcut: one level of new subfolders; walk deeper if pages are nested deeper.
    patterns = ("*.py",) if folder in roots else ("*.py", "*/*.py")
    found = {_norm(str(p)) for pattern in patterns for p in Path(folder).glob(pattern)}
    return {p for p in found if os.path.basename(p)[0] not in ".#"}  # an editor's own files


class LoadedCode:
    """The app's files this process runs, with their content when they ran."""

    def __init__(self, dirs: Iterable[str]) -> None:
        self.roots = [_norm(d) for d in dirs]
        self.files: dict[str, str | None] = {}  # None: there, but not loaded
        self._folders: set[str] = set()

    def hook(self, event: str, args: tuple) -> None:
        """``sys.addaudithook``: also sees modules that leave ``sys.modules`` again."""
        if event != "exec" or getattr(args[0], "co_name", "") != "<module>":
            return
        path = _norm(args[0].co_filename)
        if path.endswith(".py") and self.owns(path):
            self.files[path] = _digest(path)

    def owns(self, path: str) -> bool:
        installed = _norm(sys.prefix) + os.sep
        return (
            any(path.startswith(root + os.sep) for root in self.roots)
            and not path.startswith(installed)
            and "site-packages" not in path
        )

    def report(self) -> dict[str, str | None]:
        loaded = [p for p, digest in list(self.files.items()) if digest is not None]
        for folder in {os.path.dirname(p) for p in loaded} - self._folders:
            self._folders.add(folder)
            for path in _beside(folder, self.roots):
                self.files.setdefault(path, None)
        return dict(self.files)


def changes(loaded: dict[str, str | None], roots: Iterable[str]) -> dict[str, str]:
    """What the disk has now and the worker does not: changed, removed and new files."""
    ran = {p: digest for p, digest in loaded.items() if digest is not None}
    now = {p: new for p, digest in ran.items() if (new := _digest(p)) != digest}
    for folder in {os.path.dirname(p) for p in ran}:
        now.update((p, _digest(p)) for p in _beside(folder, roots) if p not in loaded)
    return now


def why_not(exc: BaseException, code: LoadedCode) -> str:
    """One line for the page: the error, and the last line of the app it came from."""
    while exc.__cause__ is not None:  # build() wraps the author's error in one of its own
        exc = exc.__cause__
    where = None
    text = str(exc)
    if isinstance(exc, SyntaxError) and exc.filename:
        where, text = (exc.filename, exc.lineno), exc.msg
        if code.owns(path := _norm(exc.filename)):
            code.files[path] = _digest(path)  # it did not run, but its repair counts
    else:
        for frame in traceback.extract_tb(exc.__traceback__):
            if code.owns(_norm(frame.filename)):
                where = frame.filename, frame.lineno
    line = f"{type(exc).__name__}: {' '.join(text.split())[:300]}"
    if where:
        try:
            where = os.path.relpath(where[0]), where[1]
        except ValueError:  # Windows: another drive
            pass
        line += f" ({Path(where[0]).as_posix()}, line {where[1]})"
    return line


def load_worker(load: Callable[[], Any]) -> Any:
    """In the worker: load the app, wait until origin gives the port, report the files."""
    code = LoadedCode(os.environ.get(RELOAD_DIRS_ENV, ".").split(os.pathsep))
    sys.addaudithook(code.hook)
    try:
        app = load()
        code.report()
    except (Exception, SystemExit) as exc:
        traceback.print_exc()
        _tell_origin(why_not(exc, code), code)
        raise SystemExit(1) from None
    from ux_compose.wire.boot import count_actions

    actions = count_actions()
    proof = origin_proof(os.environ[WORKER_KEY_ENV]).encode()
    _tell_origin("", code)
    # Origin asks several times a second: that is not the author's traffic.
    logging.getLogger("uvicorn.access").addFilter(lambda record: LOADED_PATH not in str(record.args))
    running = 0

    async def worker(scope, receive, send):
        nonlocal running
        if (
            scope["type"] == "http"
            and scope["path"] == LOADED_PATH
            and hmac.compare_digest(dict(scope["headers"]).get(PROOF_HEADER, b""), proof)
        ):
            body = json.dumps({"files": code.report(), "running": running + actions()}).encode()
            await send({"type": "http.response.start", "status": 200, "headers": []})
            await send({"type": "http.response.body", "body": body})
            return
        if scope["type"] == "lifespan":
            await app(scope, receive, send)
            return
        running += 1  # requests; an action can outlive its own, so those count too
        try:
            await app(scope, receive, send)
        finally:
            running -= 1

    return worker


def _tell_origin(error: str, code: LoadedCode) -> None:
    port = os.environ.pop(STANDBY_ENV, None)
    if port is None:
        return
    with socket.create_connection(("127.0.0.1", int(port)), timeout=10) as line:
        ran = {path: digest for path, digest in code.files.items() if digest is not None}
        said = {"key": os.environ[WORKER_KEY_ENV], "error": error, "files": ran}
        line.sendall(json.dumps(said).encode() + b"\n")
        line.settimeout(None)
        if not error and line.recv(2) != b"go":  # closed: origin ended or changed its mind
            raise SystemExit(1)


class Standby:
    """Origin's side of a worker that has loaded the app and waits for the port."""

    def __init__(self, key: str) -> None:
        self._key = key
        self._listener = socket.create_server(("127.0.0.1", 0))
        self._listener.settimeout(0.2)
        self._line: socket.socket | None = None
        self.files: dict[str, str] = {}  # what the new worker ran, also when it failed
        self.env = {STANDBY_ENV: str(self._listener.getsockname()[1])}

    def __enter__(self) -> "Standby":
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def close(self) -> None:
        self._listener.close()
        if self._line is not None:
            self._line.close()

    def heard(self) -> str | None:
        """The worker's error, "" when it is ready, None when it has not said anything yet."""
        try:
            line, _ = self._listener.accept()
        except TimeoutError:
            return None
        line.settimeout(5)
        try:
            with line.makefile("rb") as said:
                word = json.loads(said.readline(1 << 24))
            if hmac.compare_digest(str(word["key"]), self._key):
                self._line, self.files = line, dict(word["files"])
                return str(word["error"])
        except (OSError, ValueError, KeyError, TypeError):
            pass
        line.close()  # a stranger
        return None

    def go(self) -> None:
        assert self._line is not None
        self._line.sendall(b"go")


class Gate:
    """Requests to the Channel, counted. While it is shut they wait for the new worker.
    With ``missing`` there is no worker and none starts: nothing waits, and nothing asks its port."""

    WAIT_S = 60.0

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._shut = False
        self._open = 0
        self.missing = False
        self.note = ""  # what the page shows

    def enter(self) -> bool | None:
        """False: wait for the new worker. None: there is none."""
        with self._lock:
            if self._shut:
                return False
            if self.missing:
                return None
            self._open += 1
            return True

    def leave(self) -> None:
        with self._lock:
            self._open -= 1

    def shut(self, *, only_idle: bool = False) -> bool:
        with self._lock:
            if only_idle and self._open:
                return False
            self._shut = True
            return True

    def reopen(self) -> None:
        with self._lock:
            self._shut = False


class ChannelKeeper:
    """One thread of origin. It replaces the Channel worker: on request, or for new code."""

    def __init__(
        self,
        *,
        gate: Gate,
        roots: list[str],
        ask: Callable[[], dict[str, Any] | None],  # LOADED_PATH; None: no answer
        alive: Callable[[], bool],
        # Argument: clear the state. Result: why it failed, or "", and the files the new worker ran.
        swap: Callable[[bool], tuple[str, dict[str, str]]],
        request: Callable[[], tuple[str, bool] | None],  # each one once
        answer: Callable[[str, str], None],
        stopping: threading.Event,
    ) -> None:
        self.gate, self.ask, self.alive, self.swap = gate, ask, alive, swap
        self.roots = [_norm(root) for root in roots]
        self.request, self.answer, self.stopping = request, answer, stopping
        self.todo: list[tuple[str, bool]] = []  # requests that have not run yet
        self.owed: dict[str, str] = {}  # token -> what to say to it, until that is written
        self.loaded: dict[str, str | None] = {}
        self.tried: dict[str, str] | None = None  # the changes the last start failed with
        self.failed: dict[str, str] = {}  # the files it ran: a save of one is a reason to try again
        self._told: dict[str, str] = {}

    def run(self) -> None:
        while not self.stopping.wait(0.4):
            try:
                self.tick()
            except Exception:  # this thread must live as long as origin
                traceback.print_exc()
                self.gate.reopen()

    def tick(self) -> None:
        self.hear()
        if self.todo:
            self._on_request(*self.todo.pop(0))
        else:
            self._on_change()

    def hear(self) -> None:
        """Take new requests and say "started" to them. The swap calls it too, because that can take long."""
        while wanted := self.request():
            self.todo.append(wanted)
            self.owed[wanted[0]] = "started"
        self._pay()

    def _pay(self) -> None:
        for token, status in list(self.owed.items()):
            try:
                self.answer(token, status)
            except OSError as exc:  # another program holds the file: again at the next look
                print(f"serve-dev: restart-channel has no answer yet, trying again. {exc}", file=sys.stderr, flush=True)
            else:
                del self.owed[token]

    def _on_request(self, token: str, fresh: bool) -> None:
        result = "fail The restart broke off: look at the terminal"
        self.gate.shut()
        try:
            self._replace(changes(self.loaded, self.roots), fresh)
            result = f"fail {self.gate.note}" if self.gate.note else "ok"
        finally:
            self.gate.reopen()
            self.owed[token] = result
            self._pay()

    def _on_change(self) -> None:
        report = self.ask() if self.alive() else None  # its port may be another program's by now
        if report:
            self.loaded = report["files"]
        now = changes(self.loaded, self.roots)
        if not now and self.alive():  # saved back, or the new worker runs it
            self.tried, self.failed, self._told, self.gate.note = None, {}, {}, ""
            return
        known = self.alive() or self.gate.missing  # else the worker died since the last look
        if known and now == self.tried and all(_digest(path) == ran for path, ran in self.failed.items()):
            return
        if not self.gate.shut(only_idle=self.alive()):  # what is open at a dead worker waits for the new one
            self._stays_old(now)
            return
        try:
            if self.alive() and ((report := self.ask()) is None or report["running"] > 0):
                self._stays_old(now)
                return
            if not known:
                print("serve-dev: the channel worker ended. Starting it again.", file=sys.stderr, flush=True)
            settled = None
            while settled != now:
                settled = now
                if self.stopping.wait(QUIET_S):
                    return
                self.hear()
                if self.todo:  # it does not wait until the saves end
                    return
                now = changes(self.loaded, self.roots)
            if now or not self.alive():
                self._replace(now, False)
        finally:
            self.gate.reopen()

    def _replace(self, now: dict[str, str], fresh: bool) -> None:
        self.started(now, *self.swap(fresh))

    def started(self, now: dict[str, str], error: str, ran: dict[str, str]) -> None:
        """What came of a start; ``now``: the changes it was for."""
        if error and ran and not self.alive():  # no other worker says what to look at
            self.loaded, now = dict(ran), changes(ran, self.roots)
        self.tried, self.failed = (now, ran) if error else (None, {})
        self.gate.missing = bool(error) and not self.alive()
        if error:
            rest = "Clicks still run the old code." if self.alive() else "Clicks fail until it does."
            error = f"The new code does not start. {error}. {rest}"
            print(f"serve-dev: {error}", file=sys.stderr, flush=True)
        self.gate.note = error

    def _stays_old(self, now: dict[str, str]) -> None:
        self.gate.note = OLD_CODE
        if now != self._told:
            self._told = now
            print(f"serve-dev: {OLD_CODE}", file=sys.stderr, flush=True)
