"""Pure ASGI adapter — DirectoryRoutes without FastAPI.

Degrade path (host="asgi"), not a peer product. Clock A still holds:
resolve → render → payload dispatch. HTML goes through apply_html_document.
The Document's runtimes (``Csp``) add their middleware through
``add_middleware``, as on FastAPI. Files (package static, ``/css``) go through
Starlette's own router, so ``build()`` needs Starlette.
"""
from __future__ import annotations

import inspect
import logging
import re
from functools import cached_property
from typing import Any, Callable, Optional
from urllib.parse import quote

from ux_compose.routing.core import (
    DirectoryRoutes,
    DirectoryRoutesError,
    RouteRecord,
    RouterHooks,
    apply_html_document,
    is_json_payload,
    is_stream_payload,
    open_html_stream,
    _non_identifier_param,
)

logger = logging.getLogger("ux_compose.routing.asgi")

__all__ = ["DirectoryASGI", "match_record"]


def _compile_path(path: str) -> tuple[re.Pattern[str], list[str]]:
    bad = _non_identifier_param(path)
    if bad is not None:
        raise DirectoryRoutesError(
            f"path parameter {bad!r} is not a Python identifier"
        )
    names: list[str] = []
    parts = []
    for seg in path.split("/"):
        if seg.startswith("{") and seg.endswith("}"):
            name = seg[1:-1]
            names.append(name)
            parts.append(rf"(?P<{name}>[^/]+)")
        else:
            parts.append(re.escape(seg))
    return re.compile("/".join(parts)), names


def match_record(
    records: list[RouteRecord],
    method: str,
    path: str,
) -> Optional[tuple[RouteRecord, dict[str, str]]]:
    """The page for exactly ``path``, which is ``scope["path"]`` as every middleware saw it.

    Never decode or repair it here (a missing or extra slash, a newline): the
    page would answer for a path that a guard did not check.
    """
    method_u = method.upper()
    for rec in records:
        if rec.method.upper() != method_u and not (
            method_u == "HEAD" and rec.method.upper() == "GET"
        ):
            continue
        if "{" not in rec.path:
            if rec.path == path:
                return rec, {}
        else:
            try:
                rx, _names = _compile_path(rec.path)
            except DirectoryRoutesError:
                continue
            m = rx.fullmatch(path)
            if m:
                return rec, m.groupdict()
    return None


METHODS = ("GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS")


def route_for(routes: list, scope: dict, method: str) -> Any:
    """The first route that takes ``method`` on this path."""
    from starlette.routing import Match

    return next((r for r in routes if r.matches({**scope, "method": method})[0] is Match.FULL), None)


def route_methods(routes: list, scope: dict) -> set[str]:
    """The methods that a route takes on this path."""
    return {m for m in METHODS if route_for(routes, scope, m) is not None}


def answer_other_methods(router: Any, answer: Callable, also: Callable[[dict], bool] = lambda scope: False) -> None:
    """``answer`` instead of the router's 405, which knows only the first route on the path; ``also`` where it is true."""
    from starlette.routing import Match

    inner = router.middleware_stack

    async def app(scope: dict, receive: Callable, send: Callable) -> None:
        found = {r.matches(dict(scope))[0] for r in router.routes} if scope["type"] == "http" else ()
        only_partial = Match.PARTIAL in found and Match.FULL not in found
        await (answer if only_partial or found and also(scope) else inner)(scope, receive, send)

    router.middleware_stack = app


def _invoke(rec: RouteRecord, hooks: RouterHooks, path_params: dict) -> Any:
    resolve = hooks.resolve_unit if hooks else None
    if rec.kind == "explicit" and rec.handler is not None:
        handler = rec.handler
        try:
            return handler(**path_params) if path_params else handler()
        except TypeError:
            return handler()
    page_cls = rec.page_cls
    if page_cls is None:
        return None
    inst = None
    if resolve is not None:
        inst = resolve(page_cls, rec.path, rec.name)
    if inst is None:
        inst = page_cls()
    render = getattr(inst, "render", None) or getattr(inst, "__render__", None)
    if callable(render):
        try:
            return render(**path_params) if path_params else render()
        except TypeError:
            return render()
    return inst


