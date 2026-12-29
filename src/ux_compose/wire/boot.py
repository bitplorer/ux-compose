"""
wire/ is the package door that may import ux_channel, MotionChannel, or CEK.
This module is one of three files in that door (boot.py, caps.py, cek.py).

Isolation Law is enforced by package structure + doctor.
Product code and the public surface of ux_compose never import from here
except through the controlled App.use_channel / use_motion paths.

Attach order (Attach Order Law):
    Document.use(Motion, MotionChannel, ...); Channel.boot(asgi); Behavior.attach(asgi).

Behavior.attach(asgi) owns Channel.boot(asgi). Passing a Channel instance as
the asgi argument makes Channel.boot call include_router on Channel — that
is the include_router soft-fail. This module never does that.
"""

from __future__ import annotations

import asyncio
import dataclasses
import difflib
import hashlib
import hmac
import json
import os
import weakref
from collections.abc import Callable
from contextlib import contextmanager
from functools import partial
from typing import Any, Iterator
from urllib.parse import unquote

from ux_compose import visitor
from ux_compose.component import painting_for


_channels: weakref.WeakSet[Any] = weakref.WeakSet()  # those of this process


def _is_asgi_app(obj: Any) -> bool:
    """True for a FastAPI app. A Channel, an APIRouter and a plain Starlette app are not."""
    return hasattr(obj, "include_router") and hasattr(obj, "state")


def _is_channel(obj: Any) -> bool:
    return (
        obj is not None
        and type(obj).__name__ == "Channel"
        and hasattr(obj, "registry")
        and hasattr(obj, "mint")
    )


def _bind_wire(behavior: Any, channel: Any) -> None:
    """Set Behavior._wire without re-booting Channel (no include_router)."""
    if behavior is None or channel is None:
        return
    if getattr(behavior, "_wire", None) is None:
        behavior._wire = channel


def _bridge(behavior: Any, channel: Any) -> None:
    if behavior is None or channel is None:
        return
    from ux_compose.wire.caps import bridge_actions

    bridge_actions(behavior, channel)
    _channels.add(channel)


def count_actions() -> Callable[[], int]:
    """From now on: how many actions run in this process, also when their request has ended.
    """
    channels = list(_channels)
    return lambda: sum(ch.registry.actions_running() for ch in channels)


def watch_actions(tell: Callable[..., None]) -> None:
    """From now on ``tell`` hears what each action did: its name, result and time, and what it painted."""

    def after(intent: Any, result: Any) -> Any:
        painted = [str(op.get("target")) for op in result.ops if op.get("op") in ("morph", "swap")]
        error = result.error
        tell(
            "action",
            name=intent.action,
            ok=result.ok,
            code=str(error.code) if error else "",
            message=str(error.message) if error else "",
            ms=float(result.meta.get("duration_ms") or 0),
            painted=painted,
        )
        return result

    for channel in _channels:
        channel.registry.after(after)


def hide_tokens(text: str) -> str:
    """``text`` without signed tokens, such as a Cap."""
    # shortcut: a private name of ux-channel; it needs a public one before this lands
    from ux_channel.devtools.trace import _SIGNED

    return _SIGNED.sub("***", text)


def visitor_key(channel: Any) -> bytes:
    """Visitor-cookie signing key, derived from the Channel secret.

    A separate purpose key: a visitor cookie can never pass as a Cap.
    """
    secret = str(channel.config.secret).encode("utf-8")
    return hmac.new(secret, b"ux-compose/visitor/v1", hashlib.sha256).digest()


def _bind_visitors(channel: Any, asgi: Any, behavior: Any) -> None:
    """Caps run only for the visitor they were minted for.

    The Channel principal is the request's subject (``visitor.resolve``):
    the host's logged-in user, else the sign-in or the anonymous visitor of the
    signed cookie. On a real ASGI app, ``VisitorMiddleware`` finds it once per
    request, reads session state as that visitor (``reading_as``, or
    ``no_visitor`` without one), and sets the cookie. ``sign_in`` keeps its
    records in the Channel's state store.
    """
    from ux_channel.host import no_visitor, reading_as

    from ux_compose.wire.caps import principal_for

    key = visitor_key(channel)

    def principal(request: Any) -> Any:
        scope = getattr(request, "scope", None) or {}
        visit = scope.get(visitor.SCOPE_KEY) or visitor.resolve(key, scope)
        return principal_for(visit.subject, visit.user)

    @contextmanager
    def reading(subject: str | None) -> Iterator[None]:
        with painting_for(behavior), reading_as(subject) if subject else no_visitor():
            yield

    channel.registry.auth_resolver = principal
    if asgi is not None:
        from starlette.middleware import Middleware

        # Innermost (add_middleware inserts outermost): it must see scope["user"]
        # from an AuthenticationMiddleware added before use_channel.
        sign_ins = visitor.SignIns(
            key,
            channel.state,
            partial(channel.revoke_subject, for_good=True),
            channel.config.session_ttl_s,
        )
        asgi.user_middleware.append(
            Middleware(visitor.VisitorMiddleware, key=key, reading=reading, sign_ins=sign_ins)
        )


