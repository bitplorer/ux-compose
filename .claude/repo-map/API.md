# ux-compose repo map: API surface

## Public Python API (`ux_compose.__all__`)
<!-- mapped: 3c4befa | paths: src/ux_compose/__init__.py, src/ux_compose/*/__init__.py -->

- Root `__all__` (src/ux_compose/__init__.py:93-180):
  - Host/composition: `App` (app.py:16), `build` (build.py:169), `WebAssets` (assets.py:122),
    `DirectoryRoutes`, `DirectoryASGI`, `RouterHooks` (routing/__init__.py:13+).
  - Catalog: `Surface`, `SurfaceBundle`, `SurfaceError`, `mount_surfaces`,
    `scan_surfaces`, `validate_surfaces` (surfaces.py:51-319).
  - Author: `Component`, `MorphState`, `RefState`, `action` (component.py:22-34);
    `bind`, `control`, `notify`, `update_with`, `morph_play` (helpers.py:46-459);
    `act`, `field`, `status`, `mark_dirty`, `optional_plan`, `optional_fade`,
    `optional_slide` (author.py:17-88); `AttachNote`, `attach_notes` (attach_notes.py:18,93);
    `Level` (progressive.py:8); `doctor`, `DoctorResult` (doctor.py:679,760).
  - Motion: `scene`, `fade`, `rise`, `slide` straight from ux-motion (__init__.py:40).
  - DOM: `HAS_DOM`, `raw`, and 46 tag names re-exported from ux-dom (dom.py:28-76).
  - `__version__` = "0.2.0" (__init__.py:11).
- Sub-package exports: `ux_compose.build.__all__` = BuildLockTimeout, build, BuildResult
  (build.py:38); `routing.host.__all__` = open, bind, KIND_* (routing/host.py:20);
  `routing.fastapi.__all__` = create, bind, page_endpoint (routing/fastapi.py:37);
  `visitor.__all__` (visitor.py:158-168); `wire.caps.__all__` (wire/caps.py:392-401);
  `wire.boot.__all__` (wire/boot.py:250); `wire.cek.__all__` (wire/cek.py:134);
  `hmr.__all__` (hmr.py:392-401); `cli.serve_state.__all__` (serve_state.py:97-106);
  `dx.__all__` = ProbeResult, probe (dx/__init__.py:12).
- `App` methods that are public by use: `boot`, `use_host`, `use_dom`, `use_behavior`,
  `use_channel`, `use_motion`, `use_cek`, `mint_cap`, `submit_intent`,
  `submit_intent_async`, `add`, `mount`, `trust`, `dispatch`, `control`, `level`,
  `behavior`, `doctor`, `attach_notes` (app.py:40-301).
- `build()` keywords: name, host (auto|fastapi|asgi), live (auto|channel|null), level,
  base, fail_closed, use_htmx, asgi_app, document, wrap, cek (require|adapt|off),
  openapi, strict_caps, lock_timeout (build.py:169-186).

## CLI verbs and flags
<!-- mapped: 3c4befa | paths: src/ux_compose/cli/** , src/ux_compose/doctor.py -->

| Verb | Flags | Source |
|---|---|---|
| `create-app <dest>` | `--name` (myapp), `--level auto|0-3`, `--host auto|fastapi|asgi`, `--brand LABEL` | cli/create_app.py:11-21 |
| `serve dev [app:asgi]` | `--host` (0.0.0.0), `--port` (8080), `--reload-dir` (repeat; default `.`,`routes`), `--tunnel none|ngrok|cloudflare`, `--tunnel-token`, `--health-path` (/), `--health-timeout` (30) | cli/serve.py:76-95,116-118 |
| `serve prod [app:asgi]` | `--host`, `--port`; any other arg exits 2 | cli/serve.py:76-104 |
| `serve restart-channel` | none; any arg exits 2 | cli/serve.py:58-74 |
| `build` | `--no-minify`, `--skip-tailwind`, `--skip-import`, `--app` (app:asgi), `--package`, `--archive`, `--out`, `--name`, `--check` (exclusive with package/archive/out/name/skip-import) | cli/build.py:19-45 |
| `deploy` | `--provider/-p docker|fly|render|railway|vps|checklist` (docker), `--force`, `--name` | cli/deploy.py:270-279 |
| `doctor [paths...]` | `--no-fail`, `--prod`, `--port` (needs --prod), `--host` (needs --port) | doctor.py:831-845 |
| `add [name]` | `--list`, `--force`, `--page`, `--root` | cli/add.py:13-31 |

Exit codes: unknown command 2 (cli/__init__.py:57-59); unknown serve mode 2
(serve.py:48-54); missing serve-dev extras 1 (serve.py:134-143); secret refused 2
(serve.py:164-167).

## HTTP routes
<!-- mapped: 3c4befa | paths: src/ux_compose/routing/**, src/ux_compose/hmr.py, src/ux_compose/assets.py, src/ux_compose/cli/serve_dev.py, src/ux_compose/live_client.py, apps/*/server.py -->

