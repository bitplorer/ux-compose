"""What the terminal and the error screen of ``serve dev`` say.

A worker sends what happened to origin (``Reporter``). Origin alone writes to
the terminal and keeps the problems for the pages (``Reports``), so a problem
is said once although two workers load the same code.

A report holds names, places and lines of source, never a variable's value. The
text of an exception can quote one, so ``hide`` takes out what looks like a
secret, and what this request carried.

Development only: ``serve prod`` and a deployed app do not import this module.
"""
from __future__ import annotations

import hmac
import json
import linecache
import logging
import os
import queue
import re
import socket
import sys
import threading
import time
import traceback
import warnings
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl

REPORT_ENV = "UXCOMPOSE_REPORT_PORT"
AROUND = 3  # lines of source before and after the one that failed
HIDDEN = "•••"

_KEYED = re.compile(
    r"""(?i)((?:secret|passw|token|api_?key|credential|cookie)\w*["']?\s*[:=]\s*[rbuf]*)(["']).*?\2"""
)
_URL = re.compile(r"(\w://[^\s/:@]*:)[^\s/@]+@")
_SECRET_NAME = re.compile(r"(?i)secret|passw|token|key|credential")


def hide(text: str, carried: Iterable[str] = ()) -> str:
    """``text`` without secrets: signed tokens, passwords, secret settings and what the request ``carried``."""
    from ux_compose.wire.boot import hide_tokens

    own = [value for name, value in os.environ.items() if _SECRET_NAME.search(name) and len(value) >= 8]
    for value in sorted({*own, *(v for v in carried if len(v) >= 3)}, key=len, reverse=True):
        text = re.sub(rf"(?<!\w){re.escape(value)}(?!\w)", HIDDEN, text)
    text = _KEYED.sub(rf"\1\2{HIDDEN}\2", text)
    return hide_tokens(_URL.sub(rf"\1{HIDDEN}@", text))


def carried_by(scope: dict[str, Any]) -> list[str]:
    """The values a page request brought along: its query and its cookies."""
    out = [value for _, value in parse_qsl(scope.get("query_string", b"").decode("latin-1"))]
    for name, raw in scope.get("headers", ()):
        if name in (b"cookie", b"authorization"):
            out += re.split(r"[;=\s]+", raw.decode("latin-1"))
    return out


def _typed(exc: BaseException) -> list[str]:
    """What the browser sent to the action that raised ``exc``."""
    out: list[str] = []
    for frame, _ in traceback.walk_tb(exc.__traceback__):
        for value in frame.f_locals.values():
            if type(value).__name__ == "Intent":
                for sent in (value.form, value.args):
                    out += [str(field) for field in (sent or {}).values()]
    return out


def _place(path: str) -> str:
    try:
        near = Path(os.path.relpath(path))
    except ValueError:  # Windows: another drive
        near = Path("..")
    # Of a library, the package and the file say enough.
    return Path(*Path(path).parts[-2:]).as_posix() if near.parts[:1] == ("..",) else near.as_posix()


def _who(exc: BaseException, owns: Callable[[str], bool]) -> str:
    """The component whose method ran, such as ``cart.render``."""
    for frame, _ in traceback.walk_tb(exc.__traceback__):
        name = getattr(frame.f_locals.get("self"), "id", None)
        if owns(frame.f_code.co_filename) and isinstance(name, str):
            return f"{name}.{frame.f_code.co_name}"
    return ""


