# ux-compose repo map: risks

Ranked by blast radius times likelihood. Specialist citations carry the SHA.

## Top risks (ranked)
<!-- mapped: 3c4befa | paths: src/ux_compose/cli/serve_dev.py, src/ux_compose/wire/**, src/ux_compose/components/**, src/ux_compose/build.py, src/ux_compose/routing/fastapi.py, apps/*/server.py, pyproject.toml -->

R1. RefState is shared by every visitor at the pinned ux-behavior (security).
  ux-behavior `fields.py:77-78,88-90@f12321fa` stores RefState in `obj.__dict__`.
  The page unit is one registered instance per process (build.py:345-349;
  routing/fastapi.py:62-68), so values live in one place for all visitors. This
  includes `Login.password` (components/login.py:155), `PasswordField.secret`
  (components/passwordfield.py:30), `Otp.code` (components/otp.py:79), 106 RefState
  fields in all. Concurrent visitors can read or overwrite each other's typed values.
  The tests only check that secrets are not painted (tests/security/test_posted_secrets.py)
  and keep a known-leak baseline (tests/security/test_visitor_isolation.py:22-34).
  ux-behavior `20907fb` (#24) fixes this, but compose does not pin it yet (pyproject.toml:26).

R2. Per-visitor RefState will not cross processes after the pin bump.
  With ux-behavior `20907fb`, RefState lives in in-process `SubjectBags` keyed by the
  verified Cap subject (`root.py:106,166-203@20907fb`; `planes.py:19-44@20907fb`).
  In serve dev a Channel click writes it in the channel worker, but the page GET and
  the HMR re-GET render in the ui worker (serve_dev.py:129-136, hmr.py:117-131).
  Even in one process a page GET reads the app-wide seed, because `channel_visitor`
  only reads `current_verified()` (`wire/channel_planes.py:10-21@20907fb`).
  Result: a reload shows the seed, not the visitor's value. The "state survives"
  promise (AGENTS.md:137-143, ADR 0006) holds for MorphState only.
  tests/feature/test_serve_dev_shared_session.py covers MorphState only.

R3. `/act` doors run actions in the ui worker.
  The origin routes only `/ux-channel*` to channel (serve_dev.py:129-136). Demo
  `/act` handlers (apps/atelier_shop/server.py:361-400,
  apps/atelier_studio/server.py:472+, apps/pulseboard/server.py:223-229) therefore
  mint, spend and dispatch in the ui worker (wire/caps.py:300-332). Any RefState,
  plain attribute or once-Cap state they write dies on every `*.py` save. It also
  diverges from the channel worker's copy. Topic or presence publishes from there
  cannot reach sockets held by the channel worker (inferred; Channel hub is
  in-memory without Redis).

R4. The origin merges repeated response headers, which breaks multiple Set-Cookie.
  `out = {k: v for k, v in r.headers.items() ...}` (serve_dev.py:200). httpx
  `Headers.items()` joins duplicate keys with ", ", so two `Set-Cookie` headers
  become one invalid header. A cookie `Expires=` value contains a comma. Example:
  the visitor cookie plus an app auth or session cookie on the first GET. Request
  headers have the same problem (the last value wins, serve_dev.py:195). Dev only,
  so behavior differs from prod. Untested.

R5. serve dev cannot start on Windows, and the failure is confusing.
  `Popen(pass_fds=...)` asserts on Windows (serve_dev.py:365-372). `uvicorn --fd`
  is POSIX only (serve_dev.py:521,526). The `finally` then calls `os.killpg` and
  `signal.SIGKILL`, which do not exist on Windows (serve_dev.py:375-404,686-692), so
  an AttributeError hides the first error. The Tailwind `--watch` child is already
  running (serve_dev.py:615-617). serve.py:134-160 has no platform guard. CI runs on
  ubuntu only (.github/workflows/ci.yml:11). The docstring says "POSIX only"
  (serve_dev.py:34), but the CLI does not say so.

R6. The once-Cap and nonce store, and pub/sub, are per process.
  `FileStateStore` replaces only `ch.state` (ux-channel
  `host/channel.py:393-403@97e5e7b6`). The once store (`registry.nonce_store`,
  `host/channel.py:622-626@97e5e7b6`) stays in memory. `restart-channel` (or a channel
  crash) forgets which once-Caps were spent, so they replay within their TTL. In prod
  with several workers or replicas and no `REDIS_URL`, once-Caps, MorphState and the
  DEBUG per-process secret (`wire/attach.py:76-82@f12321fa`) all split per worker.
  `deploy` emits single-worker uvicorn (cli/deploy.py:85,124,135,151) and never warns
  about scale-out.

R7. Silent failure in the action bridge.
  `_bridge` swallows every exception (wire/boot.py:48-56). `bridge_actions` swallows
  `behavior.actions()` failures and registration failures
  (wire/caps.py:350-353,383-388). `control_attrs` swallows `channel.control()`
  errors (wire/caps.py:105-108). So boot can succeed with `@action` names missing on
  Channel, and the failure shows up only at click time. This works against
  `strict_attach` (wire/boot.py:159-163).

R8. The demo `/act` doors mint Caps for capped actions on any POST.
  `cart.checkout` mints a once-Cap and submits it for any anonymous POST
  (apps/atelier_shop/server.py:379-384). Studio does the same for its `MINT` set
  (apps/atelier_studio/server.py:507-517). That is the exact thing the allow-list
  docstring forbids: "an anonymous POST into a Cap" (apps/atelier_shop/server.py:172-177).
  With no cookie the Cap has no `sub` (wire/caps.py:152-154). The only CSRF defense
  is the `SameSite=Lax` cookie (visitor.py:133). These apps are the code authors copy.

R9. One live Channel per process.
  `_PROCESS_CHANNEL` and its ContextVar fallback (wire/caps.py:21-41) mean that with
  two Apps in one process, `control()` (helpers.py:68-95) mints with whichever App
  attached last, using that App's secret. This hits tests and multi-app hosts. It
  matches the "two Apps do not leak" goal of ADR 0004 only for attach notes.

R10. The origin buffers every HTTP response and the WebSocket proxy drops headers.
  `await request.body()`, then `r.content`, with a 15 s timeout (serve_dev.py:197-201).
  Streamed page payloads (routing/fastapi.py:116-125) and SSE only arrive at the end,
  or fail after 15 s, in dev only. The WebSocket proxy forwards only Cookie, Origin
  and X-Forwarded-Proto (serve_dev.py:216-222). It drops `Sec-WebSocket-Protocol`
  and `Authorization`.

## Cross-process and state hazards (other)
<!-- mapped: 3c4befa | paths: src/ux_compose/cli/serve_dev.py, src/ux_compose/cli/serve_state.py, src/ux_compose/cli/serve_restart.py, src/ux_compose/visitor.py -->

- Two `serve dev` runs in the same directory: the second `prepare_shared_state` unlinks
  the first's sqlite (serve_state.py:47-49) and overwrites the pidfile (serve_restart.py:110-113).
- A channel crash stops the whole session (serve_dev.py:441-454). This is by design,
  but it loses the ui worker too.
- SIGUSR1 is installed only after both workers bind (serve_dev.py:665-667). The pidfile
  is written after it (668), so the window is small. A stale pidfile whose pid was
  reused could still SIGUSR1 an unrelated process (serve_restart.py:151-175).
- Concurrent `restart-channel` calls overwrite one shared request token
  (serve_restart.py:160-175). The loser times out after 10 s.
- `cookie_name` trusts the client's first `X-Forwarded-Proto` (visitor.py:73).
  The docstring argues this is harmless (visitor.py:70-71). In prod, a misconfigured
  proxy that does not strip it yields the `__Host-` name over http, so the browser
  drops the cookie and a new visitor is minted on every GET.
- `ChannelClientBackend._mirror` (PrefState) is one dict per process, not per
  visitor, at the pin (ux-behavior `wire/channel_planes.py:21-33@f12321fa`).

## OS portability hazards
<!-- mapped: 3c4befa | paths: src/ux_compose/cli/**, src/ux_compose/tailwind.py, Makefile, AGENTS.md -->

- serve dev is POSIX only (R5). `restart-channel` degrades cleanly
  (serve_restart.py:131-134).
- The runnable bundle is POSIX: `run.sh`, `. .venv/bin/activate`, chmod
  (cli/package.py:70-74,578-580). VPS deploy is systemd (cli/deploy.py:151).
- Makefile (`/tmp/ux314venv`, `PYTHONPATH=src:.`, Makefile:4,31) and the AGENTS.md test
  command (AGENTS.md:126) are POSIX shell. On Windows PowerShell use `;` as the path
  separator and `$env:PYTHONPATH`.
- The Tailwind cache falls back to `~/.cache` on Windows too (tailwind.py:92-98). It
  works but is not the platform's cache location. `start_new_session=True` has no
  effect on Windows (tailwind.py:498), so the watcher is not detached into its own group.

## Untested areas
<!-- mapped: 3c4befa | paths: tests/** -->

- Any non-POSIX run of serve dev. No platform skip markers exist in the serve dev tests.
- RefState across the ui and channel workers. Only MorphState is covered
  (tests/feature/test_serve_dev_shared_session.py:1-9).
- Origin HTTP proxy header fidelity (Set-Cookie, duplicates) and streamed bodies.
  tests/unit/test_serve_dev.py and tests/integration/test_serve_dev_ws_proxy.py contain
  no Set-Cookie or stream case.
- Once-Cap replay after `restart-channel`. Prod with more than one worker.
- Pub/sub from an action run in the ui worker.
- `ruff` is a dev dependency (pyproject.toml:66) but no Makefile target or CI step runs it.

## Dead or orphan code
<!-- mapped: 3c4befa | paths: src/ux_compose/**, Makefile, pyproject.toml -->

- `src/ux_compose/live_client.py`: no caller in src, apps or examples; only tests use it.
- `Makefile:65` runs `examples/chrome.py`, which does not exist. `make examples` fails.
- `cek-surface>=0.2.0` is declared (pyproject.toml:29) but never imported in src.
- `pytailwindcss` is imported (tailwind.py:167) but not declared. It is an optional path.
- `surfaces_host.py` is reachable only through `App.mount(bind_pages=True)`
  (surfaces.py). `build()` always passes `bind_pages=False` (build.py:337-343).
- TODO/FIXME/XXX/HACK: none in src or apps.

## Security smells
<!-- mapped: 3c4befa | paths: src/ux_compose/wire/**, src/ux_compose/visitor.py, apps/*/server.py -->

- R1, R7 and R8 above.
- `_bind_visitors` raises if the ASGI app already started (wire/boot.py:90-91). That
  is good, but a host that adds `AuthenticationMiddleware` after `use_channel` puts
  it inside VisitorMiddleware, so it is never seen (wire/boot.py:92-96). Order is a
  convention, not checked.
- `attach_cek` sets ChannelConfig fields with `object.__setattr__` and swallows
  failures (wire/cek.py:105-124). A failed mode change is silent before
  `apply_host_adapter`.

## Doc/code drift
<!-- mapped: 3c4befa | paths: AGENTS.md, docs/adr/*, docs/internals/hmr.md, apps/**, Makefile, src/ux_compose/cli/__init__.py -->

- docs/adr/0006-serve-dev-shared-store.md:24,45 and docs/internals/hmr.md:241 name
  `src/ux_compose/serve_state.py`. The file is `src/ux_compose/cli/serve_state.py`.
- docs/adr/0006-serve-dev-shared-store.md:54 calls `f1a93fcf...` the current compose pin
  for ux-channel. The real pin is `97e5e7b6...` (pyproject.toml:25; AGENTS.md:146).
- AGENTS.md:64-65 says "Components are not a public import path for product apps".
  ADR 0004 decision 3 says "Apps import it, or `uxcompose add` copies one". The demo
  apps and tests import `ux_compose.components.*` directly
  (e.g. tests/security/test_posted_secrets.py:12).
- The demo apps document `uxcompose serve apps.X.server:app` with no mode
  (apps/pulse/server.py:11,376; apps/pulseboard/server.py:4,242;
  apps/atelier_shop/server.py:425; apps/pulseboard/app.py:117;
  apps/pulseboard/README.md:19). The CLI rejects that command (cli/serve.py:48-54).
- `uxcompose` help omits `add --root` (cli/__init__.py:74 vs cli/add.py:27-31).
- AGENTS.md:137-143 and ADR 0005 "Channel RAM survives a page-class reload" are true for
  the Channel process. They do not hold for RefState as seen by page GET (R1, R2).
- serve.py:40 help says restart-channel will "drop Channel RAM". It also empties the
  shared sqlite bag (serve_state.py:53-75), which holds MorphState for the ui worker too.
