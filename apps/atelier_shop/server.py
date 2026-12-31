"""Atelier shop host — FastAPI + Document SSoT + Channel via wire/.

Isolation Law: this module never imports ux_channel or CEK.
Channel attaches only through App.use_channel(asgi_app=...).
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from ux_compose import (
    App,
    doctor,
    title,
    meta,
    link,
    script,
    header,
    main,
    footer,
    section,
    a,
    h1,
    p,
    span,
    div,
)
from ux_compose.brand import GET_BRAND_ATTR
from ux_compose.helpers import _serialize_tree
from ux_compose.htmx import Htmx
from ux_compose.live_client import CHANNEL_JS_URL
from ux_behavior.wire import debug_requests_dev
from ux_dom import Document, XElement

from apps.atelier_shop.shop import Cart, catalog_grid

try:
    from fastapi import FastAPI
    from fastapi.responses import FileResponse, HTMLResponse, Response
    HAS_FASTAPI = True
except ImportError:  # pragma: no cover
    HAS_FASTAPI = False
    FastAPI = None  # type: ignore


def _document():
    return Document(
        head=[
            meta(charset="utf-8"),
            meta(name="viewport", content="width=device-width, initial-scale=1"),
            meta(name="color-scheme", content="light only"),
            title("Atelier — Linen & Object"),
            meta(name="theme-color", content="#f3efe6"),
            link(rel="icon", type="image/svg+xml", href="/favicon.svg"),
            link(rel="preconnect", href="https://fonts.googleapis.com"),
            link(
                rel="preconnect",
                href="https://fonts.gstatic.com",
                crossorigin="anonymous",
            ),
            link(
                rel="stylesheet",
                href="https://fonts.googleapis.com/css2?family=Fraunces:opsz,wght@9..144,500;9..144,600&family=Source+Sans+3:wght@400;500;600&display=swap",
            ),
            link(rel="stylesheet", href="/static/css/atelier.css"),
            script(src="/static/idiomorph.min.js"),
            script(src="/ux-pkg/ux-motion/static/ux-motion-player.js"),
        ],
        body=[],
        ensure_csrf_token=False,
    ).use(
        XElement(),
        Htmx(),
    )


DOCUMENT = _document()


_STATIC = Path(__file__).resolve().parent / "static"
_IDIOMORPH = _STATIC / "idiomorph.min.js"
UX = App.boot("Atelier", strict_caps=True)
UX.use_dom(DOCUMENT)
UX.use_behavior()
UX.add(Cart)


def _html(tree: Any) -> str:
    if tree is None:
        return ""
    if isinstance(tree, str):
        return tree
    return _serialize_tree(tree)


def _html_response(tree: Any, *, status_code: int = 200):
    if HAS_FASTAPI:
        return HTMLResponse(_html(tree), status_code=status_code)
    return _html(tree)


def _wrap_get(child: Any):
    """Document brand bar — header/hero/footer live outside the stage fragment."""
    level = int(UX.level)
    label = UX.level.label
    return DOCUMENT(
        header(
            a("Atelier", span("Linen & Object"), href="/", className="brand"),
            div(
                "Studio table · ",
                span(f"L{level} {label}", className="level-chip"),
                className="nav-meta",
            ),
            className="top wrap",
            **{GET_BRAND_ATTR: True},
        ),
        main(
            section(
                p("Table of the week", className="kicker"),
                h1("Quiet pieces for a working house."),
                p(
                    "Four objects. Linen, oak, wool, clay. The bag lives on this page; placing an order is a capability, not a click.",
                    className="lede",
                ),
                className="hero",
            ),
            child,
            className="wrap",
        ),
        footer(
            span("Atelier · capability-secured checkout"),
            span("No account. Works without JavaScript."),
            className="foot wrap",
        ),
        script(src=CHANNEL_JS_URL),
    )


def _page():
    cart = UX.behavior.get("cart")
    return _wrap_get(div(catalog_grid(cart), cart.render(), id="stage", className="stage"))


def build_asgi():
    if not HAS_FASTAPI:
        return None
    asgi = FastAPI(title="Atelier")
    # Channel via wire door — Isolation held. Behavior.attach owns Channel(...).
    UX.use_channel(asgi_app=asgi)
    UX.use_motion()
    UX.use_cek()
    DOCUMENT.mount(asgi)

    @asgi.get("/", response_class=HTMLResponse)
    def index():
        return _html_response(_page())

    @asgi.get("/health")
    def health():
        paths = [getattr(r, "path", "") for r in asgi.routes]
        return {
            "ok": True,
            "app": "Atelier",
            "level": int(UX.level),
            "label": UX.level.label,
            "document": True,
            "channel": UX._channel is not None,
            "motion": bool(getattr(UX, "_motion", False)),
            "player": "/ux-pkg/ux-motion/static/ux-motion-player.js",
            "idiomorph": _IDIOMORPH.is_file(),
            "css": (_STATIC / "css" / "atelier.css").is_file(),
            "routes": [p for p in paths if p],
        }

    @asgi.get("/favicon.svg")
    def favicon():
        svg = """<svg xmlns=\"http://www.w3.org/2000/svg\" viewBox=\"0 0 100 100\">
<rect width=\"100\" height=\"100\" rx=\"20\" fill=\"#161513\"/>
<text x=\"50\" y=\"58\" font-size=\"56\" text-anchor=\"middle\"
  font-family=\"Georgia, serif\" fill=\"#f3efe6\">A</text>
</svg>"""
        return Response(content=svg, media_type="image/svg+xml")

    @asgi.get("/og.jpg")
    def og_card():
        from pathlib import Path
        for candidate in (
            Path("/workspace/public/og.jpg"),
            Path(__file__).resolve().parents[3] / "public" / "og.jpg",
        ):
            if candidate.is_file():
                return Response(candidate.read_bytes(), media_type="image/jpeg")
        return Response(status_code=404)


    @asgi.get("/static/idiomorph.min.js")
    def idiomorph_js():
        if not _IDIOMORPH.is_file():
            return Response(status_code=404)
        return FileResponse(_IDIOMORPH, media_type="application/javascript")

    @asgi.get("/static/css/atelier.css")
    def atelier_css():
        css = _STATIC / "css" / "atelier.css"
        if not css.is_file():
            return Response(status_code=404)
        return FileResponse(css, media_type="text/css")

    if debug_requests_dev():

        @asgi.get("/doctor")
        def doctor_endpoint():
            report = doctor([], fail=False)
            return {
                "ok": report.ok,
                "level": report.level_available,
                "capabilities": report.capabilities,
                "diagnostics": report.diagnostics,
            }

    return asgi


asgi = build_asgi()
app = asgi  # uvicorn apps.atelier_shop.server:app


if __name__ == "__main__":
    print("Level:", int(UX.level), UX.level.label)
    print("Document SSoT:", True)
    print("FastAPI:", asgi is not None)
    if asgi is not None:
        print("Routes:", [getattr(r, "path", None) for r in asgi.routes])
        print("Serve: uxcompose serve dev apps.atelier_shop.server:app --host 127.0.0.1 --port 8080")
