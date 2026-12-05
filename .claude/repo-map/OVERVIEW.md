# ux-compose repo map: overview and architecture

Read this before changing code. Each section carries a stamp: the short SHA
of `origin/main` it was mapped at and the paths it covers. If `git diff
<sha> -- <paths>` is not empty, re-map that section before trusting it.
Citations are `path:line` at the stamped SHA. Specialist citations name the
pinned SHA (`ux-channel@97e5e7b6`, `ux-behavior@f12321fa`) or
`ux-behavior@20907fb` (origin/main of ux-behavior, not yet pinned here).

## Purpose and stack
<!-- mapped: 3c4befa | paths: pyproject.toml, Makefile, .github/workflows/ci.yml, pytest.ini, src/ux_compose/__init__.py -->

- Purpose: the composition root and product CLI over four pinned specialists
  (ux-dom render, ux-behavior units/state/@action, ux-channel Intent/Cap/wire,
  ux-motion plans). It owns no serializer, no codec, no store
  (pyproject.toml:8, AGENTS.md:24-30).
- Python `>=3.14` (pyproject.toml:10). Version 0.2.0 (pyproject.toml:7, src/ux_compose/__init__.py:11).
- Hard deps, git-SHA pinned: ux-dom `23dcbe1f`, ux-channel `97e5e7b6`
  (`#subdirectory=python`), ux-behavior `f12321fa`, ux-motion `bbe7d734`
  (pyproject.toml:24-27; same SHAs in Makefile:8-11). Plus `cek-host>=0.2.0`,
  `cek-surface>=0.2.0`, `fastapi>=0.115`, `starlette>=0.40`, `uvicorn>=0.30`,
  `opentelemetry-api<1.46`, `packaging>=24` (pyproject.toml:28-53).
- Extras: `serve` = uvicorn, watchfiles, httpx, starlette, websockets
  (pyproject.toml:62). `dev` adds pytest, ruff, pytest-asyncio, pytest-cov,
  `pytest-randomly==5.0.0` (pyproject.toml:63-82).

