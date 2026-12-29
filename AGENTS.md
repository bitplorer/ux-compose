# AGENTS.md — ux-compose

Orientation for humans and agents continuing this package.

**First-time:** [START_HERE.md](START_HERE.md). **Map:** [docs/INDEX.md](docs/INDEX.md).
Concern→file: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md). Do not add `docs/MODULE_MAP.md`.

Read [docs/OWNERSHIP.md](docs/OWNERSHIP.md) (ownership SSoT) then [START_HERE.md](START_HERE.md)
then [docs/INDEX.md](docs/INDEX.md). Public names: `src/ux_compose/__init__.py` `__all__`.

**Floor:** Python **≥ 3.14**. Hard-deps are the pinned specialists in
`pyproject.toml` (`[project].dependencies`): ux-dom, ux-channel, ux-behavior,
ux-motion, `cek-host>=0.2.0`, `cek-surface>=0.2.0` (`cek_host.catalog`;
wheels before 0.2.0 do not satisfy that floor). Clone path:
`pip install -e ".[dev]"` / `pip install -e ".[serve]"`. Create-app path:
`pip install -r requirements.txt`. Missing specialists fail loud.

## Layer ownership (hard cut)

The UX stack is a **layered system of specialists**, not a monolith.
Compose is allowed to look like “the product” to authors. It **imports**
specialists and must **not** reimplement them.

| Layer | Owns | Must **not** own |
|-------|------|------------------|
| **ux-dom** | HTML/CSS/JS trees, `Document`, serialize, pure discovery, `uxdom`, package static | Intent, Cap, Result ops, MorphState, motion IR, product CLI, Tailwind compiler, app asset layout |
| **ux-channel** | Intent / Result / Cap / wire / peers / Cap Host (cek-runtime; ≠ HTTP Product host) | HTML trees, CSS |
| **ux-behavior** | Product behavior, Morph/Ref, `@action`, validation | Raw HTML construction, wire codecs |
| **ux-motion** | Presence / transition plans as data (IR v1) | Product behavior, DOM construction |
| **ux-compose** (this repo) | Author composition + product CLI (`uxcompose`: create-app, build, serve, deploy, doctor) + Tailwind compiler + **WebAssets layout** | Re-implementing Document serialize |

Do not invent a sixth product. `ux-app` is retired.

## Folder law (do not "tidy" into drawers)

Folders are import/copy laws. Full table: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) **Folder law**.

- Components are made in the repository `ux-components`, never here. `uxcompose add` copies
  from the installed package `ux_components` and rewrites `ux_components.X`.
  `arrange.py` stays **next to** `component.py` so copies keep the
  library import. `components/`, `kit/` and `kit_construct.py` were
  removed; do not recreate them.
- `cli/` is the product command layer. `cli/__init__.py` is argv dispatch only.
  Library modules do not import `ux_compose.cli`. `doctor.py`, `build.py`,
  `scaffold.py`, and `tailwind.py` stay at the package root (public algebra).
  `serve_dev.py` (under `cli/`) starts sibling CSS `--watch` and tunnel.
- Frozen serve verbs: `dev` / `prod` / `restart-channel`. No
  `serve/` / `services/` ghost packages.
- `wire/` is the only `ux_channel` door. `routing/` is the host pair.
- Do not add `helpers/` or grow `dx/` into a product.

## Author-facing surface (do not invent names)

From `__all__` (author verbs): `App`, `Component`, `MorphState`, `RefState`,
`action`, `bind`, `control`, `notify`, `update_with`, `morph_play`,
`act`, `mark_dirty`, `field`, `status`, `optional_plan`, `optional_fade`,
`optional_slide`, `AttachNote`, `attach_notes`, `Level`, `doctor`.

Host / surface / motion also on `__all__`: `build`, `WebAssets`,
`DirectoryRoutes`, `DirectoryASGI`, `RouterHooks`, `Surface` /
`SurfaceBundle` / `SurfaceError` / `mount_surfaces` / `scan_surfaces` /
`validate_surfaces`, `DoctorResult`, `scene`, `fade`, `rise`, `slide`,
`HAS_DOM`, and DOM tags (`div`, `h1`, `button`, …).

Components are not a public import path for product apps. Own a copy with
`uxcompose add`.

There is **no** public `ux.div` / `when` / `forall` / `Page` on this package.
Do not document them. Tags are imported from `ux_compose`.

## What not to invent

- Product CLI on `uxdom` (`create-app`, product `build`, `serve`, `deploy`)
- Tailwind compiler on ux-dom (`ux_compose.tailwind` + `uxcompose build` own it)
- App asset layout / `WebAssets` on ux-dom (`ux_compose.assets` owns it)
- HMR as a `Document.use` product API
- A file watcher, `HmrHub`, or Tailwind `Popen` inside `hmr.py`
- Clock flags (`--no-hmr`, `--no-reload`, `--css-watch`). Modes choose clocks.
- Process-reloading the worker because `input.css` changed
- A second Tailwind `--watch` next to serve's sibling (two writers on `output.css`)
- A single-uvicorn fallback next to origin + ui + channel
- Product code importing `ux_channel` outside compose `wire/`
- A copy of Channel codecs, Document serialize, motion IR, **or the StateStore protocol** in this tree
- A `fragment.py` (or `helpers/`) home for the HTML walker. `_fragment_for_target` prefers ux-dom `extract_by_id` when importable; homemade walker is escape if absent — leftover, not a second serialize
- Dual product paths
- A second HTTP pipeline, FastAPI HTML `default_response_class`, `StreamingRoute`, or HTTP verbs on page units (see Product host below)
- `location.reload()` as the happy path after a `.py` save (morph first)

