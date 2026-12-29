"""What ``uxcompose serve dev`` starts.

Three processes, one browser URL. Names match what each process owns:

    origin    this module          the URL the browser hits. no reload
    ui        routes + Document    HTML, CSS assets, HMR. reloads on *.py
              + assets + HMR
    channel   /ux-channel*         wire, session, morph. a new one for new code

A sibling Tailwind ``--watch`` writes ``output.css``. That is not a
fourth server — it is a compiler next to these three. This module
starts that sibling (``start_tailwind_watch``) and the optional
tunnel. ``cli/__init__.py`` is argv only.

``pages`` is not a word in this tree (the folder is ``routes/``).
``host`` is already ``--host`` / ``host=fastapi``. Do not reuse it.

Both workers import ``app:asgi``. origin only forwards. Session /
MorphState live on Channel (``ch.draft`` → ``ch.state``). Origin still
sends Document GET to ui. When ``REDIS_URL`` is unset, compose prepares
one sqlite file (``UXCOMPOSE_STATE_STORE`` / ``.uxcompose-serve-dev.state``)
and ``Channel.boot`` opens Channel's ``FileStateStore`` on that path.
``REDIS_URL`` wins inside Channel — serve-dev will not export both.
A ui reload does not wipe that bag, and a new Channel worker finds it as
it was; ``serve restart-channel --fresh`` clears it (not Redis).

httpx re-issues HTTP from origin to a worker. Starlette is origin's
ASGI app. websockets forwards HMR and Channel sockets. None of these
run in ``serve prod`` or deploy.

Every child leads its own process group. SIGINT, SIGTERM and SIGHUP stop
each group (SIGTERM, wait, then SIGKILL). Then Ctrl-C returns 0, and
SIGTERM / SIGHUP end origin by that signal.

Windows has no ``pass_fds`` or ``killpg``. There each worker gets
``--port`` instead of ``--fd`` (``worker_bind``), each child starts in a
new process group, ``watchfiles`` reloads the ui (``ui_command``), and
``_stop`` is ``taskkill /T /F``. Ctrl-C and Ctrl-Break stop it. Every
child is in a kill-on-close Job Object (``_children_job``), so a hard
kill of origin ends the workers too. The
port is free for a moment before a worker binds, so origin routes only
to a worker that proves this run's key (``worker_state``).

The Channel worker is replaced when its code changed and no call, stream or
action is open, or when ``serve restart-channel`` asks for it; see
``serve_channel``. A call or a stream that is open never ends on a save.

The WebSocket proxy ends when either side closes. The close code and
reason go to the other side.
"""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import html
import http.client
import ipaddress
import json
import logging
import os
import re
import secrets
import signal
import socket
import subprocess
import sys
import threading
import time
from collections.abc import Collection, Mapping, Sequence
from contextlib import AsyncExitStack, asynccontextmanager, contextmanager
from typing import Any, Literal
from urllib.parse import quote, urlsplit

from ux_compose.cli.serve_channel import (
    LOADED_PATH,
    PROOF_HEADER,
    RELOAD_DIRS_ENV,
    WORKER_KEY_ENV,
    ChannelKeeper,
    Gate,
    LoadedCode,
    Standby,
    load_worker,
    note_for,
    origin_proof,
)
from ux_compose.cli.serve_report import Reports, a_browser_left, watch, watched
from ux_compose.cli.serve_restart import (
    clear_pid,
    clear_restart_files,
    take_restart_request,
    write_pid,
    write_restart_result,
)
from ux_compose.hmr import client_script_tag, insert_hmr_client, stamp_script_nonce
from ux_compose.cli.serve_state import (
    REDIS_URL_ENV,
    STATE_STORE_ENV,
    clear_shared_state,
    drop_shared_state,
    prepare_shared_state,
    redis_url,
)


Worker = Literal["ui", "channel"]

CHANNEL_PATH_PREFIX = "/ux-channel"
UI_URL_ENV = "UXCOMPOSE_UI_URL"
CHANNEL_URL_ENV = "UXCOMPOSE_CHANNEL_URL"
NO_COMPONENTS_CSS_ENV = "UXCOMPOSE_NO_COMPONENTS_CSS"  # Tailwind started without ux-components
LOG_ENV = "UXCOMPOSE_LOG"
IDENT_PATH = "/__uxcompose/worker"
NONCE_HEADER = b"x-uxcompose-nonce"
NOTE_PATH = "/__uxcompose/note"  # origin tells the page what the terminal says

STOP_WAIT_S = 3  # Ctrl-C ends what is still open after this: an event stream, a click that waits for a worker

_gate = Gate()  # origin's server and the thread that replaces the Channel share it

RELOAD_INCLUDES = ["*.py"]
RELOAD_EXCLUDES = ["*.css", "assets/*", "**/assets/*"]


def dev_session_env(environ: Mapping[str, str]) -> dict[str, str]:
    """Env both workers get for one serve dev session.

    serve dev is dev by verb, also where ``UX_CHANNEL_ENV=production`` is set. ui and channel are separate
    processes, and a Cap minted in one is checked in the other, so they
    need one secret. Without ``UX_CHANNEL_SECRET`` / ``UX_BEHAVIOR_SECRET``
    this mints one for the session. It is never written or printed. An
    explicit secret always wins.
    """
    env = {"DEBUG": "1", "UX_CHANNEL_ENV": "development"}
    if not (environ.get("UX_CHANNEL_SECRET") or environ.get("UX_BEHAVIOR_SECRET")):
        env["UX_CHANNEL_SECRET"] = secrets.token_urlsafe(32)
    return env


def worker_for(path: str) -> Worker:
    """Which worker answers this URL path."""
    raw = path or "/"
    if not raw.startswith("/"):
        raw = "/" + raw
    if raw == CHANNEL_PATH_PREFIX or raw.startswith(CHANNEL_PATH_PREFIX + "/"):
        return "channel"
    return "ui"