def problem(
    exc: BaseException, owns: Callable[[str], bool], *, kind: str, path: str = "", who: str = "", carried: Iterable[str] = ()
) -> dict[str, Any]:
    """What the screen and the terminal show of ``exc``. ``owns``: is this file part of the app?"""
    seen = {exc}
    while exc.__cause__ is not None and exc.__cause__ not in seen:  # build() wraps the author's error in one of its own
        exc = exc.__cause__
        seen.add(exc)
    carried = [*carried, *_typed(exc)]
    told = traceback.TracebackException.from_exception(exc)
    frames = [(f.filename, f.lineno or 0, f.name) for f in told.stack]
    text = str(told)  # with Python's own "Did you mean"
    if isinstance(exc, SyntaxError) and exc.filename:
        frames, text = [(exc.filename, exc.lineno or 0, "")], exc.msg
    mine = [frame for frame in frames if owns(frame[0])]
    file, line, name = (mine or frames or [("", 0, "")])[-1]
    linecache.checkcache(file)
    code = [
        [n, hide(linecache.getline(file, n).rstrip(), carried)]
        for n in range(max(1, line - AROUND), line + AROUND + 1)
        if mine and linecache.getline(file, n)
    ]
    return {
        "kind": kind,
        "path": path,
        "who": who or _who(exc, owns),
        "title": hide(f"{type(exc).__name__}: {text}" if text else type(exc).__name__, carried)[:2000],
        "notes": [hide(str(note), carried)[:2000] for note in getattr(exc, "__notes__", ())],
        "file": _place(file) if file else "",
        "full": os.path.abspath(file) if mine else "",
        "line": line,
        "in": name if name != "<module>" else "",
        "code": code,
        "calls": [[_place(f), n, where] for f, n, where in mine[-20:]],
        "others": len(frames) - len(mine),
        "trace": hide("".join(told.format()), carried)[-20_000:],
    }


class Reporter:
    """In a worker: tells origin what happened, in order and without waiting for it."""

    def __init__(self, source: str, key: str) -> None:
        self._line: socket.socket | None = None
        self._hello = {"key": key, "source": source}
        self._queue: queue.SimpleQueue = queue.SimpleQueue()
        threading.Thread(target=self._send, name="uxcompose-report", daemon=True).start()

    def __call__(self, what: str, **said: Any) -> None:
        self._queue.put({"what": what, **said})

    def flush(self) -> None:
        """Before the process ends."""
        sent = threading.Event()
        self._queue.put(sent)
        sent.wait(3)

    def _send(self) -> None:
        while True:
            said = self._queue.get()
            if isinstance(said, threading.Event):
                said.set()
                continue
            try:
                if self._line is None:
                    port = int(os.environ[REPORT_ENV])
                    self._line = socket.create_connection(("127.0.0.1", port), timeout=5)
                    self._line.sendall(json.dumps(self._hello).encode() + b"\n")
                self._line.sendall(json.dumps(said, default=str).encode() + b"\n")
            except (OSError, KeyError):  # origin ends
                self._line = None


def a_browser_left(record: logging.LogRecord) -> bool:
    """Windows: asyncio logs a traceback when the other side closed the connection first."""
    return record.name == "asyncio" and bool(record.exc_info) and isinstance(record.exc_info[1], ConnectionError)


class _Records(logging.Handler):
    """The log of the framework and the app: an exception becomes a problem, a warning one line."""

    def __init__(self, tell: Reporter, owns: Callable[[str], bool]) -> None:
        super().__init__(logging.WARNING)
        self.tell, self.owns = tell, owns
        self.last: BaseException | None = None  # already told: the server logs what a page raised once more
        self.loading: list | None = []  # logged before the app is there; a failed load says it itself

    def emit(self, record: logging.LogRecord) -> None:
        try:
            exc = record.exc_info[1] if record.exc_info else None
            text = record.getMessage()
            if exc is not None:
                if exc is not self.last and not a_browser_left(record):
                    action = text.partition("action_internal action=")[2]
                    if self.loading is None:
                        self.problem(exc, kind="action" if action else "task", who=action)
                    else:
                        self.loading.append(exc)
            elif record.name != "ux_channel.actions" and not text.startswith("[VALIDATION_FAILED]"):  # the action has its line
                self.tell("log", level=record.levelname.lower(), name=record.name, text=hide(text)[:500])
        except Exception:
            self.handleError(record)

    def problem(self, exc: BaseException, **more: Any) -> None:
        self.last = exc
        self.tell("problem", **problem(exc, self.owns, **more))

    def loaded(self) -> None:
        early, self.loading = self.loading or [], None
        self.tell("started")
        for exc in early:
            self.problem(exc, kind="task")

    def failed(self, exc: BaseException) -> None:
        """The app does not load, and this process ends."""
        self.problem(exc, kind="load")
        self.tell.flush()