## Dev clocks under `uxcompose serve`

Do not collapse these. The stale design is an in-process hub + watcher.

| Clock | Owner | Signal |
|-------|-------|--------|
| Process reload | ui worker, uvicorn `--reload` on `*.py` (Windows: `watchfiles --filter python`, see hmr.md) | new ui process, cold import |
| Browser live-reload | `hmr.py` WebSocket `/__uxcompose/hmr` | ui death → GET 200 → morph; `location.reload()` on fail |
| CSS | `tailwind.py` sibling Tailwind `--watch` + client HEAD `/css/output.css` | stylesheet swap. No process dies |

`uxcompose serve dev` is origin + ui + channel. Always.
`uxcompose serve prod` is one process, clocks off.
`cli/__init__.py` parses the mode; `serve_dev.py` starts the clocks (CSS watch +
tunnel). Missing extras fail closed — no single-uvicorn fallback.
HTML insert is `HmrClientMiddleware`, not `Document.use`.
`/css/*` must answer with `ETag` / `Last-Modified` (`WebAssets.mount_css`).
Architecture: [docs/internals/hmr.md](docs/internals/hmr.md).
Decision: [docs/adr/0005-serve-dev-split.md](docs/adr/0005-serve-dev-split.md).
How-to: [docs/guides/serve-hmr-tunnel.md](docs/guides/serve-hmr-tunnel.md).

## CLI spine

```bash
uxcompose create-app myapp
uxcompose serve dev
uxcompose build
uxcompose deploy --provider docker
uxcompose doctor .
```

Pure-dom: `uxdom doctor | lint | profile | add`.
Product CSS: `uxcompose build` (`ux_compose.tailwind` finds / ensures the CLI).

## Tests

```bash
make test314
# or:
PYTHONPATH=src:. python -m pytest tests/ -q
```

See [docs/guides/TESTING.md](docs/guides/TESTING.md). Regression tests under `tests/regression/`
lock the hard-cut (no product CLI dual path).

## Code map

Read [docs/internals/codemap/index.json](docs/internals/codemap/index.json) before you change code:
owners, public names, imports, routes. After a change run `python scripts/codemap.py --write-changed`
and commit the result. On a merge conflict there, take either side and run it again
([CODEMAP.md](docs/internals/CODEMAP.md)).

## Changelog

Changelog lines go into a file of their own in `changelog.d/`, not into `CHANGELOG.md` ([CONTRIBUTING.md](CONTRIBUTING.md#changelog)).

## Isolation

Cold import never pulls the wire. `App.use_channel(asgi_app=…)` is the live door.
`app.use_motion()` is the motion door. Level 1 code remains correct at L2/L3.

`uxcompose serve dev` session lives with Channel (`ch.draft`). Origin still
sends Document GET to the ui worker. When `REDIS_URL` is unset, compose
prepares one sqlite path (`UXCOMPOSE_STATE_STORE`); `Channel.boot` opens
Channel's `FileStateStore`. Channel prefers Redis when `REDIS_URL` is set
— do not export both. Do not reimplement that store in this tree. Redis
(`REDIS_URL`) is the product multi-worker path. Do not route HTML GET to
channel — that would drop HMR for route edits.

Cap door is `Channel.boot` (not `ActionRegistry.from_config` — that name
is not a frozen wire import). Pin: ux-channel @ `8eb3a23` (cek-host 0.2.0;
Cut C floor `985e58a`).

## Product host (Clock A)

HTTP Product host (Clock A / ADR 0002) ≠ CEK Cap Host (cek-runtime via
`wire/cek`; channel ADR 0009 / 0010).

Read [docs/reference/host.md](docs/reference/host.md) **before** changing
`routing/`, `build.py`, `scaffold.py`, or `wire/boot.py`. Decision:
[docs/adr/0002-product-host.md](docs/adr/0002-product-host.md).

Do not invent a second HTTP pipeline. Payload type picks media type (`dict` →
JSON, generator → stream, tree/`str` → HTML). Do not set FastAPI
`default_response_class`. Do not use `StreamingRoute`. Do not put HTTP verbs
on page units. Do not boot Channel in `App.boot("auto")`. New media types
follow spec §10 (predicate + both hosts + `tests/unit/test_host.py` + the spec
page in the same change). `build()` wraps GET only with the author Document
(`wrap=`). `attach_motion()` returns instances, not classes.
`App.mount` / `attach_page_router` pass the same `wrap=` as `build()`.
Page routes attach through one verb (`routing.host.bind`); `materialize`/`mount` are gone. Scaffold does not emit `page()`.
Examples (`examples/live_asgi.py`) use `build()` for Clock A GET — not a
handmade `@app.get` + `HTMLResponse`. `App.mount` is the catalog scan
(`scan_surfaces`). HTTP path law is `DirectoryRoutes.discover`. Two
walkers, one product door (`build()`). Do not merge them.