def _from_here(conn) -> bool:
    """Does the browser run on this computer? A tunnel also connects from here, but says for whom."""
    here = ("127.0.0.1", "::1", "localhost")
    forwarded = ("x-forwarded-for", "forwarded", "cf-connecting-ip")
    return (
        conn.client is not None
        and conn.client.host in here
        and conn.url.hostname in here
        and not any(name in conn.headers for name in forwarded)
    )


def _url_from_env(name: str) -> str:
    raw = os.environ.get(name)
    if not raw:
        raise RuntimeError(f"{name} is unset — start workers through serve_dev.run")
    return raw.rstrip("/")


def _sendable_close(code: int | None) -> int:
    """A close code that may go in a close frame (RFC 6455 §7.4.1).

    1005 (no code) becomes 1000. A peer that vanished (1006, 1015, or
    no close at all) becomes 1001, going away.
    """
    if code == 1005:
        return 1000
    if code is None or code in (1006, 1015):
        return 1001
    return code


_HOST = re.compile(r"(?:\[([0-9a-f:.]+)\]|([a-z0-9._-]+))(?::[0-9]+)?", re.IGNORECASE)


def host_refused(headers: list[tuple[bytes, bytes]], named: Collection[str]) -> str | None:
    """Why this ``Host`` gets no answer, or None.

    The workers compare ``Origin`` with ``Host``, so ``Host`` must be a name no
    other site can point at this machine: an IP address, ``localhost`` (and
    names below it), or a name the developer gave.
    """
    sent = [v.decode("latin-1") for k, v in headers if k == b"host"]
    match = _HOST.fullmatch(sent[0]) if len(sent) == 1 else None
    if match is None:
        return "uxcompose: the request needs one valid Host header."
    name = (match[1] or match[2]).lower()
    if name == "localhost" or name.endswith(".localhost") or name in named:
        return None
    try:
        ipaddress.ip_address(name)
    except ValueError:
        return f"uxcompose: serve dev does not answer for {name}. If that name is yours, add: --allow-host {name}"
    return None