## Entry points
<!-- mapped: 3c4befa | paths: pyproject.toml, src/ux_compose/cli/**, src/ux_compose/hmr.py, src/ux_compose/scaffold.py -->

| Entry | Where |
|---|---|
| `uxcompose` console script | `ux_compose.cli:main` (pyproject.toml:85) -> src/ux_compose/cli/__init__.py:27 |
| `python -m ux_compose.cli` | src/ux_compose/cli/__main__.py:4-6 |
| Author library | `ux_compose.__all__` (src/ux_compose/__init__.py:93-180) |
| Composition root | `ux_compose.build.build` (src/ux_compose/build.py:169) |
| Created app ASGI | `app:asgi` written by scaffold (src/ux_compose/scaffold.py:109) |
| ui worker factory (serve dev) | `ux_compose.hmr:asgi_factory` (src/ux_compose/hmr.py:288) |
| origin factory (serve dev) | `ux_compose.cli.serve_dev:origin_asgi` (src/ux_compose/cli/serve_dev.py:282) |
| Demo apps | `apps.<name>.server:app` via Makefile:84-97 |

## Build / test / lint commands
<!-- mapped: 3c4befa | paths: Makefile, pyproject.toml, pytest.ini, .github/workflows/ci.yml -->

- Install (clone): `pip install -e ".[dev]"` / `".[serve]"` (AGENTS.md:15). Makefile
  `specialists` installs the four SHAs then `-e .[dev]` (Makefile:20-28).
- Tests: `make test` = `PYTHONPATH=src:. python -m pytest tests/ -q` (Makefile:30-31);
  `make test314` uses `/tmp/ux314venv` (Makefile:4,60-61); `make test-matrix`
  (Makefile:33-36); `make test-cto` (tests/feature, Makefile:40-41);
  `make test-cto-fragment-law` (`-m cto_red`, Makefile:45-46); `make coverage` (Makefile:57-58).
- Randomly is off by default (`-p no:randomly`, pytest.ini:6, pyproject.toml:98).
- CI (ubuntu-latest only, ci.yml:11): uv with a 14-day `--exclude-newer` cooldown
  (ci.yml:26-47); scaffold requirements resolve (ci.yml:48-51); runnable bundle
  from a fresh venv (ci.yml:52-55); Chrome install + floor (ci.yml:59-65);
  `ci/check_dependency_cooldown.py` (ci.yml:66-67); full suite (ci.yml:68-71);
  Chrome keep-value must be exactly 4 passed, 0 skipped (ci.yml:72-90);
  fragment-law (ci.yml:91-92); host import isolation under 5 random seeds (ci.yml:93-97).
- Lint: `ruff` is a dev dep (pyproject.toml:66) but no Makefile target or CI step runs it.
- Doctor: `make doctor` = `python -m ux_compose.cli doctor --no-fail .` (Makefile:81-82).

## Laws (from AGENTS.md, docs/adr/*, docs/OWNERSHIP.md), with the code that holds them
<!-- mapped: 3c4befa | paths: AGENTS.md, docs/adr/*, docs/OWNERSHIP.md, src/ux_compose/cli/serve.py, src/ux_compose/wire/**, src/ux_compose/doctor.py -->

1. Ownership (ADR 0001, OWNERSHIP section 1): ux-dom renders; compose owns the
   product lifecycle (create-app, build, serve, deploy, doctor), Tailwind
   compiler (src/ux_compose/tailwind.py), `WebAssets` (src/ux_compose/assets.py:122),
   routing, HMR, tunnel. Compose never re-implements Document serialize.
2. Frozen serve verbs `dev` / `prod` / `restart-channel` (ADR 0001, ADR 0005):
   src/ux_compose/cli/serve.py:23-27 is the whole mode table; unknown modes exit 2
   (serve.py:48-54). No clock flags (`--no-hmr`, `--one-process`); prod rejects
   unknown args (serve.py:96-104). No `serve/` or `services/` package.
3. ADR 0004 "no shims / removed names are gone": nothing is published, so a
   removed name is deleted with all callers and a test locks its absence
   (docs/adr/0004-clarity-and-residuals.md decision 4; locks in
   tests/unit/test_no_deprecations.py, tests/regression/test_no_tombstones.py).
   One author door `ux_compose.author` re-exported from `__all__`
   (src/ux_compose/__init__.py:29-37). One product door `build()`; two walkers
   (`App.mount` catalog scan, `DirectoryRoutes.discover` path law) that must not merge
   (src/ux_compose/build.py:337-357). One catalog `ux_compose.components`.
   OverlayEdge owns overlay ids/handles (src/ux_compose/components/overlay.py).
4. Import layering (Isolation Law, AGENTS.md:34-49):
   - only `wire/` imports `ux_channel` / `cek_host` (src/ux_compose/wire/boot.py:77-78,127;
     caps.py:175,275,314; cek.py:86,96). Enforced by `doctor.scan_isolation`
     (src/ux_compose/doctor.py:148) and tests/test_cold_isolation.py.
   - `cli/` is the command layer; `cli/__init__.py` is argv only
     (src/ux_compose/cli/__init__.py:27-59). Library modules never import `ux_compose.cli`
     (`doctor.py`, `build.py`, `scaffold.py`, `tailwind.py` stay at package root).
   - `routing/` is the host pair (core + fastapi/asgi); `routing/fastapi.py` is the
     only FastAPI importer in routing (src/ux_compose/routing/fastapi.py:3).
   - `components/` is the ownable catalog; `arrange.py` stays next to `component.py`
     so copies keep the library import. No `helpers/`, no `kit/`, no `kit_construct.py`.
   - Product code (created apps) never imports `ux_channel`; the Document uses the
     `ux_dom.Channel` plugin alias (src/ux_compose/scaffold.py:157).
5. Product host / Clock A (ADR 0002): payload type picks media type
   (src/ux_compose/routing/fastapi.py:102-113); no `default_response_class`
   (fastapi.py:40-59); `host=` is `auto|fastapi|asgi` else ValueError
   (src/ux_compose/routing/host.py:46-50); `App.boot("auto")` is L1 only
   (src/ux_compose/app.py:48-51); Channel binds in `build()` after the process exists
   (src/ux_compose/build.py:277-279).
6. serve dev split (ADR 0005) and shared store (ADR 0006): see Architecture below.
   Frozen names `UXCOMPOSE_STATE_STORE`, `.uxcompose-serve-dev.state`,
   `serve restart-channel` (src/ux_compose/cli/serve_state.py:21-22).
7. Cap door is `Channel.boot` via `Behavior.attach` (src/ux_compose/wire/boot.py:155-168).

## Module list: src/ux_compose
<!-- mapped: 3c4befa | paths: src/ux_compose/** -->

| Module | Job |
|---|---|
| `__init__.py` | Public surface: re-exports author verbs, host names, motion verbs, DOM tags (src/ux_compose/__init__.py:13-180) |
| `app.py` | `App`: levels, attach order, `use_behavior/use_channel/use_motion/use_cek`, offline dispatch, `control()` (src/ux_compose/app.py:16) |
| `build.py` | `build()`: the product composition orchestra: host.open, L1 boot, Document, Channel, Cap Host, motion, mount, discover, host.bind (src/ux_compose/build.py:169) |
| `component.py` | Unified `Component` over ux-behavior; render-param binding, placeholders (src/ux_compose/component.py:34) |
| `helpers.py` | `control/bind/notify/update_with/morph_play`; Cap mint through `wire.caps`; fragment walker escape (src/ux_compose/helpers.py:98-148,284) |
| `author.py` | Author helpers `act/field/status/mark_dirty/optional_*` (src/ux_compose/author.py:17-88) |
| `arrange.py` | Slot fill + card wrap shared by catalog widgets (src/ux_compose/arrange.py:1-5) |
| `dom.py` | ux-dom tag re-export + HTML sink contract `html_text/html_value` (src/ux_compose/dom.py:28,128,152) |
| `visitor.py` | Visitor identity: signed `uxc_visitor` / `__Host-uxc_visitor` cookie, `VisitorMiddleware` (src/ux_compose/visitor.py:29-155) |
| `hmr.py` | Browser live-reload client JS, `/__uxcompose/hmr` socket, `HmrClientMiddleware`, ui `asgi_factory` (src/ux_compose/hmr.py:29-389) |
| `assets.py` | `WebAssets` app folder layout, `/css` mount, `_StaticDirASGI` with ETag (src/ux_compose/assets.py:43,122,163) |
| `tailwind.py` | Tailwind CLI resolve/verify/download, sibling `--watch` spawn (src/ux_compose/tailwind.py:374,455) |
| `scaffold.py` | `create_app` emits app.py, settings.py, document.py, routes/, assets/, requirements.txt, README (src/ux_compose/scaffold.py:778-864) |
| `doctor.py` | Isolation/store/dual-document/render-chrome scans, product readiness, `secret_readiness` (src/ux_compose/doctor.py:148-760) |
| `surfaces.py` | Catalog scan/validate/mount (`App.mount`) (src/ux_compose/surfaces.py:208,287,319) |
| `surfaces_host.py` | `attach_page_router` boundary for `App.mount(bind_pages=True)` (src/ux_compose/surfaces_host.py:22) |
| `brand.py` | `brand_wrap`: GET-only nav brand around Document (src/ux_compose/brand.py:45) |
| `htmx.py` | Opt-in htmx runtime, partial detection, middleware (src/ux_compose/htmx.py:125-201) |
| `live_client.py` | Opt-in Channel client tag URLs (src/ux_compose/live_client.py:29); no product caller |
| `placeholder.py` | Missing-param stand-ins; `UX_COMPOSE_PLACEHOLDERS` (src/ux_compose/placeholder.py:25) |
| `progressive.py` | `Level` L0-L3 enum (src/ux_compose/progressive.py:8) |
| `attach_notes.py` | Per-App and process attach step-down notebook (src/ux_compose/attach_notes.py:27-106) |
| `routing/core.py` | Filesystem -> `RouteRecord`, `http_path`, payload predicates, package import isolation and build locks (src/ux_compose/routing/core.py:131-1430) |
| `routing/fastapi.py` | Clock A page GET endpoint on FastAPI (src/ux_compose/routing/fastapi.py:128-227) |
| `routing/asgi.py` | `DirectoryASGI`: no-Starlette degrade host (src/ux_compose/routing/asgi.py:179) |
| `routing/host.py` | `open()` then `bind()`: process order (src/ux_compose/routing/host.py:26,73) |
| `wire/boot.py` | Only Channel/Motion attach door; visitor principal + middleware install (src/ux_compose/wire/boot.py:68-178) |
| `wire/caps.py` | Live Channel registry, Cap mint, Intent submit, `@action` bridge, Op -> wire projection (src/ux_compose/wire/caps.py:25-389) |
| `wire/cek.py` | CEK Cap Host attach (`use_cek`) (src/ux_compose/wire/cek.py:51) |
| `dx/probe.py` | Installed-specialist probe for doctor (src/ux_compose/dx/probe.py:112) |
| `components/*` (136 files) | Ownable widget catalog; copied by `uxcompose add` |
| `cli/__init__.py` | argv dispatch (src/ux_compose/cli/__init__.py:27) |
| `cli/serve.py` | serve mode parse, extras check, prod uvicorn (src/ux_compose/cli/serve.py:43-175) |
| `cli/serve_dev.py` | origin proxy, worker spawn, signals, restart (src/ux_compose/cli/serve_dev.py:159-701) |
| `cli/serve_restart.py` | `restart-channel` client side: pidfile, token, SIGUSR1 (src/ux_compose/cli/serve_restart.py:125) |
| `cli/serve_state.py` | sqlite bag lifecycle: prepare / clear / drop (src/ux_compose/cli/serve_state.py:38-94) |
| `cli/tunnel.py` | ngrok / cloudflared after health (src/ux_compose/cli/tunnel.py:89,214) |
| `cli/build.py`, `cli/product_build.py`, `cli/package.py` | `uxcompose build` CSS, `--check`, runnable bundle (src/ux_compose/cli/product_build.py:125; package.py:542) |
| `cli/deploy.py` | Dockerfile/fly/render/railway/vps/checklist generation (src/ux_compose/cli/deploy.py:163) |
| `cli/create_app.py`, `cli/add.py`, `cli/copy_component.py`, `cli/registry.py`, `cli/_ports.py`, `cli/doctor.py` | argv + catalog copy + registry rows |

## ARCHITECTURE
<!-- mapped: 3c4befa | paths: src/ux_compose/cli/serve*.py, src/ux_compose/hmr.py, src/ux_compose/visitor.py, src/ux_compose/wire/**, src/ux_compose/build.py, src/ux_compose/routing/fastapi.py, src/ux_compose/app.py, apps/*/server.py -->

