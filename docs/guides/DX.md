# ux-compose DX

> **Diátaxis:** how-to · **Canonical:** `docs/guides/DX.md` · **Layer:** ux-compose  
> Map: [INDEX.md](../INDEX.md).

Compose owns **product lifecycle**. Specialist DX stays on the specialist.

## Mental model

```text
uxcompose create-app / build / serve / deploy / doctor
        │
        ├─ probe specialists (find_spec + CLI on PATH)
        ├─ boot via build() (catalog scan App.mount; HTTP via DirectoryRoutes.discover)
        ├─ CSS minify via ux_compose.tailwind (finder + ensure)
        └─ Isolation + Progressive Superpower
```

| Level | Attach | API |
|-------|--------|-----|
| L0 | Static Document / tags + page-unit routing | ux-dom (hard dep, Py≥3.14) |
| L1 | Offline Components + MorphState + `@action` | complete install + `App.boot` |
| L2 | Live Caps + Intent | `App.use_channel(asgi_app=…)` |
| L3 | Scene Plans + Morph-then-Play | `App.use_motion()` |

**Progressive Superpower Contract:** complete install first. Code written
at Level 1 remains correct when Channel or Motion attach. Zero rewrite.
Not an optional-package unlock ladder.

**Isolation Law:** product modules never import `ux_channel` or CEK. The only
door is `ux_compose.wire/` via `App.use_channel` / `App.use_motion`.

**Ownership:** `uxdom` is pure Document tooling (`doctor`, `lint`, `profile`,
`add`). className, Document `<link>`, and package static live there.
App folders are `ux_compose.WebAssets`. Product CSS compile is `uxcompose build`.

## Commands

```bash
uxcompose doctor [path ...] [--no-fail]
uxcompose create-app <dir> [--name NAME] [--level auto|1|2|3] [--host auto|fastapi|asgi]
uxcompose serve dev  [app:asgi] [--host 127.0.0.1] [--port 8080] [--reload-dir PATH ...] [--tunnel ngrok|cloudflare] [--allow-host NAME ...]
uxcompose serve prod [app:asgi] [--host 0.0.0.0] [--port 8080]
uxcompose serve restart-channel
uxcompose build [--no-minify]
uxcompose deploy [--provider docker|fly|render|railway|vps|checklist]
```

There is no `--hmr`, `--reload`, `--css-watch`, or `--one-process`.
Modes choose clocks. `restart-channel` is a one-shot action, not a clock.
`serve dev` listens on this machine only. For a phone on your network, or in a
container, add `--host 0.0.0.0`: everyone on that network then sees dev mode,
with its error texts and trace pages. It answers under an IP address,
`localhost`, and the names given with `--host` and `--tunnel`. For any other
name, such as `mypc.local` or your own tunnel, add `--allow-host NAME`.
Missing origin extras fail closed:
`pip install -e ".[serve]"` (clone).

### create-app

Emits the locked product path:

```text
myapp/
├── settings.py               # BASE_DIR, DEBUG, WebAssets
├── document.py               # Document SSoT + .use(XElement, Csp); host wraps GET
├── app.py                    # build(host=, live=, level=, document=)
├── routes/index.py           # GET / (index.py path law); keep /hello
├── routes/hello.py           # page unit (stem == class name); render() is a fragment
├── assets/css/input.css      # Tailwind tokens + @source
├── requirements.txt
└── README.md
```

Host is set **only** at the composition root. Page units never change.

Dest basename must not be a stdlib module (`site`, `test`, `email`, …) —
`import site.routes` would hit the standard library. Use `fullsite`, `app`,
or `web`.

## doctor

Reports:

1. Progressive level available (complete-install probe via `dx.probe`)
2. Capability matrix (ux-dom / behavior / motion / channel + DirectoryRoutes)
3. Fail-loud incomplete-stack diagnostics (hard-deps, not an unlock ladder)
4. Isolation AST scan + dual-Document heuristic (fail-closed unless `--no-fail`)

Page-unit teaching names **create-app + build()** (`DirectoryRoutes`).
`App.mount` is a page-unit scan step.

## Probe API (library)

```python
from ux_compose.dx import probe

pr = probe()
pr.specialists          # {"ux_dom": bool, ...}
pr.level_available      # 0–3
pr.has_dom_cli          # uxdom binary present (pure-dom tooling)
pr.incomplete_stack_messages()  # fail-loud diagnostics
```

## What compose deliberately does not own

- Tag serialize / Document shell → ux-dom
- className / stylesheet `<link>` / package static (`/ux-dom/static/…`) → ux-dom
- `uxdom add component|xelement|ui` → ux-dom (pure-dom)
- Channel wire protocol / CEK → ux-channel (behind `wire/` only)
- Scene IR / player scripts → ux-motion

## Golden path

```bash
pip install -e ".[serve]"    # from this repo
uxcompose create-app myapp --host auto --level auto
cd myapp
pip install -r requirements.txt
uxcompose serve dev
uxcompose doctor . --no-fail
uxcompose build
uxcompose deploy --provider docker
```