def make_origin_asgi(
    *, ui_url: str | None = None, channel_url: str | None = None, hosts: Collection[str] = (), gate: Gate | None = None,
    reports: Reports | None = None,
):
    """ASGI the browser hits. Reads worker URLs from the environment.

    ``hosts``: the names it answers for besides IP addresses and localhost.
    """
    import httpx
    from starlette.applications import Starlette
    from starlette.responses import PlainTextResponse, Response, StreamingResponse
    from starlette.routing import Route, WebSocketRoute
    from starlette.websockets import WebSocket, WebSocketDisconnect, WebSocketState

    def ui() -> str:
        return ui_url or _url_from_env(UI_URL_ENV)

    def channel() -> str:
        return channel_url or _url_from_env(CHANNEL_URL_ENV)

    gate = gate or Gate()

    @asynccontextmanager
    async def counted(conn):
        """Count what is open at the Channel. Yields False when its new worker did not come."""
        if worker_for(conn.scope["path"]) != "channel":
            yield True
            return
        end = time.monotonic() + gate.WAIT_S
        while not (entered := gate.enter()) and time.monotonic() < end:
            await asyncio.sleep(0.05)
        try:
            yield entered
        finally:
            if entered:
                gate.leave()

    hop = {
        "content-length",
        "content-encoding",
        "transfer-encoding",
        "connection",
        "keep-alive",
    }

    def worker_url(conn) -> str:
        return channel() if worker_for(conn.scope["path"]) == "channel" else ui()

    def target(conn) -> str:
        # raw_path: scope["path"] is decoded, and the worker decodes again.
        raw = conn.scope["raw_path"].decode("latin-1")
        query = f"?{conn.url.query}" if conn.url.query else ""
        # Without the slash, "@host" in the target would replace the worker's host.
        return (raw if raw.startswith("/") else "/" + raw) + query

    def proto(conn) -> str:
        # Origin's own scheme (its uvicorn already applied trusted proxy headers):
        # page and channel websocket then pick the same visitor cookie name.
        return "https" if conn.url.scheme in ("https", "wss") else "http"

    answer_limit_s = 15.0

    def problem_page(request) -> Response | None:
        """For a page that did not come: the error screen, only on this computer."""
        wants_page = request.method == "GET" and "text/html" in request.headers.get("accept", "")
        if not (reports and wants_page and _from_here(request)):
            return None
        nonce = secrets.token_urlsafe(16)
        problems = html.escape(json.dumps([_with_editor(p) for p in reports.problems()]))
        page = (
            f'<!doctype html><html lang="en" data-uxcompose-failed="{problems}"><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width"><meta name="color-scheme" content="light dark">'
            "<title>Error</title><body></body></html>"
        )
        script = stamp_script_nonce(client_script_tag().encode(), nonce)
        policy = f"default-src 'none'; script-src 'nonce-{nonce}'; connect-src 'self'; base-uri 'none'; frame-ancestors 'none'"
        headers = {"Content-Security-Policy": policy, "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"}
        return Response(insert_hmr_client(page.encode(), script), 500, headers, "text/html")

    def no_answer(request, exc: httpx.TransportError) -> Response:
        if reports and any(p["kind"] == "load" for p in reports.problems()) and (page := problem_page(request)):
            return page
        worker = f"uxcompose: the {worker_for(request.scope['path'])} worker"
        if isinstance(exc, httpx.ReadTimeout):
            why = (
                f"{worker} did not answer within {answer_limit_s:g} s. "
                "The page is slow, or the app has an error: look at the terminal."
            )
            if request.method in ("GET", "HEAD"):
                # No reload: the worker has the request, and each one would run a slow page again.
                return Response(why, 504, media_type="text/plain")
        else:
            why = (
                f"{worker} does not answer ({type(exc).__name__}). It may be restarting. "
                "If this stays, look at the terminal: the app may have an error."
            )
        unsent = isinstance(exc, (httpx.ConnectError, httpx.ConnectTimeout))
        if request.method not in ("GET", "HEAD") and not unsent:
            # Not a 503: ux-channel.js sends a POST again on 502, 503 and 504.
            return Response(f"The request may have run. {why}", 500, media_type="text/plain")
        retry = {"Retry-After": "1"}
        if request.method != "GET":
            return Response(f"{why} The request did not run.", 503, retry, "text/plain")
        page = f'<!doctype html><meta http-equiv="refresh" content="1"><title>Restarting</title><p>{why}</p>'
        return Response(page, 503, retry, "text/html")

    class EventStream(StreamingResponse):
        """Frees its connection and its count also when the browser left before the first piece."""

        held: AsyncExitStack

        async def __call__(self, scope, receive, send):
            async with self.held:
                await super().__call__(scope, receive, send)

    async def events(r: httpx.Response):
        """The body of an event stream, piece by piece. It has no end to wait for."""
        r.request.extensions["timeout"]["read"] = None  # a quiet stream is not a slow page
        try:
            async for piece in r.aiter_bytes():
                yield piece
        except httpx.TransportError:
            return  # the worker restarts; EventSource connects again

    async def forward_http(request):
        url = worker_url(request) + target(request)
        # Raw pairs, not dicts: a dict keeps one of two Cookie headers, and
        # httpx joins two Set-Cookie headers with ", " into one broken one.
        headers = [
            (k, v)
            for k, v in request.headers.raw
            if k.lower().decode("latin-1") not in hop
            and not k.lower().startswith(b"x-forwarded-")
            and k.lower() not in (b"forwarded", b"x-real-ip")
        ]
        # The worker believes these two from origin, so they are origin's own values.
        headers.append((b"x-forwarded-proto", proto(request).encode("latin-1")))
        headers.append((b"x-forwarded-for", request.client.host.encode("latin-1")))
        body = await request.body()  # before the count: a slow upload is not a running call
        # These retries are for the connect only, so no request is sent twice.
        wait = httpx.AsyncHTTPTransport(retries=2)
        async with AsyncExitStack() as held:
            try:
                if not await held.enter_async_context(counted(request)):
                    raise httpx.ConnectTimeout("the new worker did not come")
                client = await held.enter_async_context(
                    httpx.AsyncClient(transport=wait, timeout=answer_limit_s, follow_redirects=False)
                )
                r = await client.send(
                    client.build_request(request.method, url, headers=headers, content=body), stream=True
                )
                if r.headers.get("content-type", "").startswith("text/event-stream"):
                    resp = EventStream(events(r), status_code=r.status_code)
                    resp.held = held.pop_all()
                else:
                    content = await r.aread()
                    if b'"request_id"' in content and worker_for(request.scope["path"]) == "channel":
                        request.scope["uxcompose.told"] = True  # the action has its own line
                    # Starlette's own words: the app has no error page for this
                    if r.status_code == 500 and content == b"Internal Server Error" and (page := problem_page(request)):
                        return page
                    resp = Response(content=content, status_code=r.status_code)
            except httpx.TransportError as exc:
                return no_answer(request, exc)
        for k, v in r.headers.raw:
            if k.lower().decode("latin-1") not in hop:
                resp.raw_headers.append((k.lower(), v))
        return resp

    async def note(ws: WebSocket):
        """What the page must know: old code still runs, or new code does not start."""
        origin = ws.headers.get("origin")
        if origin and urlsplit(origin).netloc != ws.headers.get("host"):
            await ws.close(code=1008)
            return
        await ws.accept()
        here = _from_here(ws)
        said = {"note": "", "problems": []}
        gone = asyncio.create_task(ws.receive())
        try:
            while True:
                problems = [_with_editor(p) for p in reports.problems()] if reports and here else []
                if (now := {"note": note_for(gate.note, here=here), "problems": problems}) != said:
                    said = now
                    await ws.send_text(json.dumps(said))
                await asyncio.wait({gone}, timeout=0.3)
                if gone.done():
                    word = gone.result()
                    if word["type"] == "websocket.disconnect":
                        break
                    if reports and here:
                        reports.browser(str(word.get("text") or ""))
                    gone = asyncio.create_task(ws.receive())
        except (WebSocketDisconnect, RuntimeError):
            pass
        finally:
            gone.cancel()

    async def forward_ws(ws: WebSocket):
        async with counted(ws) as entered:
            if entered:
                await pump_ws(ws)
            else:
                await ws.close(code=1011)

    async def pump_ws(ws: WebSocket):
        worker = urlsplit(worker_url(ws))
        try:
            import websockets
        except ImportError:
            await ws.close(code=1011)
            return
        extra = [("X-Forwarded-Proto", proto(ws))]
        cookie = ws.headers.get("cookie")
        origin = ws.headers.get("origin")
        if cookie:
            extra.append(("Cookie", cookie))
        if origin:
            extra.append(("Origin", origin))
        try:
            # Accept after the worker does, with the subprotocol it chose.
            # The URL names the browser's Host; host= and port= are where it connects.
            async with websockets.connect(
                f"ws://{ws.headers['host']}{target(ws)}",
                host=worker.hostname,
                port=worker.port,
                proxy=None,
                additional_headers=extra,
                subprotocols=ws.scope.get("subprotocols") or None,
            ) as up:
                await ws.accept(subprotocol=up.subprotocol)

                async def client_to_worker():
                    while True:
                        msg = await ws.receive()
                        if msg["type"] == "websocket.disconnect":
                            await up.close(
                                _sendable_close(msg.get("code")), msg.get("reason") or ""
                            )
                            return
                        if msg.get("text") is not None:
                            await up.send(msg["text"])
                        elif msg.get("bytes") is not None:
                            await up.send(msg["bytes"])

                async def worker_to_client():
                    try:
                        async for raw in up:
                            if isinstance(raw, bytes):
                                await ws.send_bytes(raw)
                            else:
                                await ws.send_text(str(raw))
                    except websockets.ConnectionClosed:
                        pass
                    await ws.close(
                        code=_sendable_close(up.close_code), reason=up.close_reason or ""
                    )

                # Whichever side closes first ends the pair. gather() waited
                # on the open side forever, so a worker 1012 never reached
                # the browser and a closed tab kept the upstream socket.
                pumps = {
                    asyncio.create_task(client_to_worker()),
                    asyncio.create_task(worker_to_client()),
                }
                done, pending = await asyncio.wait(
                    pumps, return_when=asyncio.FIRST_COMPLETED
                )
                for task in pending:
                    task.cancel()
                await asyncio.gather(*pending, return_exceptions=True)
                for task in done:
                    task.result()
        except Exception:
            # Not accepted yet (worker down): this close refuses the handshake.
            if ws.client_state != WebSocketState.DISCONNECTED:
                await ws.close(code=1011)

    methods = ["GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"]
    forward = Starlette(
        routes=[
            WebSocketRoute(NOTE_PATH, note),
            WebSocketRoute("/", forward_ws),
            WebSocketRoute("/{path:path}", forward_ws),
            Route("/", forward_http, methods=methods),
            Route("/{path:path}", forward_http, methods=methods),
        ]
    )

    async def origin(scope, receive, send):
        why = None if scope["type"] == "lifespan" else host_refused(scope["headers"], hosts)
        if why is None and reports and scope["type"] == "http":
            started = time.monotonic()

            async def told(message):
                if message["type"] == "http.response.start" and not scope.get("uxcompose.told"):
                    took = (time.monotonic() - started) * 1000
                    reports.request(scope["method"], scope["path"], message["status"], took)
                await send(message)

            await forward(scope, receive, told)
        elif why is None:
            await forward(scope, receive, send)
        elif scope["type"] == "websocket":
            await send({"type": "websocket.close", "code": 1008, "reason": why})
        else:
            await PlainTextResponse(why, 403)(scope, receive, send)

    return origin