def _body_bytes(result: Any) -> bytes:
    try:
        from ux_dom.response.serialize import to_html_bytes

        return to_html_bytes(result)
    except Exception:
        if result is None:
            return b""
        if isinstance(result, (bytes, bytearray)):
            return bytes(result)
        return str(result).encode("utf-8")


def _encode(result: Any) -> tuple[bytes, bytes]:
    """Return (body, content-type). Payload type picks media type."""
    if is_json_payload(result):
        import json

        return json.dumps(result).encode("utf-8"), b"application/json"
    return _body_bytes(result), b"text/html; charset=utf-8"


def _chunk_bytes(chunk: Any) -> bytes:
    if chunk is None:
        return b""
    if isinstance(chunk, (bytes, bytearray, memoryview)):
        return bytes(chunk)
    return str(chunk).encode("utf-8")


async def _send_stream(send: Callable, iterable: Any, *, content_type: bytes) -> None:
    """Send a sanitized stream; the status line goes out first.

    An error mid-stream is logged and the body ends; its text is not sent.
    ``HtmlStreamOverflow`` is raised instead (fail closed): the response
    gets no final chunk, so the server drops the connection and the client
    sees a cut-off response, not a whole one.
    """
    await send(
        {
            "type": "http.response.start",
            "status": 200,
            "headers": [(b"content-type", content_type)],
        }
    )
    try:
        if hasattr(iterable, "__aiter__"):
            async for chunk in iterable:
                data = _chunk_bytes(chunk)
                if data:
                    await send(
                        {"type": "http.response.body", "body": data, "more_body": True}
                    )
        else:
            for chunk in iterable:
                data = _chunk_bytes(chunk)
                if data:
                    await send(
                        {"type": "http.response.body", "body": data, "more_body": True}
                    )
    except Exception as exc:
        from ux_dom.response import HtmlStreamOverflow

        if isinstance(exc, HtmlStreamOverflow):
            logger.exception("DirectoryASGI stream overflow; response aborted")
            raise
        logger.exception("DirectoryASGI stream failed")
        await send({"type": "http.response.body", "body": b"", "more_body": False})
        return
    await send({"type": "http.response.body", "body": b"", "more_body": False})