def attach_channel(
    app: Any,
    *,
    channel: Any = None,
    config: Any = None,
    asgi_app: Any = None,
    secret: str | None = None,
    channel_settings: dict[str, Any] | None = None,
) -> Any:
    """
    Attach Channel to the App / Behavior. Called only from App.use_channel().

    Isolation-safe host adapter:
      - If *asgi_app* is FastAPI/Starlette, Behavior.attach(asgi) owns
        Channel.boot so include_router lands on the real ASGI app.
      - If *channel* is already a Channel, bind it as _wire — never
        Channel.boot(channel) / Behavior.attach(channel).
      - Headless (no ASGI): Channel.boot(config=) for mint/submit tests.
        Without config or secret it reads UX_CHANNEL_SECRET, then
        UX_BEHAVIOR_SECRET; only without either is the secret random.
        A refused secret raises (fail closed).
      - Compose door is Channel.boot (not ActionRegistry.from_config —
        that name is not a frozen wire import). Boot applies the same
        Cap adapter as from_config when cek != off. Do not assume
        classic CapService after boot with cek=require.

    Returns the Channel instance (or None if ux-channel is used later by the host).
    Raises ImportError with a clear progressive message if ux-channel is absent.
    """
    try:
        from ux_channel import Channel, ChannelConfig  # Isolation: only here
    except ImportError as e:
        raise ImportError(
            "ux-channel is required (Python ≥3.14). "
            "ux-compose hard-depends on the pinned specialist stack. "
            "Isolation: attach only through App.use_channel (wire/)."
        ) from e

    behavior = getattr(app, "_behavior", None)
    if behavior is None and hasattr(app, "use_behavior"):
        app.use_behavior()
        behavior = getattr(app, "_behavior", None)

    if channel is not None and not _is_channel(channel):
        raise TypeError(f"use_channel(channel=) needs a booted Channel, got {type(channel).__name__}")
    if asgi_app is not None and not _is_asgi_app(asgi_app):
        raise TypeError(f"use_channel(asgi_app=) needs a FastAPI app, got {type(asgi_app).__name__}")
    if asgi_app is not None and asgi_app.middleware_stack is not None:
        raise RuntimeError("use_channel must run before the ASGI app starts")

    settings = channel_settings or {}
    if settings:
        from ux_behavior.wire import OWN_SETTINGS

        if own := sorted(OWN_SETTINGS & settings.keys()):
            raise TypeError(f"channel_settings= does not take {', '.join(own)}")
        known = [field.name for field in dataclasses.fields(ChannelConfig)]
        for name in settings:
            if name not in known:
                near = difflib.get_close_matches(name, known, n=1)
                raise TypeError(
                    f"channel_settings= has no setting {name!r}" + (f"; did you mean {near[0]!r}?" if near else "")
                )
        # Names only ChannelConfig has: attach() takes arguments of its own, such as region=.
        ChannelConfig.development(**settings)

    # Already a Channel instance — bind only, never boot/attach as asgi
    if channel is not None:
        _bind_wire(behavior, channel)
        _bridge(behavior, channel)
        return channel

    # Behavior.attach owns Channel.boot on real ASGI
    if asgi_app is not None:
        attach_kwargs: dict[str, Any] = dict(settings)
        if secret is not None:
            attach_kwargs["secret"] = secret
        # Any attach failure must raise: a short secret, a REDIS_URL
        # Channel.boot refuses, anything else. The default leaves the
        # process up with no Caps.
        behavior.strict_attach = True
        behavior.attach(asgi_app, **attach_kwargs)
        ch = getattr(behavior, "_wire", None)
        _bridge(behavior, ch)
        if ch is not None:
            _bind_visitors(ch, asgi_app, behavior)
            _bind_form_page(ch, asgi_app)
        return ch

    # Headless: the secret Behavior.attach would take. DEBUG decides the settings.
    if config is None:
        from ux_behavior.wire import attach_secret_problem, debug_requests_dev

        secret = secret or os.environ.get("UX_CHANNEL_SECRET") or os.environ.get("UX_BEHAVIOR_SECRET")
        if secret and (problem := attach_secret_problem(secret=secret)):
            raise RuntimeError(problem)
        if secret and not debug_requests_dev():
            config = ChannelConfig.production(secret, allow_memory_stores=True, **settings)
        else:
            config = ChannelConfig.development(secret=secret or "", **settings)
    ch = Channel.boot(config=config)
    _bind_wire(behavior, ch)
    _bridge(behavior, ch)
    _bind_visitors(ch, None, behavior)
    return ch