def _with_editor(problem: dict[str, Any]) -> dict[str, Any]:
    """The link that opens the file, when serve dev runs in the terminal of VS Code. No route and no process of ours."""
    file, line = problem.pop("full"), problem["line"]
    if file and os.environ.get("TERM_PROGRAM") == "vscode":
        problem["edit"] = f"vscode://file/{quote(file.replace(os.sep, '/').lstrip('/'), safe='/:')}:{line}"
    return problem


class _Stopped(Exception):
    """A stop signal arrived. ``run`` unwinds into its ``finally``."""


class _StopSignals:
    """SIGINT, SIGTERM and SIGHUP end ``run`` through its ``finally``.

    uvicorn.run catches SIGINT and SIGTERM, shuts the origin down,
    restores these handlers and then re-raises the signal. Before this,
    SIGTERM then hit the default handler, and the process died with its
    children still running. uvicorn does not catch SIGHUP, so it is
    forwarded as SIGTERM and the origin shuts down the same way.
    """

    NAMES = ("SIGINT", "SIGTERM", "SIGHUP", "SIGBREAK")  # SIGBREAK: Windows Ctrl-Break

    def __init__(self) -> None:
        self.signum = 0
        self._held = False
        self._saved: dict[int, object] = {}

    def install(self) -> None:
        """Take each stop signal, except one the parent ignores (``nohup``)."""
        for name in self.NAMES:
            sig = getattr(signal, name, None)
            if sig is not None and signal.getsignal(sig) is not signal.SIG_IGN:
                self._saved[sig] = signal.signal(sig, self._on_signal)

    def _on_signal(self, signum, frame) -> None:
        self.signum = self.signum or signum
        if self._held:
            return
        if signum == getattr(signal, "SIGHUP", None) and signal.SIGTERM in self._saved:
            signal.raise_signal(signal.SIGTERM)
            return
        raise _Stopped

    @contextmanager
    def held(self):
        """Hold a stop until this spawn returns, so its Popen is not lost."""
        self._held = True
        try:
            yield
        finally:
            self._held = False
        if self.signum:
            raise _Stopped

    def ignore(self) -> None:
        """Teardown runs once. A second Ctrl-C does not cut it short."""
        for sig in self._saved:
            signal.signal(sig, signal.SIG_IGN)

    def restore(self) -> None:
        """Put the old handlers back, then end by SIGTERM or SIGHUP as before.

        uvicorn re-raised SIGTERM, and SIGHUP had its default action.
        Ctrl-C returns 0 from ``run``.
        """
        for sig, handler in self._saved.items():
            signal.signal(sig, handler)
        if self.signum and self.signum != signal.SIGINT:
            signal.raise_signal(self.signum)


def _spawn(
    cmd: list[str],
    *,
    cwd: str,
    extra_env: dict[str, str] | None = None,
    pass_fds: tuple[int, ...] = (),
) -> subprocess.Popen:
    env = os.environ.copy()
    # Dev workers show component placeholders (spec §3); the parent env is untouched.
    env.setdefault("UX_COMPOSE_PLACEHOLDERS", "show")
    if extra_env:
        env.update(extra_env)
    if os.environ.get(LOG_ENV) == "debug":
        print("serve-dev:", " ".join(cmd), flush=True)
    job = _children_job()
    proc = subprocess.Popen(
        cmd,
        cwd=cwd,
        env=env,
        pass_fds=pass_fds,
        close_fds=True,
        start_new_session=True,
        # Windows: terminal Ctrl-C reaches origin alone; origin stops the rest.
        # Suspended until it is in the job, so nothing it starts escapes.
        creationflags=getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        | (_CREATE_SUSPENDED if job else 0),
    )
    if job:
        _join_job(proc, resume=True)
    return proc


_CREATE_SUSPENDED = 0x4
_job: list = []  # Windows: [handle], created once, never closed by us