### Process model

`serve dev` (ADR 0005) is always three processes plus a CSS compiler sibling.

```
 browser ──http/ws──> ORIGIN  (uvicorn, Starlette proxy, no reload; serve_dev.py:676-682)
                        │ worker_for(path)  serve_dev.py:129-136
         ┌──────────────┴───────────────────┐
  "/ux-channel" or "/ux-channel/*"     everything else (/, /act/*, /css, /__uxcompose/hmr)
         v                                   v
  CHANNEL worker                        UI worker
  uvicorn app:asgi --fd (no reload)     uvicorn ux_compose.hmr:asgi_factory --factory --fd
  serve_dev.py:519-522                  --reload *.py, exclude *.css assets/*  serve_dev.py:523-531
  full build(): Channel, Behavior,      full build() again + HMR socket + HmrClientMiddleware
  pages (unreached)                     (hmr.py:288-291, 385-389)
  Caps verified + actions run here      page GET renders here, page Caps minted here
         │                                   │
         └─────── shared: UXCOMPOSE_STATE_STORE sqlite (Channel FileStateStore) ──┐
                  shared: UX_CHANNEL_SECRET minted once per session              │
                  NOT shared: Behavior instances, RefState, once-store, pub/sub  │
  sibling: tailwind --watch=always -> assets/static/file/css/output.css (tailwind.py:455-504)
```

