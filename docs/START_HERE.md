# Start here — ux-compose (mental model)

**Canonical 5-minute path (CLI + Cart):** [../START_HERE.md](../START_HERE.md).
This page is the ownership / install map, not a second golden path.
**Map:** [INDEX.md](INDEX.md).
**Cookbook:** [guides/SNIPPETS.md](guides/SNIPPETS.md) — App, Cart, levels, bind, surfaces, build(), XOR.
**Product path:** [guides/PATH.md](guides/PATH.md). **UI kit:** [guides/UI.md](guides/UI.md).

---

## 1. What you are installing

`ux-compose` is the **product composition and delivery** layer. It does not re-implement DOM, behavior, channel, or motion — it harnesses them.

```text
ux-dom       → render (trees, Document, package static)
ux-behavior  → offline units (MorphState, @action)
ux-channel   → live Caps (behind wire/ only)
ux-motion    → presence / transition plans
ux-compose   → create-app · build · serve · deploy
               DirectoryRoutes · WebAssets · Tailwind · App · HMR
```

Full map: [OWNERSHIP.md](OWNERSHIP.md).

---

## 2. Install

Python **≥ 3.14**. `pip install -e ".[serve]"` pulls the pinned specialist stack.

```bash
python3.14 -m venv .venv      # Windows: python -m venv .venv
source .venv/bin/activate     # Windows (PowerShell): .venv\Scripts\Activate.ps1
pip install -e ".[serve]"    # from this repo
```

Product CLI recipe lives on the root 5-minute path: [../START_HERE.md](../START_HERE.md).

---

## 3. First product shape

Filesystem page units under `routes/` + `build(document=)`:

```text
myapp/
  settings.py
  document.py
  app.py
  assets/css/input.css
  requirements.txt
  routes/
    index.py     # GET / (alias; keep /hello)
    hello.py     # page unit (stem match)
```

```python
from pathlib import Path
from ux_compose.build import build
from document import document

app, asgi, bundle = build(
    Path(__file__).parent,
    host="auto",
    live="auto",
    level="auto",   # 1 has no Channel: clicks would do nothing
    document=document,
)
```

Product path is the root START_HERE CLI then `build()` — not `App.mount`.
Full-stack Clock A GET: `examples/live_asgi.py`.

---

## 4. Mental model in one table

| You want… | Use |
|-----------|-----|
| HTML / Document / CSP | **ux-dom** |
| Offline interactive component | **ux-behavior** via compose App |
| Live signed actions | `App.use_channel(asgi_app=fastapi)` |
| Motion after morph | `App.use_motion()` + ux-motion |
| Scaffold / build / serve / deploy | **`uxcompose` CLI only** |
| Page routes + CSS folders | **`ux_compose.routing` + `WebAssets`** |
| HTML / JSON / stream from `render()` | **payload type** — [guides/HOST.md](guides/HOST.md) |

HMR is `uxcompose serve dev`, not a Document API.
`cli/__init__.py` is argv only; `serve_dev.py` starts CSS watch and tunnel.
Frozen serve verbs: `dev` / `prod` / `restart-channel`. argv
`development` / `production` / `restart_channel` fail closed.

---

## 5. Progressive levels

| Level | What you get |
|-------|----------------|
| **0** | Static Document |
| **1** | MorphState + `@action` (offline) |
| **2** | Live Caps + Intent |
| **3** | Choreographed motion |

**Contract:** complete install first. Levels are additive attach APIs —
Level 1 code stays valid at Level 2 and 3. No rewrite. Not an
optional-package unlock ladder.

---

## 6. Where next

| Goal | Doc |
|------|-----|
| Ownership law (authoritative) | [OWNERSHIP.md](OWNERSHIP.md) |
| CLI reference | [guides/CLI.md](guides/CLI.md) |
| Serve / HMR | [guides/serve-hmr-tunnel.md](guides/serve-hmr-tunnel.md) |
| HMR architecture | [internals/hmr.md](internals/hmr.md) |
| DX principles | [guides/DX.md](guides/DX.md) |
| Full example map | [../examples/README.md](../examples/README.md) |
| Test expectations | [TESTING.md](TESTING.md) |
| Package gate | [../README.md](../README.md) |
| Contributor / agent | [../CONTRIBUTING.md](../CONTRIBUTING.md) · [../AGENTS.md](../AGENTS.md) |
| Full map | [INDEX.md](INDEX.md) |
