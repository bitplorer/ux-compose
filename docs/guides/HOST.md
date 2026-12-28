# Host recipes — HTML, JSON, stream

> **Diátaxis:** how-to · **Layer:** ux-compose
> Map: [INDEX.md](../INDEX.md). Law: [reference/host.md](../reference/host.md).

Return a value from `render()`. The host picks the HTTP container. You do not
import `HTMLResponse` / `JSONResponse` / `StreamingResponse` unless you opt in
to a stream-prepared tag tree.

Composition root stays:

```python
from pathlib import Path
from ux_compose.build import build
from document import document

app, asgi, bundle = build(
    Path(__file__).parent,
    host="auto",
    live="auto",
    document=document,
)
```

---

## HTML page (default)

`routes/hello.py` → `GET /hello`. `render()` is a fragment. The host wraps
the **author** Document (CSP, shell, stylesheet). A synthesized Document
(tests that omit `document=`) is mounted for CSP/static only — it does not
swallow the fragment. Product path is `build(document=, wrap=document)`.
`Document.use(Channel.optional())` owns Channel client tags. `live="null"`
stays a bare fragment.

The brand bar belongs on the author Document, not inside `render()` (morph
would nest the brand). Use `brand_wrap` so nav brand is GET-only:

```python
from ux_compose.brand import brand_wrap
from document import document

app, asgi, bundle = build(
    PACKAGE,
    document=document,
    wrap=brand_wrap(document, brand="Acme"),
)
```

`Component.render()` stays the `#hello` fragment. Clock A GET includes the
brand once; Clock B morph HTML has brand=0.

```python
from ux_compose import Component, MorphState, action, div, span, update_with

class Hello(Component):
    id = "hello"
    n = MorphState(0)

    def render(self):
        return div(span(str(int(self.n or 0))), id=self.id)

    @action(caps=())
    def inc(self):
        self.n = int(self.n or 0) + 1
        return update_with(self)
```

`@action(caps=())` is open mint / no Cap predicate (Intent still requires the
control-minted cap under Cap Host require). Stamp the button with
`control("hello.inc")` so GET HTML carries `data-channel-cap`.

L1 without HTTP: return a ux-dom tag tree. A `str` still serializes as
`text/html` (not JSON, not streamed) but is not a Document-absent product path.
A `str` / `bytes` body is untrusted: ux-dom `sanitize_html` drops scripts,
handlers and unsafe URLs. Return `markupsafe.Markup(html)` only for HTML you
trust. The same holds for morph HTML: `update_with(html=str)`,
`ux_behavior.update(target, str)` and a motion `enter(html=str)` are
sanitized on the wire (which also drops `hx-*` / `x-*`); a tree `render()`
and `Markup` go as written.

Path params: `routes/shop/[sku].py` → `GET /shop/{sku}`.

```python
class Sku:
    def render(self, sku: str = ""):
        return div(sku, id="sku")
```

---

## JSON from a page unit

Return a `dict` (or a list of dicts). No `JSONResponse`. Document is not wrapped.

```python
# routes/health.py → GET /health   application/json
class Health:
    def render(self):
        return {"ok": True, "n": 1}
```

---

## JSON on the FastAPI process (extra API)

Page units stay `render()`. Extra endpoints are ordinary FastAPI routes on the
same process `build()` returned.

```python
from fastapi import Depends

app, asgi, bundle = build(PACKAGE, document=document)

@asgi.get("/api/health")
def health():
    return {"ok": True}

@asgi.post("/act/{name}", dependencies=[Depends(app.csrf_guard)])
async def act(name: str, sku: str = ""):
    if name not in PUBLIC_ACTIONS:      # your allow-list: never fall through to capped actions
        return {"ok": False}
    # Run as this request's visitor: a once Cap bound to the visitor cookie.
    result = await app.submit_intent_async(name, mint=True, once=True, args={"sku": sku})
    return {"ok": bool(getattr(result, "ok", False))}
```

`app.csrf_guard` answers 403 to a POST that another site may have sent. Put it
on every POST route that acts for the visitor. A `<form>` on your own page
passes; `fetch` with JSON sends `X-Channel: 1`. It is no login, and it needs a
Channel.

A bare `app.dispatch` has no visitor, so it cannot write per-visitor
(session) state. Keep it for tests and scripts.

Do not put `get` / `post` on the Component. FastAPI must not inspect classmethods.

Swagger is off by default so `routes/docs.py` can own GET `/docs` (Document
wrap). Opt in with `build(openapi=True)` or `settings.OPENAPI = True`.

---

## Stream

Return a generator or async generator. No `StreamingResponse` wrap. No Document
wrap (chunked body has no `Content-Length`; CSP stamp cannot run after the
first byte unless you opt into ux-dom stream prepare). `str` / `bytes` chunks
go through ux-dom `sanitize_html_stream`; tree and `Markup` chunks are sent as
written. A stream with no safe HTML boundary in 1 MiB fails closed (500
before the first byte, aborted after it).

```python
class Ticks:
    def render(self):
        def gen():
            yield "<div>a</div>"
            yield "<div>b</div>"
        return gen()
```

Stream a tag tree (nonce stamp, then chunks):

```python
from ux_dom.response.starlette import StreamingResponse

class Live:
    def render(self):
        tree = div("…", id="live")
        return StreamingResponse(tree)
```

Do not set `router.route_class = StreamingRoute`. That is leftover ux-dom.

---

## Swap host without rewriting units

```python
build(PACKAGE, host="auto")      # FastAPI if installed
build(PACKAGE, host="fastapi")   # fail closed if missing
build(PACKAGE, host="asgi")      # DirectoryASGI; FastAPI only carries the live Channel
# any other host= → ValueError
```

---

## See also

[reference/host.md](../reference/host.md) — payload table, path law, file map,
future protocol. [PATH.md](PATH.md) — full product path.