- Origin owns the public port, the two loopback listeners it keeps open
  (`listen_loopback`, serve_dev.py:415-426; passed by `--fd`, serve_dev.py:521,526),
  the pidfile, the restart signal, and the sqlite file lifecycle
  (`prepare_shared_state` serve_dev.py:490, `drop_shared_state` serve_dev.py:696).
  HTTP is re-issued with httpx, fully buffered, 15 s timeout
  (serve_dev.py:190-201). WebSockets are pumped both ways; only `Cookie`,
  `Origin` and `X-Forwarded-Proto` are forwarded (serve_dev.py:203-269).
  Origin sets `x-forwarded-proto` from its own scheme so both workers pick the
  same visitor cookie name (serve_dev.py:185-196).
- Both workers get `DEBUG=1` and one session secret unless the env already has
  `UX_CHANNEL_SECRET`/`UX_BEHAVIOR_SECRET` (`dev_session_env`, serve_dev.py:114-126),
  plus `UX_COMPOSE_PLACEHOLDERS=show` (serve_dev.py:361).
- What reloads: only the ui worker, on `*.py` under `--reload-dir` (default `.` and
  `routes`, serve.py:116-118). CSS writes do not reload (excludes, serve_dev.py:529-530)
  if `watchfiles` is installed (warning at serve_dev.py:657-664). The browser
  reconnects `/__uxcompose/hmr`, waits for 200, re-GETs the page and morphs
  (hmr.py:133-170); CSS is a HEAD poll of `/css/output.css` every 400 ms that
  swaps the `<link>` (hmr.py:172-208) using ETag/Last-Modified from
  `_StaticDirASGI` (assets.py:72-77).