class DirectoryASGI:
    """Pure ASGI application over :class:`DirectoryRoutes`.

    No FastAPI import. Uses ux-dom ``to_html_bytes`` when
    present; otherwise stringifies the render result.
    """

    def __init__(
        self,
        core: DirectoryRoutes,
        *,
        document: Any = None,
        partial: Optional[Callable[[Any], bool]] = None,
    ) -> None:
        if not core.records:
            core.discover()
        self.core = core
        self.hooks = core.hooks or RouterHooks()
        self.document = document
        self.partial = partial
        self._routes: list = []
        self._inner: Callable = self._respond
        self._app: Callable = self._dispatch
        self._records = list(core.records)
        for rec in self._records:
            if "{" in (rec.path or ""):
                _compile_path(rec.path)

    @property
    def route_table(self) -> list:
        return self.core.route_table()

    def add_middleware(self, middleware: Callable, **options: Any) -> None:
        """Starlette's verb: the last middleware added is the outermost."""
        self._app = middleware(self._app, **options)

    def add_route(self, path: str, endpoint: Callable, **options: Any) -> None:
        """Starlette's verb; a route answers before the pages."""
        self._router.add_route(path, endpoint, **options)

    def mount(self, path: str, app: Callable, name: Optional[str] = None) -> None:
        """Starlette's verb; a mount answers before the pages."""
        self._router.mount(path, app, name)

    def answer_after(self, router: Any) -> None:
        """The pages answer what no route of ``router`` takes, also on the path of one with other methods."""
        self._routes = router.routes
        router.default = self._respond
        answer_other_methods(router, self._respond)

    @cached_property
    def _router(self) -> Any:
        from starlette.middleware.exceptions import ExceptionMiddleware
        from starlette.routing import Router

        router = Router(redirect_slashes=False)
        self.answer_after(router)
        # StaticFiles raises HTTPException for its 404 and 405.
        self._inner = ExceptionMiddleware(router)
        return router

    async def __call__(self, scope: dict, receive: Callable, send: Callable) -> None:
        await self._app(scope, receive, send)

    async def _dispatch(self, scope: dict, receive: Callable, send: Callable) -> None:
        await self._inner(scope, receive, send)

    async def _respond(self, scope: dict, receive: Callable, send: Callable) -> None:
        if scope["type"] == "websocket":
            await send({"type": "websocket.close"})  # before accept: the server answers 403
            return
        if scope["type"] != "http":
            await send({"type": "http.response.start", "status": 404, "headers": []})
            await send({"type": "http.response.body", "body": b"", "more_body": False})
            return

        method = scope.get("method", "GET")
        path = scope["path"]
        hit = match_record(self._records, method, path)
        # Where a route answers GET, HEAD of the page would go past what guards that route.
        own_get = route_for(self._routes, scope, "GET") is not None if self._routes else False
        if hit is None or own_get:
            allow = route_methods(self._routes, scope) if self._routes else set()
            if not own_get and match_record(self._records, "GET", path):
                allow |= {"GET", "HEAD"}
            exact = path.rstrip("/")
            if not allow and exact != path and match_record(self._records, "GET", exact):
                # As FastAPI: the client asks again, so a guard sees the exact path.
                # A page path starts with one slash and quote() encodes "\", so the
                # location stays on this host.
                location = quote(exact).encode()
                if query := scope.get("query_string"):
                    location += b"?" + query
                headers = [(b"location", location), (b"content-length", b"0")]
                await send({"type": "http.response.start", "status": 307, "headers": headers})
                await send({"type": "http.response.body", "body": b"", "more_body": False})
                return
            body = b"Method Not Allowed" if allow else b"Not Found"
            payload = b"" if str(method).upper() == "HEAD" else body
            await send(
                {
                    "type": "http.response.start",
                    "status": 405 if allow else 404,
                    "headers": [
                        (b"content-type", b"text/plain; charset=utf-8"),
                        (b"content-length", str(len(body)).encode()),
                        *([(b"allow", ", ".join(sorted(allow)).encode())] if allow else []),
                    ],
                }
            )
            await send(
                {"type": "http.response.body", "body": payload, "more_body": False}
            )
            return

        rec, params = hit
        stream = None
        vary = False
        try:
            result = _invoke(rec, self.hooks, params)
            if inspect.isawaitable(result):
                result = await result
            if is_stream_payload(result):
                if str(method).upper() == "HEAD":
                    await send(
                        {
                            "type": "http.response.start",
                            "status": 200,
                            "headers": [
                                (b"content-type", b"text/html; charset=utf-8"),
                            ],
                        }
                    )
                    await send(
                        {"type": "http.response.body", "body": b"", "more_body": False}
                    )
                    return
                stream = await open_html_stream(result)
            elif not is_json_payload(result):
                vary = self.partial is not None
                fragment = vary and self.partial(scope)
                result = apply_html_document(None if fragment else self.document, result)
            if stream is None:
                body, content_type = _encode(result)
            status = 200
        except Exception:
            logger.exception("DirectoryASGI request failed")
            body = b"Internal Server Error"
            content_type = b"text/plain; charset=utf-8"
            status = 500
            stream = None
            vary = False

        if stream is not None:
            await _send_stream(send, stream, content_type=b"text/html; charset=utf-8")
            return

        outbound = b"" if str(method).upper() == "HEAD" else body
        headers = [
            (b"content-type", content_type),
            (b"content-length", str(len(body)).encode()),
        ]
        if vary:
            # Fragment or full page by HX-Request: caches must key on it.
            headers.append((b"vary", b"HX-Request"))
        await send({"type": "http.response.start", "status": status, "headers": headers})
        await send({"type": "http.response.body", "body": outbound, "more_body": False})
