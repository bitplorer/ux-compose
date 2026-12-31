# Product path — ux-compose

> **Diátaxis:** tutorial · how-to · **Layer:** ux-compose
> Map: [../INDEX.md](../INDEX.md) · Ownership: [../OWNERSHIP.md](../OWNERSHIP.md)
> Widgets: [UI.md](UI.md) · Public-API index: [SNIPPETS.md](SNIPPETS.md)

This page is the executed prompt: take a first-time author from `uxcompose create-app`
to a served app with Tailwind, HMR, composition, backend control flow, Caps, and
motion — without inventing APIs.

**Rules this page obeys**

1. Public names come from `ux_compose.__all__` and the `uxcompose` CLI in `pyproject.toml`.
2. Scaffold text comes from `ux_compose.scaffold` (what `create-app` actually writes).
3. Your files never import `ux_channel`. `build()` attaches it.
4. Ownership: compose owns create-app / build / serve / deploy / HMR / tunnel. ux-dom renders. ux-behavior owns `@action`.
5. Pages and components stay as they are when the app gets a Channel or motion.
6. Tailwind is `className` on tag trees. CSS lives in `assets/css`, never inside Python strings.
7. HMR is `uxcompose serve dev`, not `Document.use`.
8. If code and this page disagree, **code wins**.

---

## How to read this

Nine jobs, in order. Each block is meant to run (or to be the exact fragment you
drop into the app `create-app` just wrote). When you want a widget rather than a
tour, open [UI.md](UI.md).