| Route | Owner | Source |
|---|---|---|
| `GET <path>` per page unit (`index.py`/`route.py` -> `/`, `[param]` -> `{param}`) | routing/fastapi page_endpoint or DirectoryASGI | routing/core.py:131-156; routing/fastapi.py:200-227; routing/asgi.py:179 |
| `GET/HEAD /css/*` | `WebAssets.mount_css` -> `_StaticDirASGI` or Starlette StaticFiles | assets.py:43-196; scaffold.py:53-72 |
| `WS /__uxcompose/hmr` | ui worker only (attach_hmr) | hmr.py:29,315-338 |
| `/ux-channel*` (`/ux-channel/action`, `/ux-channel/static/ux-channel.js`, bridge) | ux-channel, mounted by `Channel.boot` via `Behavior.attach` | live_client.py:7-9,29; wire/boot.py:155-163 |
| origin `/{path:path}` HTTP + WS | serve dev origin proxy | serve_dev.py:271-279 |
| `/docs`, `/redoc`, `/openapi.json` | FastAPI, off unless `openapi=True` / `settings.OPENAPI` | routing/fastapi.py:52-59; build.py:96-118 |
| `POST /act/{action}` | demo apps only | apps/atelier_shop/server.py:361; apps/atelier_studio/server.py:472; apps/pulseboard/server.py:227 |
| `POST /action/{name:path}` | demo apps only | apps/pulse/server.py:282; apps/pulseboard/server.py:223 |
| `GET /doctor` | atelier_shop demo | apps/atelier_shop/server.py:402-410 |