- What never reloads: origin and channel. Channel only respawns on
  `restart-channel` or dies with the session.
- Worker death after bind: `_watch_workers` polls every 0.4 s and SIGTERMs origin
  (serve_dev.py:429-454), so a crashed channel takes the whole session down.
- Shutdown: every child leads its own process group (`start_new_session=True`,
  serve_dev.py:371); `_stop` does killpg SIGTERM, waits, then SIGKILL
  (serve_dev.py:384-404). `_StopSignals` handles SIGINT/SIGTERM/SIGHUP
  (serve_dev.py:291-349).
- `serve prod`: one in-process `uvicorn.run(app, app_dir=cwd)`, clocks off, refuses
  to start if `secret_readiness()` fails (serve.py:162-175). No origin, no HMR.
  `deploy` writes raw `uvicorn app:asgi` commands, single worker
  (src/ux_compose/cli/deploy.py:85,124,135,151).
- `serve restart-channel`: CLI reads `.uxcompose-serve-dev.pid`, writes a 32-hex token
  to `.uxcompose-serve-dev.restart`, removes the old `.clear` result, sends SIGUSR1
  (serve_restart.py:125-191). Origin's handler claims the restart (one at a time,
  serve_dev.py:77-92,590-611), stops the channel group, `DELETE FROM kv` on the
  sqlite bag (serve_state.py:53-75), writes `<token> ok|fail` to `.clear`, and
  respawns channel on the same listening fd (serve_dev.py:545-588). Redis is
  never cleared.

### State planes: where each kind physically lives