| # | Job | You leave with |
|---|-----|----------------|
| 1 | [Scaffold](#1-scaffold) | `app.py` + `routes/index.py` + `routes/hello.py` |
| 2 | [Hello page unit](#2-hello-page-unit) | A Component that morphs |
| 3 | [Serve](#3-serve) | HTTP on the product CLI |
| 4 | [HMR + tunnel](#4-hmr-and-tunnel) | Browser morph + optional public URL |
| 5 | [Tailwind](#5-tailwind) | `className` + `assets/css/input.css` |
| 6 | [Composition](#6-composition-root) | `build()` |
| 7 | [Control flow](#7-control-flow) | `dispatch`, `bind`, Caps |
| 8 | [Motion](#8-motion) | A component that is painted, then moves |
| 9 | [Live](#9-go-live) | `serve dev` and `deploy` |

CLI is the lifecycle. Page units never know which phase they are in.

```text
create-app → author routes/ → serve dev → dispatch / doctor
         → build → attach Channel/Motion → deploy → doctor
```

| Phase | Command | You do not |
|-------|---------|------------|
| Scaffold | `uxcompose create-app` | hand-write `get()` / `HTMLResponse` |
| Prove | `app.dispatch` + `uxcompose doctor` | start a server to test an action |
| CSS | `uxcompose build` | compile in `serve` / `deploy` |
| Dev | `uxcompose serve dev` | `Document.use` for HMR |
| Ship | `uxcompose deploy --provider docker` | a second ASGI process |

---

## 1. Scaffold

`uxcompose` is the **only** product lifecycle CLI. `uxdom` stays pure-dom (`doctor` / `lint` / `profile` / `add`).
Product CSS is `uxcompose build` (`ux_compose.tailwind` finds the CLI).

```bash
python3.14 -m venv .venv      # Windows: python -m venv .venv
source .venv/bin/activate     # Windows (PowerShell): .venv\Scripts\Activate.ps1
pip install -e ".[serve]"    # from this repo; pulls pinned hard-deps

uxcompose create-app myapp --name Shop --host auto
cd myapp
pip install -r requirements.txt
```

What landed:

```text
myapp/
  app.py              # app = build(__file__, name="Shop")
  README.md
  requirements.txt
  .gitignore          # secrets, databases, dev files, .venv
  assets/css/input.css
  routes/
    __init__.py
    index.py          # GET / (alias so the app root is not 404)
    hello.py          # page unit: stem == class name; render() is a fragment
```

`--level auto`, the default, attaches Channel and Motion. `--level 1` is offline until Channel is intentional: pages render and `app.dispatch(...)` works, but a click in the browser does nothing. `--host auto` prefers FastAPI if installed, else a pure ASGI adapter.

Next:

```bash
uxcompose serve dev
uxcompose doctor .
uxcompose build
```

---

## 2. Hello page unit

`create-app` writes this class. It is the whole author contract in one file.

- A change of a `MorphState` in an action paints the component again. Nothing has to be returned for it.
- The outer tag gets the id of the component by itself, `hello`: the name of the class in small letters.
- `render()` returns a **ux-dom tag tree** with Tailwind `className`.
- `**bind(self.inc)` makes the button run the action `inc`. Arguments go along: `**bind(self.add, sku="tee")`.
- `@action` asks for no permission of its own. Still the action runs only from a button that this app painted: the button carries a signed Cap.
- `@action(caps=("pulse.refresh",))` asks for a permission of its own, and is refused without a Cap for it.
- `return notify(...)` shows a notice. The component is painted all the same.

```python
from ux_compose import Component, MorphState, action, bind, notify
from ux_compose import div, span, button


class Hello(Component):
    n = MorphState(0)
    pulses = MorphState(0)

    def render(self):
        return div(
            span(self.n, className="text-2xl font-semibold tabular-nums"),
            button(
                "+1",
                type="button",
                className="rounded-full bg-accent px-4 py-2 text-sm font-medium text-on-accent hover:bg-accent/90",
                **bind(self.inc),
            ),
            span(self.pulses, className="text-2xl font-semibold tabular-nums"),
            button(
                "pulse",
                type="button",
                className="rounded-full bg-accent px-4 py-2 text-sm font-medium text-on-accent hover:bg-accent/90",
                **bind(self.pulse),
            ),
            className="flex items-center gap-3 rounded-2xl border border-line bg-surface p-6 shadow-sm",
        )

    @action
    def inc(self):
        self.n += 1
        return notify("incremented")

    @action(caps=("pulse.refresh",))
    def pulse(self):
        self.pulses += 1
        return notify("pulsed")
```

Page-unit law: `routes/hello.py` exports class `Hello`. The stem matches the
class; `my_page.py` has `MyPage`. A file with components and no such class stops
the start with the name it expects; `_parts.py` is not a page. `render()` is a fragment; the host wraps Document. Authors should still
write fragment `render()` — `update_with` strips a nested `#target` subtree
from a full-shell `render()` as a safety net, not as a license to return a
document. Host adapters are chosen in `build(host=)`, not here. HTML / JSON /
stream from `render()`: [HOST.md](HOST.md).

---

## 3. Serve

`app.py` is the composition root. `app` is the attribute that uvicorn loads.

```python
from ux_compose import build

app = build(__file__, name="Shop")
```

HTMX is **never** auto-attached. Pass `build(__file__, use_htmx=True)` (or `Document.use(Htmx())`)
to opt in.

```bash
uxcompose serve dev
# origin + ui + channel on --host 127.0.0.1 --port 8080
```

Process reload is the ui worker. Browser HMR is the live-reload client.
Channel stays in its own process. `cli/__init__.py` is argv only; `serve_dev.py`
starts CSS watch and tunnel. Frozen serve verbs: `dev` / `prod` /
`restart-channel`. argv `development` / `production` / `restart_channel`
fail closed. See [serve-hmr-tunnel.md](serve-hmr-tunnel.md).

Prove the unit without HTTP:

```python
from ux_compose import App
from routes.hello import Hello

app = App("Shop")
app.add(Hello)
print(app.dispatch("hello.inc"))
print(int(app.level), app.level.label)   # 1 offline interactive
```

---

## 4. HMR and tunnel

HMR and tunnel are **delivery features of `serve`**. They are not Document APIs.

```bash
uxcompose serve dev
# origin + ui (reload *.py) + channel (new code when nothing is open)
# WebSocket /__uxcompose/hmr — ui death → morph [id]; hard reload on fail
# sibling Tailwind --watch + HEAD /css/output.css

uxcompose serve dev --reload-dir routes
uxcompose serve prod
```

Clocks live on `serve dev`. There is no `--hmr` / `--no-reload` / `--css-watch`.
`uxcompose serve restart-channel` replaces the Channel once; it is not a clock.
`attach_hmr` runs inside the ui worker via `asgi_factory`.

Optional client tag for shells that skip `attach_hmr`:

```python
from ux_compose.hmr import client_script_tag, HMR_PATH

# html = "... " + client_script_tag()
print(HMR_PATH)   # /__uxcompose/hmr
```

Public URL after health is green:

```bash
uxcompose serve dev --tunnel ngrok
uxcompose serve dev --tunnel cloudflare --tunnel-token "$TOKEN"
```

---

## 5. Tailwind

**Do not put CSS or client JS inside Python strings.**

1. Author utilities on the tree: `className="rounded-2xl border …"`.
2. Tokens + `@layer components` live in `assets/css/input.css`.
3. Tailwind scans **this app** (`app.py`, `routes/**/*.py`) via `@source` in
   `assets/css/input.css`. `create-app` does not emit `tailwind.config.js`.
4. Build CSS; the Document **links** the file.

```bash
uxcompose build
# writes assets/static/file/css/output.css (minified)
# live CSS watch lives on serve dev, not build --watch
```

---

## 6. Composition root

`build(__file__)` makes the app of the folder that the file is in:

- each file in `routes/` is a page, and each component in `components/` belongs to the app;
- `render()` gets an HTML page around it, with the title, the stylesheet and a Content Security Policy;
- `/css/output.css` is served from `assets/`.

```python
from ux_compose import build

app = build(__file__, name="Shop")
```

`app` is what uvicorn and `uxcompose serve` load. The rest is on it: `app.asgi`, the FastAPI app, for routes and
middleware of your own; `app.channel`; `app.add(...)`; `app.dispatch(...)`; `app.bundle`, what the start found.

Everything else has a default. The ones that apps change most:

| Argument | Default | Other values |
|----------|---------|--------------|
| `host` | `"auto"`: FastAPI if installed | `"fastapi"`, `"asgi"` |
| `live` | `"auto"`: with a Channel | `"channel"`, `"null"`: clicks do nothing |
| `level` | `"auto"`: all | `1`, `2`, `3` |
| `document`, `wrap` | the page described above | [HOST.md](HOST.md#html-page-default) |
| `cek` | `"require"` | [reference/host.md](../reference/host.md) |

| Level | You get |
|-------|---------|
| 0 | Document + static Components + DirectoryRoutes |
| 1 | + Behavior + MorphState + `@action` |
| 2 | + Channel + Caps |
| 3 | + Motion / Scenes |

```bash
uxcompose doctor . --no-fail
```

---

## 7. Control flow

A click posts an action name + args. The server runs `@action` and returns Ops.

If the action changed a `MorphState`, the component is painted again.
`return notify(...)` adds a notice, `return update_with(self, plan)` a motion.
A button gets its action with `**bind(self.add, sku="tee")`.

`App.submit_intent(action, cap=..., mint=False)` is the live door. Tests stay
on `dispatch`.

---

## 8. Motion

- `return update_with(self, plan)` paints the component first, then plays the motion.
- So leave `html=` out of the plan: `scene(...).enter(target, html=...)` would paint the same tag a second time.
- The plan comes from `ux_compose.scene`.

---

## 9. Go live

`build()` attaches the Channel by itself.

```bash
uxcompose serve dev
uxcompose deploy --provider docker
```

---

## Where next

| Goal | Go |
|------|----|
| Serve / HMR | [serve-hmr-tunnel.md](serve-hmr-tunnel.md) · [../internals/hmr.md](../internals/hmr.md) |
| CLI | [CLI.md](CLI.md) |
| Production CSS | [TAILWIND.md](TAILWIND.md) |
| Pick-and-use widgets | [UI.md](UI.md) |
| Ownership law | [../OWNERSHIP.md](../OWNERSHIP.md) |
| 5-minute door | [../../START_HERE.md](../../START_HERE.md) |
