"""Atelier of Patterns host.

Isolation Law: never imports ux_channel or CEK.
Channel attaches only through App.use_channel(asgi_app=...).
One Document owns the HTML shell.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from ux_compose import (
    App,
    doctor,
    link,
    meta,
    script,
    title,
    div,
)
from ux_compose.brand import GET_BRAND_ATTR

from apps.atelier_studio.surround import (
    catalog_page,
    foot,
    html_of,
    nav,
    pattern_page,
    toast_host,
)
from examples.catalog import PATTERNS, all_components, by_slug
from apps.atelier_shop.shop import catalog_grid
from apps.pulseboard.app import register_board
from apps.pulseboard.surround import compose as pulseboard_compose
from ux_compose.htmx import Htmx
from ux_compose.live_client import CHANNEL_JS_URL
from ux_dom import Document, XElement

try:
    from fastapi import FastAPI
    from fastapi.responses import FileResponse, HTMLResponse, Response
    HAS_FASTAPI = True
except ImportError:  # pragma: no cover
    HAS_FASTAPI = False
    FastAPI = None  # type: ignore


_STATIC = Path(__file__).resolve().parent / "static"
_IDIOMORPH = _STATIC / "idiomorph.min.js"

def _document():
    return Document(
        head=[
            meta(charset="utf-8"),
            meta(name="viewport", content="width=device-width, initial-scale=1"),
            meta(name="color-scheme", content="light only"),
            title("Atelier of Patterns"),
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
            script(src="https://cdn.tailwindcss.com"),
            link(rel="stylesheet", href="/pulseboard/static/css/pulseboard.css"),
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
UX = App.boot("AtelierStudio", strict_caps=True)
UX.use_dom(DOCUMENT)
UX.use_behavior()
UX.add(*all_components())
register_board(UX)


def _inst(cid: str):
    b = UX.behavior
    get = getattr(b, "get", None)
    if callable(get):
        try:
            return get(cid)
        except Exception:
            pass
    return None


def _wrap_get(*main_kids: Any, flash: str = ""):
    """Document brand bar — nav/foot/toast live outside the stage fragment."""
    flash_nodes = []
    if flash:
        from ux_compose import p as p_tag

        flash_nodes = [p_tag(flash, className="status status-ok", role="status")]
    return DOCUMENT(
        div(
            nav(level=int(UX.level), label=UX.level.label),
            **{GET_BRAND_ATTR: True},
        ),
        *flash_nodes,
        *main_kids,
        foot(),
        toast_host(),
        script(src=CHANNEL_JS_URL),
    )


def _html_response(tree: Any, *, status_code: int = 200):
    if HAS_FASTAPI:
        return HTMLResponse(html_of(tree), status_code=status_code)
    return html_of(tree)


def _index(*, flash: str = ""):
    inner = catalog_page()
    return _wrap_get(div(*inner, className="wrap"), flash=flash)


def _pattern_widget(slug: str):
    row = by_slug(slug)
    if row is None:
        return None, None
    inst = _inst(getattr(row["component"], "id", ""))
    extras = []
    for cls in row.get("companions") or ():
        extra = _inst(getattr(cls, "id", ""))
        if extra is not None:
            extras.append(extra.render())
    widget = inst.render() if inst is not None else div("missing", id="stage")
    if extras:
        widget = div(widget, *extras)
    return row, widget


def _pattern(slug: str):
    row, widget = _pattern_widget(slug)
    if row is None or widget is None:
        return _index(flash="Unknown pattern")
    parts = pattern_page(row, widget)
    return _wrap_get(div(*parts, className="wrap"))


def _pulseboard(*, room: str = "overview"):
    stage = pulseboard_compose(room=room, atelier=True, prefix="/pulseboard")
    return DOCUMENT(
        stage,
        script(src=CHANNEL_JS_URL),
        script(src="/pulseboard/static/pulseboard.js"),
    )


def _shop() -> str:
    from ux_compose import h1, p, section

    cart = _inst("cart")
    stage = div(catalog_grid(), cart.render(), id="stage", className="layout")
    inner = (
        section(
            p("Product app", className="kicker"),
            h1("Quiet pieces for a working house."),
            p(
                "The same Cart class as examples/cart.py, live-safe: lines are skus in MorphState, "
                "counts derived, dirty as MorphState, checkout under a Cap.",
                className="lede",
            ),
            className="hero",
        ),
        stage,
    )
    return _wrap_get(div(*inner, className="wrap"))


def build_asgi():
    if not HAS_FASTAPI:
        return None
    asgi = FastAPI(title="Atelier of Patterns")
    UX.use_channel(asgi_app=asgi)
    UX.use_motion()
    UX.use_cek()
    DOCUMENT.mount(asgi)

    @asgi.get("/", response_class=HTMLResponse)
    def index():
        return _html_response(_index())

    @asgi.get("/p/{slug}", response_class=HTMLResponse)
    def pattern(slug: str):
        row = by_slug(slug)
        if row is None:
            return _html_response(_index(flash="Unknown pattern"), status_code=404)
        return _html_response(_pattern(slug))

    @asgi.get("/shop", response_class=HTMLResponse)
    def shop():
        return _html_response(_shop())

    @asgi.get("/pulseboard", response_class=HTMLResponse)
    def pulseboard():
        return _html_response(_pulseboard(room="overview"))

    @asgi.get("/pulseboard/pipeline", response_class=HTMLResponse)
    def pulseboard_pipeline():
        return _html_response(_pulseboard(room="pipeline"))

    @asgi.get("/pulseboard/signals", response_class=HTMLResponse)
    def pulseboard_signals():
        return _html_response(_pulseboard(room="signals"))

    @asgi.get("/pulseboard/static/{rest:path}")
    def pulseboard_static(rest: str):
        from apps.pulseboard.settings import BASE_DIR

        path = (BASE_DIR / "static" / rest).resolve()
        root = (BASE_DIR / "static").resolve()
        if root not in path.parents and path != root:
            return Response(status_code=404)
        if not path.is_file():
            return Response(status_code=404)
        media = "text/css" if path.suffix == ".css" else "application/javascript"
        return FileResponse(path, media_type=media)

    @asgi.get("/health")
    def health():
        return {
            "ok": True,
            "app": "AtelierStudio",
            "level": int(UX.level),
            "label": UX.level.label,
            "patterns": len(PATTERNS),
            "document": True,
            "channel": UX._channel is not None,
            "motion": bool(UX._motion),
            "player": "/ux-pkg/ux-motion/static/ux-motion-player.js",
            "idiomorph": _IDIOMORPH.is_file(),
        }

    @asgi.get("/favicon.svg")
    def favicon():
        svg = """<svg xmlns=\"http://www.w3.org/2000/svg\" viewBox=\"0 0 100 100\">
<rect width=\"100\" height=\"100\" rx=\"20\" fill=\"#161513\"/>
<text x=\"50\" y=\"58\" font-size=\"56\" text-anchor=\"middle\"
  font-family=\"Georgia, serif\" fill=\"#f3efe6\">A</text>
</svg>"""
        return Response(content=svg, media_type="image/svg+xml")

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
app = asgi
