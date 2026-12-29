"""Product HTTP pipeline — order of the process.

Authors never import this. Maintainers always do.

    asgi, kind = open(name=..., host=..., asgi_app=...)
    asgi = bind(asgi=asgi, kind=kind, core=..., document=..., wrap=..., resolve_unit=...)

open() creates the process. bind() mounts Document (CSP/static) then pages.
``wrap=`` is the author HTML shell (None = fragment, no synthesized wrap).
Product path is ``build(document=, wrap=document)``. Channel is attached by
build() *before* bind(), once the ASGI object exists. Do not invent a
Document-absent live-client or string primary.
"""
from __future__ import annotations

from typing import Any, Callable, Optional

from ux_compose.routing.core import DirectoryRoutes

__all__ = ["open", "bind", "KIND_FASTAPI", "KIND_ASGI"]

KIND_FASTAPI = "fastapi"
KIND_ASGI = "asgi"


def check(host: str, asgi_app: Any = None) -> str:
    """The normalized host. ValueError for an unknown one, or an app that cannot take the pages."""
    want = (host or "auto").lower().strip()
    if want not in ("auto", "fastapi", "asgi"):
        raise ValueError("unknown host %r — use auto|fastapi|asgi" % host)
    fastapi = hasattr(asgi_app, "include_router") and hasattr(asgi_app, "state")  # an APIRouter has no state
    if asgi_app is not None and (want == "asgi" or not fastapi):
        raise ValueError(
            "asgi_app must be a FastAPI app, with host='auto' or 'fastapi'. "
            "For another ASGI app leave asgi_app out and mount the app that build() returns"
        )
    return want


def open(
    *,
    name: str = "App",
    host: str = "auto",
    asgi_app: Any = None,
    openapi: bool = False,
) -> tuple[Any, str]:
    """Return (asgi_or_none, kind) where kind is fastapi | asgi.

    host:
      auto     — FastAPI if importable, else DirectoryASGI
      fastapi  — fail closed if FastAPI missing
      asgi     — DirectoryASGI (Starlette serves the files); None here, bind() makes it
      other    — ValueError, and so is an asgi_app that is no FastAPI app

    openapi:
      False (default) — FastAPI ``docs_url`` / ``redoc_url`` / ``openapi_url``
        are None so product pages can own ``/docs``.
      True — Swagger / ReDoc / OpenAPI JSON at the FastAPI defaults.
    """
    want = check(host, asgi_app)
    if asgi_app is not None:
        return asgi_app, KIND_FASTAPI

    if want in ("auto", "fastapi"):
        try:
            from ux_compose.routing.fastapi import create

            return create(name, openapi=openapi), KIND_FASTAPI
        except ImportError:
            if want == "fastapi":
                raise ImportError(
                    "host='fastapi' requires fastapi. pip install fastapi"
                )
    return None, KIND_ASGI


_UNSET = object()


def bind(
    *,
    asgi: Any,
    kind: str,
    core: DirectoryRoutes,
    document: Any = None,
    wrap: Any = _UNSET,
    resolve_unit: Optional[Callable] = None,
    mounted: Optional[list] = None,
    partial: Optional[Callable[[Any], bool]] = None,
) -> Any:
    """Attach Document runtimes + page routes. Returns the ASGI app.

    ``document`` is mounted on both hosts: CSP middleware and SafeStatic.
    ``wrap`` is the HTML shell for page GET.

    ``build()`` passes the author Document as ``wrap`` and the (possibly
    synthesized) Document as ``document``. A synthesized Document is
    mount-only — wrapping GET with a shell the author did not write drops
    HTML-string fragments (ux-dom treats a positional str as script src).

    Omit ``wrap`` to wrap with ``document`` (other callers). Pass
    ``wrap=None`` to mount without wrapping.

    ``partial(request_or_scope)`` true answers a page GET with the bare
    fragment (``build(use_htmx=True)`` passes the htmx predicate).
    """
    if wrap is _UNSET:
        wrap = document

    if not core.records:
        core.discover()

    if kind != KIND_FASTAPI:
        from ux_compose.routing.asgi import DirectoryASGI

        if isinstance(asgi, DirectoryASGI):
            if wrap is not None and getattr(asgi, "document", None) is None:
                asgi.document = wrap
            if partial is not None:
                asgi.partial = partial
        else:
            pages = DirectoryASGI(core, document=wrap, partial=partial)
            if hasattr(asgi, "include_router"):
                pages.answer_after(asgi.router)  # after the Channel and every later route or mount
            else:
                asgi = pages

    if document is not None and hasattr(document, "mount") and hasattr(asgi, "add_middleware"):
        document.mount(asgi)
        if mounted is not None:
            mounted.append("document")

    if kind == KIND_FASTAPI:
        from ux_compose.routing import fastapi as http

        http.bind(asgi, core, document=wrap, resolve_unit=resolve_unit, partial=partial)
    return asgi