| State kind | Defined | serve dev | serve prod / deploy (1 process) | prod multi-worker |
|---|---|---|---|---|
| MorphState `backend="session"` (default) | ux-behavior `fields.py:97-111@f12321fa`; read/write via `behavior.plane_get/plane_set` -> Channel `ssr_state` keyed by verified Cap subject or `reading_as` subject (ux-channel `host/ssr_state.py:1-23,83-96@97e5e7b6`) | Channel `ch.state` = `FileStateStore(UXCOMPOSE_STATE_STORE)` in BOTH workers, one sqlite file (ux-channel `host/channel.py:393-403@97e5e7b6`; prepared at serve_state.py:38-50) | `MemoryStateStore` in-process (ux-channel `host/channel.py:292-295@97e5e7b6`) unless `REDIS_URL` | Redis only if `REDIS_URL`; else split per worker |
| MorphState `backend="client"` (PrefState) | ux-behavior `fields.py:132-139@f12321fa` | `ChannelClientBackend._mirror` dict in the process that ran the action (ux-behavior `wire/channel_planes.py:21-33@f12321fa`) | same, one process | split |
| MorphState `backend="store"` (KeepState) | host-supplied plane backend | wherever the host wires it | same | same |
| RefState, at the pinned ux-behavior `f12321fa` | `obj.__dict__[name]` on the single registered component instance (ux-behavior `fields.py:77-78,88-90@f12321fa`) | per process, shared by EVERY visitor; ui and channel each hold their own copy | per process, shared by every visitor | per worker |
| RefState, at ux-behavior `20907fb` (not pinned yet) | per-visitor `SubjectBags` LRU (cap 4096) keyed by the verified Cap subject (ux-behavior `root.py:106,166-203@20907fb`, `planes.py:19-44@20907fb`) | in the process that ran the action (channel for `/ux-channel` clicks, ui for `/act` doors); page GET cannot see it | in-process; page GET reads the app-wide seed (`channel_planes.py:10-21@20907fb` shortcut) | per worker |
| Plain instance attributes / class attrs on components | Python object | per process | per process | per worker |
| Session secret / visitor key | env or `dev_session_env` (serve_dev.py:114-126); key = HMAC(secret, "ux-compose/visitor/v1") (wire/boot.py:59-65) | identical in both workers | env, or a per-process dev secret under DEBUG (ux-behavior `wire/attach.py:76-82@f12321fa`) | must be env |
| Cap once/nonce store, rate store | ux-channel registry (`nonce_store`, `host/channel.py:622-626@97e5e7b6`) | in-process per worker; not in FileStateStore | in-process | Redis or split |
| Live Channel handle | `_PROCESS_CHANNEL` + ContextVar (wire/caps.py:21-41) | per process | per process | per worker |
| Attach notes | `_PROCESS` notebook (attach_notes.py:60-61) | per process | per process | per worker |
| Restart token / clear result / pidfile | cwd files (serve_restart.py:20-22) | origin + CLI | n/a | n/a |

### Who renders a GET and who runs an action

- Page GET `/x`: origin -> ui worker. `VisitorMiddleware` resolves or mints the visitor
  (visitor.py:123-155, installed innermost by wire/boot.py:87-96), binds
  `reading_as(subject)`; `page_endpoint` resolves the singleton unit instance from the
  build registry (routing/fastapi.py:62-68; build.py:345-349) and calls `render()`.
  `control()` inside render mints Caps with `sub=<visitor>` on the ui worker's Channel
  (helpers.py:82-95, wire/caps.py:84-135). HMR client is appended by
  `HmrClientMiddleware` (hmr.py:341-382).
- Channel action (`ux-channel.js` click -> `POST /ux-channel/action`, live_client.py:29):
  origin -> channel worker. Channel verifies the Cap (secret shared via env), the
  principal is `visitor.resolve` on the forwarded cookie (wire/boot.py:82-86), then
  `bridge_actions` handler -> `behavior.dispatch_verified` -> `ops_to_wire`
  (wire/caps.py:335-389, 209-252). The morph HTML is rendered in the channel worker.