def _children_job():
    """Windows: a Job Object that kills its members when its last handle
    closes. Only origin holds that handle, so any end of origin, a
    TerminateProcess too, ends every worker and watcher. None on POSIX.

    POSIX children outlive a SIGKILLed origin, as before. Linux
    PR_SET_PDEATHSIG is not used: it fires when the spawning *thread*
    exits, and a restart thread spawns the channel.
    """
    if sys.platform != "win32":
        return None
    if not _job:
        import ctypes
        from ctypes import wintypes

        class Basic(ctypes.Structure):
            _fields_ = [
                ("PerProcessUserTimeLimit", ctypes.c_int64),
                ("PerJobUserTimeLimit", ctypes.c_int64),
                ("LimitFlags", wintypes.DWORD),
                ("MinimumWorkingSetSize", ctypes.c_size_t),
                ("MaximumWorkingSetSize", ctypes.c_size_t),
                ("ActiveProcessLimit", wintypes.DWORD),
                ("Affinity", ctypes.c_size_t),
                ("PriorityClass", wintypes.DWORD),
                ("SchedulingClass", wintypes.DWORD),
            ]

        class Extended(ctypes.Structure):
            _fields_ = [
                ("BasicLimitInformation", Basic),
                ("IoInfo", ctypes.c_uint64 * 6),
                ("ProcessMemoryLimit", ctypes.c_size_t),
                ("JobMemoryLimit", ctypes.c_size_t),
                ("PeakProcessMemoryUsed", ctypes.c_size_t),
                ("PeakJobMemoryUsed", ctypes.c_size_t),
            ]

        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.CreateJobObjectW.restype = wintypes.HANDLE
        k32.CreateJobObjectW.argtypes = (ctypes.c_void_p, wintypes.LPCWSTR)
        k32.SetInformationJobObject.argtypes = (
            wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD,
        )
        handle = k32.CreateJobObjectW(None, None)
        info = Extended()
        info.BasicLimitInformation.LimitFlags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        # 9: JobObjectExtendedLimitInformation
        if not handle or not k32.SetInformationJobObject(
            handle, 9, ctypes.byref(info), ctypes.sizeof(info)
        ):
            raise OSError(ctypes.get_last_error(), "serve-dev: could not create the worker job")
        _job.append(handle)
    return _job[0]


def _nt_resume(handle) -> int:
    """NtResumeProcess on ``handle``; its NTSTATUS, negative on failure."""
    import ctypes
    from ctypes import wintypes

    ntdll = ctypes.WinDLL("ntdll")
    ntdll.NtResumeProcess.argtypes = (wintypes.HANDLE,)
    ntdll.NtResumeProcess.restype = ctypes.c_long
    return ntdll.NtResumeProcess(handle)


def _join_job(proc: subprocess.Popen | None, *, resume: bool = False) -> None:
    """Put ``proc`` in the job (Windows); ``resume`` starts a suspended one."""
    job = None if proc is None else _children_job()
    if job is None:
        return
    import ctypes
    from ctypes import wintypes

    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.AssignProcessToJobObject.argtypes = (wintypes.HANDLE, wintypes.HANDLE)
    handle = wintypes.HANDLE(int(proc._handle))
    joined = k32.AssignProcessToJobObject(job, handle)
    err = ctypes.get_last_error()
    if resume:
        status = _nt_resume(handle)
        if status < 0:  # NTSTATUS error: it would stay suspended yet look alive
            proc.kill()
            proc.wait()
            raise OSError(
                f"serve-dev: could not resume pid {proc.pid} "
                f"(NTSTATUS {status & 0xFFFFFFFF:#010x}); killed it"
            )
    if not joined:
        print(
            f"serve-dev: pid {proc.pid} is not tied to origin (error {err}); "
            "it may outlive a killed origin",
            file=sys.stderr,
        )


def ui_command(py: str, bind: list[str], reload_dirs: list[str], quiet: Sequence[str] = ()) -> list[str]:
    """The ui worker: ``hmr:asgi_factory`` under a ``*.py`` reloader.

    POSIX: uvicorn ``--reload``. Windows: uvicorn ``--reload`` restarts
    its worker with a CTRL_C_EVENT to the whole console, which stops
    origin too, and a worker in its own process group never sees it.
    There ``watchfiles`` (``--filter python``: ``*.py`` only, so CSS
    writes do not restart it) restarts a plain uvicorn instead.
    """
    app = ["ux_compose.cli.serve_dev:ui_worker", "--factory", "--reset-contextvars", *quiet, *bind]
    if sys.platform == "win32":
        return [
            py, "-m", "watchfiles",
            "--filter", "python",
            *(["--verbosity", "warning"] if quiet else []),
            "--target-type", "function",
            "--args", " ".join(app),
            "uvicorn.main",
            *reload_dirs,
        ]
    cmd = [
        py, "-m", "uvicorn", *app,
        "--reload",
        "--reload-include", "*.py",
        "--reload-exclude", "*.css",
        "--reload-exclude", "assets/*",
    ]
    for directory in reload_dirs:
        cmd.extend(["--reload-dir", directory])
    return cmd


def _killpg(proc: subprocess.Popen, sig: int) -> bool:
    """Send ``sig`` to the group ``proc`` leads. False when the group is empty."""
    try:
        os.killpg(proc.pid, sig)
    except (ProcessLookupError, PermissionError):
        return False
    return True


def _stop(*procs: subprocess.Popen | None, timeout: float = 3.0) -> None:
    """SIGTERM each child's process group, wait, then SIGKILL what is left.

    The group holds what the child started, such as the ui reloader's
    worker, and a group can outlive its leader. So this waits for the
    group to empty, not only for the Popen.
    """
    live = [p for p in procs if p is not None]
    if sys.platform == "win32":
        _stop_windows(live)
        return
    for proc in live:
        _killpg(proc, signal.SIGTERM)
    deadline = time.monotonic() + timeout
    for proc in live:
        try:
            proc.wait(timeout=max(0.0, deadline - time.monotonic()))
        except subprocess.TimeoutExpired:
            pass
    while time.monotonic() < deadline and any(_killpg(p, 0) for p in live):
        time.sleep(0.05)
    for proc in live:
        _killpg(proc, signal.SIGKILL)
        proc.wait()