def watch(source: str, key: str, owns: Callable[[str], bool]) -> _Records:
    """In a worker, before it loads the app: from now on origin hears of errors and warnings."""
    tell = Reporter(source, key)
    records = _Records(tell, owns)
    for name in ("uvicorn.error", "ux_channel", "ux_behavior", "ux_compose", "asyncio"):
        log = logging.getLogger(name)
        log.handlers, log.propagate = [records], False

    def warn(message: Any, category: type, filename: str, lineno: int, file: Any = None, line: Any = None) -> None:
        text = hide(f"{category.__name__}: {message}")[:500]
        tell("warning", text=text, file=_place(filename), line=lineno, mine=owns(filename))

    warnings.showwarning = warn
    threading.excepthook = lambda args: args.exc_value and records.problem(args.exc_value, kind="task")
    return records


def watched(app: Any, records: _Records) -> Any:
    """The ui's ASGI app: an exception of a page is told with the page's address."""

    async def page(scope: Any, receive: Any, send: Any) -> None:
        try:
            await app(scope, receive, send)
        except Exception as exc:
            if scope["type"] == "http":
                records.problem(exc, kind="page", path=scope["path"], carried=carried_by(scope))
            raise

    return page


# -- origin -----------------------------------------------------------------------------------------

LEVELS = ("quiet", "info", "debug")
_COLOURS = {"red": "31;1", "yellow": "33", "green": "32", "dim": "2", "bold": "1"}
_QUIET_PATHS = ("/__uxcompose/", "/css/", "/ux-dom/", "/ux-pkg/", "/ux-channel/static/", "/favicon.ico")
KEPT = 20


def plain(text: str) -> str:
    """One line for the terminal: no escape codes and no new lines of a caller."""
    return "".join(ch if ch.isprintable() else " " for ch in text)