## Environment variables and config
<!-- mapped: 3c4befa | paths: src/ux_compose/**, apps/**, .github/workflows/ci.yml -->

| Name | Read / written | Source |
|---|---|---|
| `UXCOMPOSE_STATE_STORE` | written by origin; read by Channel.boot and doctor | serve_state.py:21,38-50; doctor.py:392 |
| `REDIS_URL` | read; wins over sqlite | serve_state.py:23-28; doctor.py:393 |
| `UXCOMPOSE_UI_URL`, `UXCOMPOSE_CHANNEL_URL` | origin env | serve_dev.py:107-108,487-488 |
| `UXCOMPOSE_APP` | origin -> ui worker; `asgi_factory` | serve_dev.py:489,629; hmr.py:32,290 |
| `UX_CHANNEL_SECRET` / `UX_BEHAVIOR_SECRET` | minted for serve dev if unset; required in prod | serve_dev.py:114-126; deploy.py:82-126; doctor.py:402-411 |
| `DEBUG` | `1` in serve dev workers; settings.DEBUG via `debug_requests_dev` | serve_dev.py:123; scaffold.py:123-129 |
| `UX_COMPOSE_PLACEHOLDERS` | show/hide/raise; serve dev sets show | placeholder.py:25; serve_dev.py:361 |
| `UX_COMPOSE_BUILD_LOCK_TIMEOUT` | build lock | routing/core.py:692-694 |
| `UXCOMPOSE_TAILWIND`, `UXCOMPOSE_TAILWIND_VERSION`, `UXCOMPOSE_TAILWIND_SHA256`, `UXCOMPOSE_TAILWIND_DOWNLOAD`, `UXCOMPOSE_CACHE`, `XDG_CACHE_HOME` | Tailwind resolve | tailwind.py:94-95,142,195,206,257 |
| `NGROK_AUTHTOKEN`, `TUNNEL_TOKEN` | tunnel | cli/tunnel.py:8 |
| `SOURCE_DATE_EPOCH` | bundle mtime | cli/package.py:486 |
| `UX_KEEP_VALUE_REQUIRE_BROWSER` | CI test switch | .github/workflows/ci.yml:70,74 |
| `settings.OPENAPI` (AST-read, not imported) | build | build.py:96-118 |
| cwd files `.uxcompose-serve-dev.{state,pid,restart,clear}` | serve dev | serve_state.py:22; serve_restart.py:20-22 |

## Scaffold output
<!-- mapped: 3c4befa | paths: src/ux_compose/scaffold.py -->

`create_app` writes (scaffold.py:828-864): `app.py` (APP_PY, scaffold.py:34-110),
`settings.py` (113-140), `document.py` with `XElement(), Csp.auto(), Channel.optional()`
(143-173), `README.md` (676+), `requirements.txt` pinning the running compose commit
(scaffold.py:11, 508-672), `routes/__init__.py`, `routes/index.py`, `routes/hello.py`
(`Hello` with `n`, `pulses` MorphState, `hello.inc`, `hello.pulse`; 176-213),
`assets/css/input.css`.

## Internal cross-module calls
<!-- mapped: 3c4befa | paths: src/ux_compose/** -->

```
cli/__init__ ─> cli/{create_app,build,serve,deploy,doctor,add}.main      (lazy imports, cli/__init__.py:33-56)
cli/create_app ─> scaffold.create_app                                    (create_app.py:9,24)
cli/serve ─> doctor.stdlib_shadows, doctor.secret_readiness, cli/tunnel.parse_provider,
            cli/serve_dev.run, cli/serve_restart.restart_channel        (serve.py:72,106,126,144,162)
cli/serve_dev ─> cli/serve_state.*, cli/serve_restart.*, tailwind.start_tailwind_watch,
                cli/tunnel.{wait_for_health,start_tunnel}               (serve_dev.py:55-68,476-477)
hmr.asgi_factory ─> hmr.load_asgi(app:asgi) ─> scaffolded app.py ─> build()
build ─> routing.host.open ─> routing.fastapi.create                     (build.py:263; host.py:59)
      ─> App.boot / App.use_channel / App.use_cek / App.use_motion       (build.py:267-305)
      ─> routing.core.{package_build_lock,isolate_package_imports,...}   (build.py:318-372)
      ─> App.mount ─> surfaces.mount_surfaces                            (build.py:337; app.py:248)
      ─> routing.core.DirectoryRoutes.discover                          (build.py:351-357)
      ─> routing.host.bind ─> document.mount + routing.fastapi.bind | DirectoryASGI (host.py:106-124)
App.use_channel ─> wire.boot.attach_channel ─> wire.caps.bridge_actions, wire.boot._bind_visitors
                ─> wire.caps.register_live_channel                       (app.py:127-138)
App.use_cek ─> wire.cek.attach_cek                                       (app.py:179-189)
App.use_motion ─> wire.boot.attach_motion                               (app.py:150-151)
helpers.control/bind ─> wire.caps.live_channel, wire.caps.control_attrs (helpers.py:75,86)
wire.caps ─> visitor.current_subject, dom.html_text, helpers._require_control_arg_names (caps.py:17-19)
wire.boot ─> visitor.{resolve,VisitorMiddleware}                         (boot.py:23,83,95)
component.Component.render ─> placeholder.render_missing                 (component.py:178,193,204)
routing.fastapi.page_endpoint ─> routing.core.{apply_html_document,is_*_payload,open_html_stream}
doctor ─> dx.probe, attach_notes; cli/product_build ─> tailwind, doctor.secret_readiness, cli/package
```
Rule check: no library module imports `ux_compose.cli` (only cli/* import cli/*).

## External usage: dependencies
<!-- mapped: 3c4befa | paths: pyproject.toml, src/ux_compose/** -->

| Dep | Pin | Imported by |
|---|---|---|
| ux-dom | git `23dcbe1f` | dom.py:28,76,111-113,133,157; component.py:29; build.py:151; helpers.py:31,34; hmr.py:247; routing/asgi.py:109,168; routing/core.py:261; routing/fastapi.py:86,93; scaffold.py:157-158; wire/boot.py:229 |
| ux-behavior | git `f12321fa` | component.py:22; helpers.py:15-16; app.py:85; doctor.py:408,579; scaffold.py:123 (generated settings) |
| ux-motion | git `bbe7d734` | __init__.py:40; author.py:14; app.py:95; wire/boot.py:203; components/overlay.py:104 |
| ux-channel | git `97e5e7b6` (python/) | wire/boot.py:77-78,127; wire/caps.py:175,275,314; wire/cek.py:86 |
| cek-host | >=0.2.0 | wire/cek.py:96 (presence check only) |
| cek-surface | >=0.2.0 | not imported in src |
| fastapi | >=0.115 | routing/fastapi.py:50,210; hmr.py:305 |
| starlette | >=0.40 | routing/fastapi.py:92,118,166; wire/boot.py:88; assets.py:179; serve_dev.py:162-165; hmr.py:308 |
| uvicorn | >=0.30 | cli/serve.py:121; serve_dev.py:474 |
| httpx, websockets, watchfiles | `serve` extra, unpinned | serve_dev.py:161,212,658 |
| packaging | >=24 | scaffold.py:366,386,429-431,460,484 |
| pytailwindcss | optional, undeclared | tailwind.py:167 |
| opentelemetry-api | <1.46 (cap only) | not imported |
| ux-valio | not a dependency | no import anywhere in the tree |

## External usage: exact specialist symbols
<!-- mapped: 3c4befa | paths: src/ux_compose/** -->

- ux-channel: `Principal` (wire/boot.py:77; wire/caps.py:175),
  `host.ssr_state.reading_as` (wire/boot.py:78), `Channel`, `ChannelConfig`
  (wire/boot.py:127), `protocol.types.Intent` (wire/caps.py:275,314),
  `cek.host_adapter.apply_host_adapter` (wire/cek.py:86). Duck-typed, not imported:
  `channel.registry.{auth_resolver,dispatch,async_dispatch,register,get,_caps}`,
  `channel.{control,mint,register,config.secret}` (wire/boot.py:64,86; wire/caps.py:103-112,287-332,381-385; wire/cek.py:24).
- ux-behavior: `Component`, `MorphState`, `RefState`, `action` (component.py:22-27);
  `bind`, `notify`, `update` (helpers.py:15); `ops.Op` (helpers.py:16); `Behavior`
  (app.py:85); `wire.attach_secret_problem` (doctor.py:408); `wire.debug_requests_dev`
  (doctor.py:579; generated settings, scaffold.py:123). Duck-typed: `Behavior.boot`,
  `.attach`, `.strict_attach`, `._wire`, `.actions`, `.dispatch_verified`, `.dispatch`,
  `.trust`, `.domain`, `.add`, `._components` (app.py:92,228,237,266-271;
  wire/boot.py:44-45,162-164; wire/caps.py:351,377; build.py:55).
- ux-motion: `scene`, `fade`, `rise`, `slide` (__init__.py:40); plus `tokens`
  (author.py:14); `Motion`, `MotionChannel` (wire/boot.py:203); bare `import ux_motion`
  (app.py:95).
- ux-dom: tags via `ux_dom.dom` (dom.py:28-76); `Document`, `Csp`, `XElement`
  (build.py:151; wire/boot.py:229); `Channel` plugin alias (scaffold.py:157);
  `dom.Component`, `dom.dom_tag` (component.py:29; dom.py:112-113);
  `response.sanitize_html`, `to_html_bytes`, `sanitize_html_stream`,
  `HtmlStreamOverflow`, `serialize.extract_by_id` (dom.py:133,157; routing/core.py:261;
  routing/asgi.py:109,168; helpers.py:31-34); `response.starlette.HTMLResponse`,
  `StreamingResponse` (routing/fastapi.py:86,93); `plugins.csp.get_nonce` (hmr.py:247).
- ux-valio: none.
