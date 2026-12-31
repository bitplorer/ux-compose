# Host recipes — HTML, JSON, stream

> **Diátaxis:** how-to · **Layer:** ux-compose
> Map: [INDEX.md](../INDEX.md). Law: [reference/host.md](../reference/host.md).

Return a value from `render()`. The host picks the HTTP container. You do not
import `HTMLResponse` / `JSONResponse` / `StreamingResponse` unless you opt in
to a stream-prepared tag tree.

Composition root stays:

```python
from ux_compose import build

app = build(__file__, name="Shop")
```

---

## HTML page (default)

`routes/hello.py` → `GET /hello`. `render()` is a fragment. The host puts the HTML page around it: with the title, a
Content Security Policy, the script of the app and `/css/output.css`. An update after an action is the fragment alone.

Other tags in `<head>` need a `Document` of your own. It replaces the one of `build()`, so it names all of that itself:

```python
from ux_compose import build
from ux_dom import Channel, Csp, Document, XElement
from ux_dom.dom import link, meta, title

document = Document(
    head=[
        meta(charset="utf-8"),
        meta(name="viewport", content="width=device-width, initial-scale=1"),
        title("Shop"),
        link(rel="icon", href="/static/shop.svg"),
        link(rel="stylesheet", href="/css/output.css"),
    ],
    body=[],
    ensure_csrf_token=False,
).use(XElement(), Csp.auto(), Channel.optional())

app = build(__file__, document=document)
```

What each page shows, such as a header with links, belongs in `wrap=`, not in `render()` (an update would nest it).
`brand_wrap` makes a header with the brand:

```python
from ux_compose.brand import brand_wrap

app = build(__file__, document=document, wrap=brand_wrap(document, brand="Acme"))
```

`wrap=None` sends each fragment without a page.

`Component.render()` stays the `#hello` fragment. The page has the brand once,
an update after an action has none.

```python
from ux_compose import Component, MorphState, action, div, span

class Hello(Component):
    n = MorphState(0)

    def render(self):
        return div(span(self.n))

    @action
    def inc(self):
        self.n += 1
```

`@action` asks for no permission of its own. The button gets the action with
`**bind(self.inc)`, and with it the signed Cap (`data-channel-cap`) without which
the action does not run.

L1 without HTTP: return a ux-dom tag tree. A `str` still serializes as
`text/html` (not JSON, not streamed) but is not a Document-absent product path.
A `str` / `bytes` body is untrusted: ux-dom `sanitize_html` drops scripts,
handlers, unsafe URLs and `data-channel-*`, so a button made with `bind()`
belongs in a tree. Return `markupsafe.Markup(html)` only for HTML you trust.
The same holds for morph HTML: `update_with(html=str)`,
`ux_behavior.update(target, str)` and a motion `enter(html=str)` are
sanitized on the wire (which also drops `hx-*` / `x-*`); a tree `render()`
and `Markup` go as written.

Path params: `routes/shop/[sku].py` → `GET /shop/{sku}`.

```python
class Sku:
    def render(self, sku: str):
        return div(sku, id="sku")
```

`render` takes every part of the address by its name; without one the app does not start. With `num: int` it gets a
number, and `/shop/oak` is a 404.

An action has no address. In one, `self.sku` raises, and an update of the page after an action raises too. So put what an
action changes into a component of its own, and let the button send what it needs:

```python
class Cart(Component):  # in components/cart.py
    items = MorphState(())

    def render(self):
        return div(f"{len(self.items)} in the cart")

    @action
    def buy(self, sku: str = ""):
        self.items = (*self.items, sku)


class Sku(Component):  # routes/shop/[sku].py
    def render(self, sku: str):
        return div(sku, button("Buy", **bind(Cart().buy, sku=sku)), Cart())
```

In a page and in an action `Cart()` is the cart of the app, with the state of this visitor. So an action of another
component can write `Cart().items = ()` too, and end with `return update_with(Cart())`.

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
same process, `app.asgi`. A route may have the path of a page: the page
answers GET and HEAD, the route its own methods. Where the route answers GET, the
page does not answer HEAD either.

```python
app = build(__file__)

@app.asgi.get("/api/health")
def health():
    return {"ok": True}

from fastapi import Depends

@app.asgi.post("/api/import", dependencies=[Depends(app.csrf_guard)])
async def import_rows(rows: list[dict]):
    return {"saved": await save(rows)}
```

`app.csrf_guard` answers 403 to a POST that another site may have sent. Put it
on every POST route that acts for the visitor. A `<form>` on your own page
passes; `fetch` with JSON sends `X-Channel: 1`. It is no login, and it needs a
Channel.

Do not write a route that runs actions, and never one that mints the Cap itself:
then everyone who reaches the route has the permission. Forms need no route.

### Forms

```python
from ux_compose import action, bind, button, input_, label, post_form

def render(self):
    return post_form(
        label("Note", input_(name="note")),
        button("Save", type="submit", **bind(self.save)),
    )

@action(caps=("note.write",))
def save(self, note: str = ""): ...
```

`post_form(...)` makes a form that works with `ux-channel.js` and without it.
Without the script the browser posts it to Channel, with the Cap that the page was
painted with. After a success the visitor is back on the page (303).
After a refusal the page is painted again with status 422: the message is in the
form, the error at its field, and the typed text is kept (never a password, a
one-time code, card data or a file).

Rules for the fields can stand in the type of the parameter, see [FORMS.md](FORMS.md).
For what only your app knows, raise `ValidationError` before you change state:

```python
from ux_compose import ValidationError

@action(caps=("note.write",))
def save(self, note: str = ""):
    if not note.strip():
        raise ValidationError("Check the note", fields={"note": "Write something."})
```

With the script the component is painted again, without it the page: the same message, the
same error at the same field. Nothing of it is stored, so it is gone with the next success
or reload. A form has one action button; put a second action in a
`post_form(...)` of its own.

- **The page can run once more after a refused form.** It is a GET of the same
  visitor through the whole app, so your login and access checks run again, and a
  redirect or an error of the page is what the visitor gets. A page that counts its
  views counts that one too.
- The page after a success is a new page read. What it should say ("Order placed") goes
  into `MorphState`: a page read shows `RefState` as it was declared.
- **A Cap is not a permission check.** It says that this page offered this action to
  this visitor. Check role and ownership in the action as well: both can change while
  the page is open. `may_order()` in `apps/atelier_shop/shop.py` is such a check.
- The visitor can read what the form holds, the bound values too. They cannot change them.
- `@action(once=True)` is for what must happen one time, such as placing an order: a
  second click gets the first answer. Several workers need `REDIS_URL` for that; without
  it a production app warns at boot.
- An `async def` action lets other clicks of the same visitor run at each `await`. A limit
  checked before the `await` can be passed by then: check it after, right before you write.
  With several workers only the store can decide, such as a unique key in your database.
- A page with Caps goes out with `Cache-Control: private, no-store`. Any other page has
  `private, no-cache` if you set none ([all cases](../reference/host.md#visitor-identity)).
- A page that takes more than 10 seconds, such as a live stream, is not painted again: the
  visitor gets a short page with the message. For another answer give Channel a painter of
  your own with `channel.form_page(fn)`.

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
build(__file__, host="auto")      # FastAPI if installed
build(__file__, host="fastapi")   # fail closed if missing
build(__file__, host="asgi")      # DirectoryASGI; FastAPI only carries the live Channel
# any other host= → ValueError
```

---

## See also

[reference/host.md](../reference/host.md) — payload table, path law, file map,
future protocol. [PATH.md](PATH.md) — full product path.