PAINT_S = 10.0  # shortcut: one limit for every app; a slower page needs its own form_page


def _bind_form_page(channel: Any, asgi: Any) -> None:
    """After a refused form without ``ux-channel.js``: read its page again and show the refusal on it.

    The page is a GET of the same visitor through the whole app, so its own access check runs
    again. A redirect or an error of the page is the answer. If the page does not show the form,
    Channel's short page has the message.
    """
    from starlette.responses import Response

    async def form_page(request: Any, page: str, result: Any, typed: dict[str, Any]) -> Any:
        posted = await request.form()  # Starlette keeps it from the first read
        try:
            signed = json.loads(str(posted.get("_ux_args") or "{}"))
        except ValueError:
            signed = None  # no form of the page has it
        refused = visitor.Refused(
            action=str(posted.get("_ux_action") or ""),
            args=signed,
            message=str(result.error.message),
            fields=result.error.fields or {},
            typed=typed,
            running=result.error.code == "unavailable",
        )
        path, _, query = page.partition("?")
        scope = {
            **request.scope,
            "method": "GET",
            "path": unquote(path),
            "raw_path": path.encode(),
            "query_string": query.encode(),
            "headers": [h for h in request.scope["headers"] if h[0] not in (b"content-type", b"content-length")],
            visitor.REFUSED: refused,
        }
        status, headers, body = 500, [], bytearray()
        asked = False

        async def receive() -> dict[str, Any]:
            nonlocal asked
            if asked:
                await asyncio.Event().wait()  # no disconnect; the app cancels this
            asked = True
            return {"type": "http.request", "body": b"", "more_body": False}

        async def send(message: Any) -> None:
            nonlocal status, headers
            if message["type"] == "http.response.start":
                status, headers = message["status"], message.get("headers", [])
            elif message["type"] == "http.response.body":
                body.extend(message.get("body", b""))

        async with asyncio.timeout(PAINT_S):  # a page that never ends
            await asgi(scope, receive, send)
        if status < 300 and not refused.shown:
            return None
        response = Response(bytes(body), status)
        response.raw_headers += [h for h in headers if h[0].lower() != b"content-length"]
        return response

    channel.form_page(form_page)


def _as_runtime(obj: Any) -> Any:
    """Document.use wants instances (XElement(), Csp.auto(), Motion()).

    Passing the class makes ``document.mount`` call ``served_files()``
    unbound (``missing self``).
    """
    if obj is None:
        return None
    if isinstance(obj, type):
        try:
            return obj()
        except TypeError:
            return obj
    return obj


def attach_motion(document: Any = None) -> tuple[Any, Any]:
    """
    Return (Motion, MotionChannel) **instances** for Document.use(...).
    Raises ImportError if ux-motion is absent.
    """
    try:
        from ux_motion import Motion, MotionChannel  # Isolation: only here
    except ImportError as e:
        raise ImportError(
            "ux-motion is required (Python ≥3.14). "
            "ux-compose hard-depends on the pinned specialist stack."
        ) from e
    motion = _as_runtime(Motion)
    channel = _as_runtime(MotionChannel)
    if document is not None and hasattr(document, "use"):
        document.use(motion, channel)
    return motion, channel


def attach_document_runtimes(
    document: Any,
    *,
    motion: bool = False,
    htmx: bool = False,
) -> Any:
    """
    Attach progressive runtimes to a Document. Controlled door only.

    Default control plane is stack-native (XElement + Csp). HTMX is **opt-in**
    via ``htmx=True`` — never a hard dependency of compose.
    """
    try:
        from ux_dom import XElement, Csp  # type: ignore
    except ImportError as exc:
        raise ImportError(
            "ux-dom is required (Python ≥3.14). "
            "ux-compose hard-depends on the pinned specialist stack."
        ) from exc

    runtimes: list[Any] = [XElement(), Csp.auto()]
    if htmx:
        from ux_compose.htmx import Htmx

        runtimes.insert(1, Htmx())
    if motion:
        motion_rt, channel_rt = attach_motion()
        runtimes.extend([motion_rt, channel_rt])
    # Channel scripts are typically attached via Channel.boot / Document.use
    if document is not None and hasattr(document, "use"):
        document.use(*runtimes)
    return document


__all__ = ["attach_channel", "attach_motion", "attach_document_runtimes"]