- Host `/act/{name}` doors (demo apps only, e.g. apps/atelier_shop/server.py:361;
  apps/atelier_studio/server.py:472; apps/pulseboard/server.py:223-229): not under
  `/ux-channel`, so origin sends them to the ui worker; they mint a once Cap and
  dispatch in-process there (`submit_intent_async`, wire/caps.py:300-332).
- In prod there is one process, so all three paths share memory.

### Places that assume in-process memory is visible across processes

1. Per-visitor RefState (ux-behavior `20907fb` SubjectBags) is written in the channel
   worker; page GET and HMR re-GET render in the ui worker, which never sees it.
   Even in one process, page GET reads the seed (`channel_planes.py:13@20907fb`).
2. At the current pin, RefState lives on the shared instance per process: values
   set by a Channel click exist only in the channel worker's instance, so a reload
   in dev shows the ui worker's copy, while prod shows one value to all visitors.
3. `/act` doors run actions in the ui worker: RefState/plain-attr writes there are
   lost on every `*.py` save (ui reload), and differ from what the channel worker holds.
4. Client-plane mirror (`ChannelClientBackend._mirror`) is per process
   (ux-behavior `wire/channel_planes.py:21-33@f12321fa`).
5. Cap once/nonce store is per process: `restart-channel` or a channel crash
   forgets spent once-Caps; `/act` once-Caps live in the ui worker.
6. Channel pub/sub, presence and topic subscribers (inferred: in-memory without Redis)
   live in the channel worker; an action dispatched in the ui worker (`/act`) cannot
   reach sockets held by the channel worker. Not verified in code here.
7. `register_live_channel` keeps one process-global Channel (wire/caps.py:21-41):
   two Apps in one process mint with whichever attached last.
8. `serve prod` / `deploy` behind several uvicorn workers or replicas without
   `REDIS_URL`: MorphState (Memory store), RefState, once-store, and a DEBUG
   per-process secret all split per worker.
9. Origin buffers HTTP (serve_dev.py:197-201): streamed page payloads
   (routing/fastapi.py:116-125) reach the browser only after the stream ends, and
   are cut at 15 s, in dev only.

### OS-specific code

`serve dev` is POSIX only; nothing guards it on Windows.
- `subprocess.Popen(pass_fds=..., start_new_session=True)` (serve_dev.py:365-372):
  CPython on Windows asserts "pass_fds not supported on Windows".
- `uvicorn --fd` (serve_dev.py:521,526) is POSIX only.
- `os.killpg`, `signal.SIGKILL` (serve_dev.py:375-404); `signal.SIGHUP`, `SIGUSR1`
  looked up with `getattr` (serve_dev.py:311,319,665) but `SIGKILL` is not.
- `os.kill(os.getpid(), signal.SIGTERM)` to stop origin (serve_dev.py:453).
- `restart-channel` returns 1 without SIGUSR1 (serve_restart.py:131-134).
- `tailwind.py` spawns `--watch` with `start_new_session=True` (tailwind.py:498) and
  handles SIGTERM/SIGHUP (tailwind.py:283-305); it does pick a Windows `.exe`
  standalone (tailwind.py:116-124). Cache dir is `~/.cache/ux-compose` unless
  `XDG_CACHE_HOME`/`UXCOMPOSE_CACHE` (tailwind.py:92-98).
- Runnable bundle writes `run.sh`, `. .venv/bin/activate`, chmod 0755
  (cli/package.py:70-74,578-580). VPS deploy is a systemd unit with
  `.venv/bin/uvicorn` (cli/deploy.py:151).
- Makefile assumes `/tmp/ux314venv/bin/python` and `PYTHONPATH=src:.` (Makefile:4,31).
- CI runs on ubuntu-latest only (.github/workflows/ci.yml:11).
- Path joins in routing normalize `\` to `/` (routing/core.py:1465-1466,
  surfaces.py:144-151, doctor.py:139), so routing itself is portable.