def _stop_windows(live: list[subprocess.Popen]) -> None:
    """``taskkill /T /F`` each child's tree, the ui reloader's worker too.

    A hard stop: no console signal of ours reaches the ui on its own
    console. Dev state is in the sqlite bag, which survives a hard stop.
    """
    for proc in live:
        if proc.poll() is None:
            subprocess.run(
                ["taskkill", "/T", "/F", "/PID", str(proc.pid)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        proc.wait()


def listen_loopback() -> socket.socket:
    """Bind and listen on 127.0.0.1:0. Keep the socket — do not close it.

    uvicorn ``--fd`` inherits this listener. The port is owned from this
    bind until the worker process exits. No probe-and-close gap.
    """
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.bind(("127.0.0.1", 0))
    sock.listen(2048)
    sock.set_inheritable(True)
    return sock


def worker_bind(sock: socket.socket) -> tuple[list[str], tuple[int, ...]]:
    """uvicorn bind args and ``pass_fds`` for the worker on ``sock``.

    POSIX: the worker inherits the held listener (``--fd``). Windows has
    no ``pass_fds``, so the socket is closed and its port passed.
    """
    if sys.platform != "win32":
        return ["--fd", str(sock.fileno())], (sock.fileno(),)
    port = sock.getsockname()[1]
    # shortcut: the port is free from this close until uvicorn binds, and
    # the channel port again on every restart-channel (stop, then respawn).
    # Another process can take it then; worker_state refuses to route to
    # it. Upgrade if uvicorn grows a Windows socket handoff (its --fd
    # assumes an inherited POSIX fd).
    sock.close()
    return ["--host", "127.0.0.1", "--port", str(port)], ()


def _identity(key: str, port: int, nonce: str) -> bytes:
    # The port is in the proof, so a squatter cannot relay the challenge to our other worker.
    msg = f"{port}:{nonce}".encode()
    return hmac.new(key.encode(), msg, hashlib.sha256).hexdigest().encode()


def _with_identity(inner):
    """Answer ``IDENT_PATH`` with proof of the session key; pass the rest on."""
    key = os.environ[WORKER_KEY_ENV]

    async def app(scope, receive, send):
        if scope["type"] == "http" and scope["path"] == IDENT_PATH:
            nonce = dict(scope["headers"]).get(NONCE_HEADER, b"").decode("latin-1")
            proof = _identity(key, scope["server"][1], nonce)
            await send({"type": "http.response.start", "status": 200, "headers": []})
            await send({"type": "http.response.body", "body": proof})
            return
        await inner(scope, receive, send)

    return app


def ui_worker():
    """uvicorn factory for the ui: ``hmr:asgi_factory`` that can prove it is ours."""
    from ux_compose.doctor import imports_components
    from ux_compose.hmr import APP_ENV, attach_hmr, load_asgi

    owns = LoadedCode(os.environ[RELOAD_DIRS_ENV].split(os.pathsep)).owns
    records = watch("ui", os.environ[WORKER_KEY_ENV], lambda file: owns(os.path.normcase(os.path.abspath(file))))
    # Runs again at each saved .py file.
    if os.environ.get(NO_COMPONENTS_CSS_ENV) and imports_components("."):
        print(
            "serve-dev: the app imports ux_components now, and Tailwind started without it. "
            "Stop serve dev and start it again, or its components have no CSS.",
            file=sys.stderr,
            flush=True,
        )
    try:
        app = load_asgi(os.environ.get(APP_ENV, "app:asgi"))
    except (Exception, SystemExit) as exc:
        records.failed(exc)
        raise SystemExit(1) from None
    records.loaded()
    return _with_identity(watched(attach_hmr(app), records))


def channel_worker():
    """uvicorn factory for the channel: the app, able to prove it is ours and to say what it runs."""
    from ux_compose.hmr import APP_ENV, load_asgi

    owns = LoadedCode(os.environ[RELOAD_DIRS_ENV].split(os.pathsep)).owns
    records = watch("channel", os.environ[WORKER_KEY_ENV], lambda file: owns(os.path.normcase(os.path.abspath(file))))
    return _with_identity(load_worker(lambda: load_asgi(os.environ.get(APP_ENV, "app:asgi")), records))


_PORT_TAKEN = "serve-dev: another process took the {} worker port {} before it bound; not routing to it"


def _note_slow(what: str, started: float) -> float:
    """Say a worker is still starting; return when to say it again (30s)."""
    now = time.monotonic()
    print(f"serve-dev: {what} still starting after {now - started:.0f}s; waiting (Ctrl-C to stop)", file=sys.stderr)
    return now + 30


def worker_state(port: int, key: str) -> Literal["ours", "foreign", "closed"]:
    """Does our worker answer on ``port``? It must sign a fresh nonce with the session key.

    An open port proves nothing: on POSIX origin holds the listener itself, and on
    Windows the port was free for a moment.
    """
    nonce = secrets.token_hex(16)
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=2)
    try:
        conn.request("GET", IDENT_PATH, headers={NONCE_HEADER.decode(): nonce})
        resp = conn.getresponse()
        body = resp.read(256)
    except http.client.HTTPException:
        return "foreign"
    except OSError:
        return "closed"  # not listening yet, or not answering: keep waiting
    finally:
        conn.close()
    ok = resp.status == 200 and hmac.compare_digest(body, _identity(key, port, nonce))
    return "ours" if ok else "foreign"


def _ask_loaded(port: int, key: str) -> dict[str, Any] | None:
    """What the Channel worker runs and how much is open there. None: it does not answer."""
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=2)
    try:
        conn.request("GET", LOADED_PATH, headers={PROOF_HEADER.decode(): origin_proof(key)})
        return json.loads(conn.getresponse().read())
    except (OSError, http.client.HTTPException, ValueError):
        return None
    finally:
        conn.close()