class Reports:
    """In origin: hears the workers, writes the terminal, and keeps what the pages show."""

    def __init__(self, key: str, *, level: str = "info", out: Any = None) -> None:
        self._key, self.level, self._out = key, level, out or sys.stdout
        self._lock = threading.RLock()
        self._colour = self._out.isatty() and "NO_COLOR" not in os.environ
        self._listener = socket.create_server(("127.0.0.1", 0))
        self.env = {REPORT_ENV: str(self._listener.getsockname()[1])}
        self._problems: list[dict[str, Any]] = []
        self._said: set[tuple] = set()  # warnings
        self._n = 0
        self._browser = [0.0, 0]  # errors of a page: since when, how many
        threading.Thread(target=self._listen, name="serve-dev-reports", daemon=True).start()

    def close(self) -> None:
        self._listener.close()

    def problems(self) -> list[dict[str, Any]]:
        """For a page on this computer: each problem once, although both workers may have it."""
        with self._lock:
            seen = {(p["title"], p["file"], p["line"]): p for p in self._problems}
            return [{k: v for k, v in p.items() if k not in ("trace", "source")} for p in seen.values()]

    def _listen(self) -> None:
        while True:
            try:
                line, _ = self._listener.accept()
            except OSError:
                return
            threading.Thread(target=self._hear, args=(line,), daemon=True).start()

    def _hear(self, line: socket.socket) -> None:
        with line, line.makefile("rb") as said:
            try:
                hello = json.loads(said.readline(4096))
                if not hmac.compare_digest(str(hello["key"]), self._key):
                    return
                for word in iter(lambda: said.readline(1 << 20), b""):
                    self.hear(str(hello["source"]), json.loads(word))
            except (OSError, ValueError, KeyError, TypeError):
                return

    def hear(self, source: str, said: dict[str, Any]) -> None:
        with self._lock:
            getattr(self, f"_on_{said.pop('what')}")(source, **said)

    def _on_started(self, source: str) -> None:
        """New code runs there: what the old code did wrong is history."""
        # Also a load that failed in the other worker: that one is not started again when a file is saved back.
        self._problems = [p for p in self._problems if p["source"] != source and p["kind"] != "load"]
        self._said.clear()

    def _on_problem(self, source: str, **p: Any) -> None:
        same = [q for q in self._problems if (q["title"], q["file"], q["line"]) == (p["title"], p["file"], p["line"])]
        self._n += 1
        self._problems = [*(q for q in self._problems if q not in same or q["source"] != source)][-KEPT:]
        self._problems.append({**p, "source": source, "id": self._n})
        what = p["who"] or p["path"] or {"load": "the app does not load"}.get(p["kind"], "background")
        if same and p["kind"] == "load":  # the other worker said it
            return
        self._line(self._paint("error", "red"), what, "the same as before" if same else "")
        if same:
            return
        self._write(f"    {self._paint(plain(p['title']), 'bold')}")
        for note in p["notes"]:
            self._write(f"    {plain(note)}")
        if p["file"]:
            self._write(f"    {plain(p['file'])}:{p['line']}" + (f" in {plain(p['in'])}" if p["in"] else ""))
        for n, code in p["code"]:
            here = n == p["line"]
            text = f"    {'>' if here else ' '} {n:>4} | {plain(code)}"
            self._write(text if here else self._paint(text, "dim"))
        if self.level == "debug":
            for row in p["trace"].splitlines():
                self._write("    " + self._paint(plain(row), "dim"))
        elif p["others"]:
            self._write(self._paint(f"    framework calls left out ({p['others']}): --log debug", "dim"))

    def _on_action(self, source: str, *, name: str, ok: bool, code: str, message: str, ms: float, painted: list) -> None:
        if code == "internal":  # its problem has a line already
            return
        result = self._paint("ok", "green") if ok else self._paint(plain(code), "yellow")
        rest = f"painted {', '.join(painted)}" if ok and painted else message
        self._line(result, name, rest, ms=ms, chatter=ok)

    def _on_warning(self, source: str, *, text: str, file: str, line: int, mine: bool) -> None:
        if (text, file, line) not in self._said:
            self._said.add((text, file, line))
            self._line(self._paint("warning", "yellow"), f"{file}:{line}", text, chatter=not mine and self.level != "debug")

    def _on_log(self, source: str, *, level: str, name: str, text: str) -> None:
        self._line(self._paint(level, "yellow"), name, text)

    def request(self, method: str, path: str, status: int, ms: float) -> None:
        """One request for a page. The files of the framework and the live reload are noise."""
        if status != 500 and (method == "HEAD" or path.startswith(_QUIET_PATHS)) and self.level != "debug":
            return
        colour = "green" if status < 400 else "yellow" if status < 500 else "red"
        self._line(self._paint(str(status), colour), f"{method} {path}", "", ms=ms, chatter=status < 400)

    def browser(self, said: str) -> None:
        """An error of JavaScript in a page. Not proof of anything: the page wrote it."""
        with self._lock:
            now = time.monotonic()
            if now - self._browser[0] > 60:
                self._browser = [now, 0]
            self._browser[1] += 1
            if self._browser[1] <= 20:
                self._line(self._paint("browser", "yellow"), "", hide(said[:500]))

    def _paint(self, text: str, colour: str) -> str:
        return f"\x1b[{_COLOURS[colour]}m{text}\x1b[0m" if self._colour else text

    def _line(self, result: str, what: str, rest: str, *, ms: float | None = None, chatter: bool = False) -> None:
        if chatter and self.level == "quiet":
            return
        width = 10 + (len(result) - len(re.sub(r"\x1b\[[\d;]*m", "", result)))
        took = f"{ms:5.0f} ms" if ms is not None else " " * 8
        text = f"{time.strftime('%H:%M:%S')}  {result:<{width}} {took}  {plain(what)[:200]}"
        self._write(f"{text}  {plain(rest)}" if rest else text)

    def _write(self, text: str) -> None:
        with self._lock:
            encoding = getattr(self._out, "encoding", None) or "utf-8"
            print(text.encode(encoding, "replace").decode(encoding), file=self._out, flush=True)
