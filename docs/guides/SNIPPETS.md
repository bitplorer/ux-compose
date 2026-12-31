# ux-compose — snippets

> **Diátaxis:** how-to · copy-paste patterns from the public API (`__all__` / CLI).
> Map: see this package `docs/INDEX.md`.

Composition root. Imports specialists. Sole product CLI: uxcompose.

Every block is meant to run (or to be the exact fragment you drop into a running app). Names are public exports. If code and this page disagree, **code wins**.

**12 snippets**: install, a component, the CLI, motion, `build()`, the brand bar and what a page can return.

### Public names in this cookbook

`update_with`, `scene`, `rise`, `notify`, `doctor`, `App`, `Component`, `MorphState`, `action`, `bind`, `div`, `button`, `morph_play`, `Path`, `scan_surfaces`, `validate_surfaces`, `mount_surfaces`, `build`, `Level`

## Contents

- [Product path](#co-install)
- [A component with a state](#co-core)
- [bind(): a button and its action](#co-bind)
- [doctor() laws](#co-doctor)
- [uxcompose CLI surface](#co-cli-full)
- [Paint, then play a motion](#co-motion)
- [morph_play helper](#co-morph-play)
- [scan / validate / mount surfaces](#co-surfaces)
- [build() composition root](#co-build)
- [GET brand bar (Document path)](#co-brand)
- [use_host / use_channel / use_motion](#co-host)
- [HTML / JSON / stream from render()](#co-payload)


## Install

### Product path

<a id="co-install"></a>

Sole product lifecycle CLI is uxcompose. uxdom stays pure-dom (doctor / lint / profile / add).

```bash
uxcompose create-app myapp
cd myapp
uxcompose serve dev
uxcompose deploy --provider docker
uxcompose doctor .
```


## Core usage

### A component with a state

<a id="co-core"></a>

render() returns a ux-dom tag tree, not an HTML string. A change of a `MorphState` paints it again.

```python
from ux_compose import (
    App, Component, MorphState, action, bind, notify,
    div, h1, button,
)

class Cart(Component):
    count = MorphState(0)

    def render(self):
        return div(
            h1(f"Items: {self.count}"),
            button("+ tee", **bind(self.add, sku="tee")),
        )

    @action
    def add(self, sku: str = ""):
        self.count += 1
        return notify(f"Added {sku}")

app = App.boot("Shop", level=1)
app.add(Cart)
print(app.dispatch("cart.add", sku="tee"))
print(int(app.level), app.level.label)
```

### bind(): a button and its action

<a id="co-bind"></a>

`**bind(self.add, sku="tee")` gives the button its action and the arguments for it. The arguments are signed, so a visitor cannot change them.
Any other parameter of the action can come from the visitor, as from a form: check it in the action.
For an action of another component write `**bind(cart.add, sku="tee")`.

```python
from ux_compose import Component, MorphState, action, bind, notify, div, button

class Cart(Component):
    count = MorphState(0)

    def render(self):
        return div(
            button("+ tee", **bind(self.add, sku="tee")),
            button("+ hat", **bind(self.add, sku="hat")),
        )

    @action
    def add(self, sku: str = ""):
        self.count += 1
        return notify(f"Added {sku}")
```


## CLI

### doctor() laws

<a id="co-doctor"></a>

doctor checks what your files import, the CLI and the installed libraries. Also: uxcompose doctor .

```python
from ux_compose import doctor

result = doctor(".")
print(result.ok, result.diagnostics)
```

### uxcompose CLI surface

<a id="co-cli-full"></a>

The one CLI of an app is uxcompose.

```bash
uxcompose create-app myapp
cd myapp
uxcompose serve dev
uxcompose doctor .
uxcompose deploy --provider docker
# product lifecycle lives here. uxdom doctor / lint / profile stay pure-dom.
```


## Composition

### Paint, then play a motion

<a id="co-motion"></a>

`update_with(self, plan)` paints the component, then plays the plan. So do not give the plan `html=` for the same target.

```python
from ux_compose import update_with, scene, rise, notify

@action
def add(self, sku: str = ""):
    self.count += 1
    plan = scene("cart-pop").enter(f"#{self.id}", rise.enter(ms=160))
    return update_with(self, plan, extra_ops=[notify(f"Added {sku}")])
```

### morph_play helper

<a id="co-morph-play"></a>

morph_play emits a morph of `component` into the target, then the plan ops. `component` is required. Here too: no `html=` for the same target.

```python
from ux_compose import morph_play, scene, rise

@action
def add(self, sku: str = ""):
    self.count += 1
    plan = scene("cart-pop").enter(f"#{self.id}", rise.enter(ms=160))
    return morph_play(self.id, plan, component=self)
```

### scan / validate / mount surfaces

<a id="co-surfaces"></a>

Define-in-module only: imported classes are not auto-registered. ≤1 page owner per file. Extra renderables become fragments (no URL).

```python
from pathlib import Path
from ux_compose import App, scan_surfaces, validate_surfaces, mount_surfaces

root = Path(".")
found = scan_surfaces(root, base_directory="routes")
validate_surfaces(found)   # fail-closed id / path clashes

app = App.boot("Shop", level=1)
bundle = mount_surfaces(
    package_dir=root,
    base_directory="routes",
    compose_app=app,
    fail_closed=True,
    bind_pages=False,      # set True + asgi_app= to bind HTTP pages
)
print(list(bundle.surfaces), bundle.errors)
```

### build() composition root

<a id="co-build"></a>

One place to set host + live plane. Authors never implement adapters (Invisible Strategy).

```python
from pathlib import Path
from ux_compose import build

app, asgi, bundle = build(
    Path(__file__).parent,
    name="Shop",
    host="auto",    # auto | fastapi | asgi
    live="auto",    # auto | channel | null
    level="auto",
    base="routes",
    cek="require",  # product Cap Host; Channel.boot applies the adapter (waits for a Channel)
)
print(app.name, app.level, bundle)
```

Product path is `build(..., document=document, wrap=document)`. Morph stays a fragment.
GET brand bar: `wrap=brand_wrap(document, brand="Acme")` from
`ux_compose.brand` — still outside `render()`.

### GET brand bar (Document path)

<a id="co-brand"></a>

The brand belongs in `wrap=`, never inside `Component.render()`.

```python
from pathlib import Path
from ux_compose.build import build
from ux_compose.brand import brand_wrap
from document import document

app, asgi, bundle = build(
    Path(__file__).parent,
    document=document,
    wrap=brand_wrap(document, brand="Acme"),
)
```

`uxcompose create-app myapp --brand Acme` wires the same `wrap=`. Hello
`render()` stays a fragment (GET brand=1, morph brand=0).

### use_host / use_channel / use_motion

<a id="co-host"></a>

Pages and components stay as they are when the app gets a Channel or motion. `build()` does these calls for you.

```python
from ux_compose import App, Level

app = App.boot("Shop", level=1)
print(int(app.level), app.level.label)   # 1 offline interactive

app.use_host("fastapi")                  # auto | fastapi | asgi
# app.use_channel(asgi_app=api)          # Level 2 — Isolation-safe wire/ import
# app.use_motion()                       # Level 3
# app.use_cek()                          # product Cap (cek-runtime Host via Channel)

assert Level.L1.value == 1
```


### HTML / JSON / stream from render()

<a id="co-payload"></a>

Payload type picks media type. Law: [reference/host.md](../reference/host.md).
Recipes: [HOST.md](HOST.md).

```python
class Hello:
    def render(self):
        return "<div id='hello'>hi</div>"          # HTMLResponse

class Health:
    def render(self):
        return {"ok": True}                        # JSON, no JSONResponse()

class Ticks:
    def render(self):
        def gen():
            yield "<div>a</div>"
            yield "<div>b</div>"
        return gen()                               # StreamingResponse
```

Extra APIs stay on the FastAPI process, not on the class:

```python
app, asgi, bundle = build(PACKAGE, document=document)

@asgi.get("/api/health")
def health():
    return {"ok": True}
```