def _watch_workers(
    ui: subprocess.Popen,
    stopping: threading.Event,
) -> None:
    """If the ui's reloader dies after bind, stop the origin process too.

    The ``ChannelKeeper`` starts a Channel worker that died again. Teardown sets
    ``stopping``: workers exit then because the origin stops them.
    """
    while not stopping.is_set():
        time.sleep(0.4)
        if stopping.is_set():
            continue
        if ui.poll() is not None:
            print(
                "serve-dev: the ui worker exited — stopping the origin process",
                file=sys.stderr,
            )
            if sys.platform == "win32":
                # os.kill on our own pid is TerminateProcess there: no teardown.
                signal.raise_signal(signal.SIGTERM)
            else:
                os.kill(os.getpid(), signal.SIGTERM)
            return


def run(
    *,
    app_ref: str,
    host: str,
    port: int,
    reload_dirs: list[str],
    cwd: str | None = None,
    css_watch: bool = True,
    tunnel: str = "none",
    tunnel_token: str | None = None,
    health_path: str = "/",
    health_timeout: float = 30.0,
    allow_hosts: Collection[str] = (),
    log: str = "info",
) -> int:
    """Start the css watcher + both workers, then block on the origin process.

    Clock body lives here. ``cli/__init__.py`` is argv only.
    """
    import uvicorn

    from ux_compose.doctor import imports_components
    from ux_compose.tailwind import start_tailwind_watch
    from ux_compose.cli.tunnel import (
        browse_host,
        parse_provider,
        start_tunnel,
        wait_for_health,
    )

    root = cwd or os.getcwd()
    ui_sock = listen_loopback()
    channel_sock = listen_loopback()
    ui_port = int(ui_sock.getsockname()[1])
    channel_port = int(channel_sock.getsockname()[1])
    ui_url = f"http://127.0.0.1:{ui_port}"
    channel_url = f"http://127.0.0.1:{channel_port}"
    ui_bind, ui_fds = worker_bind(ui_sock)
    channel_bind, channel_fds = worker_bind(channel_sock)

    os.environ[UI_URL_ENV] = ui_url
    os.environ[CHANNEL_URL_ENV] = channel_url
    os.environ["UXCOMPOSE_APP"] = app_ref
    worker_key = secrets.token_hex(16)
    prepare_shared_state(root)

    # The key goes to the workers only: not os.environ, so Tailwind and the tunnel never see it.
    reports = Reports(worker_key, level=log)
    os.environ[LOG_ENV] = log
    logging.getLogger("asyncio").addFilter(lambda record: not a_browser_left(record))
    session_env = {
        **reports.env,
        **dev_session_env(os.environ),
        WORKER_KEY_ENV: worker_key,
        RELOAD_DIRS_ENV: os.pathsep.join(dict.fromkeys([root, *(os.path.join(root, d) for d in reload_dirs)])),
    }
    py = sys.executable
    provider = parse_provider(tunnel)
    stop = _StopSignals()
    css_watcher = None
    first = Standby(worker_key)  # a first start that fails says why, and which files can repair it
    tunnel_holder: list = [None]
    hosts = {name.lower() for name in (host, *allow_hosts)}  # the tunnel adds its own

    def _tunnel_worker() -> None:
        try:
            wait_for_health(
                port,
                host=host,
                path=health_path,
                timeout=health_timeout,
            )
            handle = start_tunnel(provider, port, token=tunnel_token, host=host)
            tunnel_holder[0] = handle
            if handle:
                # shortcut: joined after start; ngrok and cloudflared are one
                # native process each. Spawn suspended (like _spawn) if one forks.
                _join_job(handle.process)
                hosts.add((urlsplit(handle.public_url).hostname or "").lower())
                print(f"tunnel[{handle.provider}]: {handle.public_url}")
        except Exception as exc:
            print(f"tunnel failed: {exc}", file=sys.stderr)

    if provider != "none":
        threading.Thread(
            target=_tunnel_worker, name="uxcompose-tunnel", daemon=True
        ).start()

    channel_app = ["ux_compose.cli.serve_dev:channel_worker", "--factory"]
    # The workers tell origin, which writes the terminal.
    quiet = [] if log == "debug" else ["--log-level", "warning", "--no-access-log"]
    channel_cmd = [py, "-m", "uvicorn", *channel_app, "--reset-contextvars", *quiet, *channel_bind]
    ui_cmd = ui_command(py, ui_bind, reload_dirs, quiet)

    channel_holder: list = [None, None]  # the worker, and the next one until it takes over
    ui_proc = None
    # A respawn that races shutdown either lands before teardown reads
    # channel_holder, or sees ``stopping`` and does not spawn.
    stopping = threading.Event()
    spawn_lock = threading.Lock()
    pid_written = False

    def _swap_channel(fresh: bool) -> tuple[str, dict[str, str]]:
        """Put a new Channel worker in the place of the old one. Returns why not, or "", and what it ran."""
        not_cleared = "The stored state could not be cleared: look at the terminal"
        started = time.monotonic()  # a slow start is not a failed one; see the first bind
        notice = started + 8

        def tick() -> None:
            nonlocal notice
            keeper.hear()
            if time.monotonic() > notice:
                notice = _note_slow("channel worker (restart)", started)

        try:
            with Standby(worker_key) as standby:
                with spawn_lock:
                    if stopping.is_set():
                        return "serve dev stops", {}
                    new = channel_holder[1] = _spawn(
                        channel_cmd,
                        cwd=root,
                        extra_env={**session_env, **standby.env},
                        pass_fds=channel_fds,
                    )
                while (error := standby.heard()) is None:
                    if new.poll() is not None:
                        error = f"It ended with exit code {new.returncode}: look at the terminal"
                        break
                    if stopping.is_set():
                        return "serve dev stops", {}
                    tick()
                ran = standby.files
                if error:
                    return error, ran
                if fresh and not clear_shared_state():
                    return not_cleared, ran
                _stop(channel_holder[0])
                with spawn_lock:
                    channel_holder[:] = [new, None]
                # Again: a call that was open in the old worker may have written.
                if fresh and not clear_shared_state():
                    print(f"serve-dev: {not_cleared}", file=sys.stderr, flush=True)
                standby.go()
            while not stopping.is_set():
                if new.poll() is not None:
                    return f"It ended with exit code {new.returncode}: look at the terminal", ran
                state = worker_state(channel_port, worker_key)
                if state == "ours":
                    print(f"serve-dev: channel worker restarted {channel_url} (pid {new.pid})", flush=True)
                    return "", ran
                if state == "foreign":
                    return _PORT_TAKEN.format("channel", channel_port), ran
                tick()
                time.sleep(0.15)
            return "serve dev stops", ran
        finally:
            if channel_holder[1] is not None:
                _stop(channel_holder[1])
                channel_holder[1] = None

    def channel_alive() -> bool:
        proc = channel_holder[0]
        return proc is not None and proc.poll() is None

    stop.install()
    try:
        if css_watch:
            with stop.held():
                # Suspended until in the job, like _spawn: a node_modules/.bin
                # tailwind.cmd starts node.exe, which must not escape.
                css_watcher = start_tailwind_watch(
                    cwd=root, creationflags=_CREATE_SUSPENDED if _children_job() else 0
                )
                _join_job(css_watcher, resume=True)
        with stop.held():
            channel_holder[0] = _spawn(
                channel_cmd,
                cwd=root,
                extra_env={**session_env, **first.env},
                pass_fds=channel_fds,
            )
        no_components = css_watcher is not None and not imports_components(root)
        with stop.held():
            ui_proc = _spawn(
                ui_cmd,
                cwd=root,
                extra_env={
                    **session_env,
                    "UXCOMPOSE_APP": app_ref,
                    NO_COMPONENTS_CSS_ENV: "1" if no_components else "",
                },
                pass_fds=ui_fds,
            )
        ui_sock.close()
        # No wall-clock limit: a cold start on a loaded machine is slow, not
        # failed. A worker exit or a foreign port ends the wait; Ctrl-C too.
        started = time.monotonic()
        notice = started + 12
        why = None
        while True:
            ended = channel_holder[0].poll() is not None  # before heard(): its last word counts
            if why is None and (why := first.heard()) == "":
                first.go()
            if ended and not (why and first.files):  # no file of the app ran: no save can repair it
                print(
                    f"serve-dev: channel worker exited {channel_holder[0].returncode}",
                    file=sys.stderr,
                )
                return 1
            if ui_proc.poll() is not None:
                print(f"serve-dev: ui worker exited {ui_proc.returncode}", file=sys.stderr)
                return 1
            states = [
                (name, p, worker_state(p, worker_key))
                for name, p in (("ui", ui_port), ("channel", channel_port))
            ]
            for name, p, state in states:
                if state == "foreign":
                    print(_PORT_TAKEN.format(name, p), file=sys.stderr)
                    return 1
            if (why and first.files) or all(state == "ours" for _, _, state in states):
                break
            if time.monotonic() > notice:
                waiting = " and ".join(name for name, _, state in states if state != "ours")
                notice = _note_slow(f"{waiting} worker", started)
            time.sleep(0.15)
        if why:
            _stop(channel_holder[0])
            channel_holder[0] = None
        pid = "none" if why else channel_holder[0].pid
        session = REDIS_URL_ENV if redis_url() else os.environ.get(STATE_STORE_ENV)
        print(
            f"serve-dev: origin http://{browse_host(host)}:{port}  "
            f"ui {ui_url} (reload *.py)  "
            f"channel {channel_url} (new code when nothing is open, pid {pid})  "
            f"session {session}"
        )
        try:
            import watchfiles  # noqa: F401
        except ImportError:
            print(
                "serve-dev: install watchfiles so CSS writes do not reload the ui worker "
                "(pip install watchfiles)",
                file=sys.stderr,
            )
        clear_restart_files(root)
        keeper = ChannelKeeper(
            gate=_gate,
            roots=session_env[RELOAD_DIRS_ENV].split(os.pathsep),
            ask=lambda: _ask_loaded(channel_port, worker_key),
            alive=channel_alive,
            swap=_swap_channel,
            request=lambda: take_restart_request(root),
            answer=lambda token, status: write_restart_result(root, token, status),
            stopping=stopping,
        )
        if why:
            keeper.started({}, why, first.files)
        threading.Thread(target=keeper.run, name="serve-dev-channel", daemon=True).start()
        write_pid(root)
        pid_written = True
        threading.Thread(
            target=_watch_workers,
            args=(ui_proc, stopping),
            name="serve-dev-workers",
            daemon=True,
        ).start()
        uvicorn.run(
            make_origin_asgi(hosts=hosts, gate=_gate, reports=reports),
            host=host,
            port=port,
            reset_contextvars=True,
            timeout_graceful_shutdown=STOP_WAIT_S,
            access_log=log == "debug",
            log_level="info" if log == "debug" else "warning",
        )
        return 0
    except _Stopped:
        return 0
    finally:
        stop.ignore()
        first.close()
        with spawn_lock:
            stopping.set()
        if pid_written:
            clear_pid(root)
        _stop(ui_proc, *channel_holder, css_watcher)
        handle = tunnel_holder[0]
        if handle is not None:
            handle.close()
        drop_shared_state(root)
        reports.close()
        try:
            channel_sock.close()
        except OSError:
            pass
        stop.restore()
