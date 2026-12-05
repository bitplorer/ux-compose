# ux-compose repo map: features -> files -> tests

## Feature table
<!-- mapped: 3c4befa | paths: src/ux_compose/**, tests/**, apps/*/server.py -->

| Feature | Source | Tests |
|---|---|---|
| create-app scaffold | src/ux_compose/scaffold.py:778-864; src/ux_compose/cli/create_app.py:8-33 | tests/integration/test_scaffold_create_app.py, tests/unit/test_scaffold_main.py, tests/integration/test_scaffold_requirements_resolve.py, tests/feature/test_cto_scaffold_hello_fragment.py |
| build() composition | src/ux_compose/build.py:169-380 | tests/integration/test_build_offline.py, tests/integration/test_build_cek.py, tests/unit/test_build_lock_edges.py, tests/unit/test_lock_timeout_values.py |
| Page GET host (Clock A) | src/ux_compose/routing/fastapi.py:128-227; routing/asgi.py:179; routing/host.py:26-124; routing/core.py:159-312 | tests/unit/test_host.py, tests/unit/test_routing.py, tests/unit/test_routing_one_bind.py, tests/unit/test_fastapi_none_tree.py |
| Catalog scan / App.mount | src/ux_compose/surfaces.py:208-371; app.py:247-250 | tests/unit/test_mixed_folder_components.py, tests/unit/test_package_import_isolation.py |
| serve dev origin + workers | src/ux_compose/cli/serve_dev.py:129-701; cli/serve.py:134-160 | tests/unit/test_serve_dev.py, tests/integration/test_serve_dev_sigterm.py, tests/integration/test_serve_dev_ws_proxy.py |
| Shared session store | src/ux_compose/cli/serve_state.py:38-94 | tests/unit/test_serve_state.py, tests/feature/test_serve_dev_shared_session.py, tests/test_doctor_laws.py |
| restart-channel | src/ux_compose/cli/serve_restart.py:125-191; serve_dev.py:545-611 | tests/unit/test_serve_dev.py |
| HMR live reload | src/ux_compose/hmr.py:37-389 | tests/unit/test_hmr.py, tests/feature/test_hmr_browser_reload.py |
| CSS watch + /css ETag | src/ux_compose/tailwind.py:455-504; assets.py:43-196 | tests/unit/test_assets.py, tests/unit/test_tailwind_resolver.py, tests/unit/test_tailwind_integrity.py |
| Tunnel | src/ux_compose/cli/tunnel.py:52-214 | tests/unit/test_tunnel.py |
| serve prod | src/ux_compose/cli/serve.py:162-175 | tests/unit/test_serve_prod_import.py |
| uxcompose build / --check / --package | src/ux_compose/cli/build.py:13-63; cli/product_build.py:125; cli/package.py:127-600 | tests/unit/test_cli_build.py, tests/unit/test_build_check.py, tests/unit/test_cli_package.py, tests/integration/test_package_runnable.py |
| deploy configs | src/ux_compose/cli/deploy.py:163-286 | tests/unit/test_deploy.py |
| doctor | src/ux_compose/doctor.py:148-868 | tests/test_doctor_laws.py, tests/unit/test_doctor_prod.py, tests/unit/test_doctor_residuals.py, tests/unit/test_stdlib_shadow.py, tests/unit/test_secret_readiness.py |
| Visitor identity | src/ux_compose/visitor.py:29-155; wire/boot.py:59-96 | tests/security/test_visitor_identity.py, tests/security/test_visitor_counter_isolation.py, tests/security/test_visitor_isolation.py |
| Cap mint / control() | src/ux_compose/helpers.py:68-148; wire/caps.py:84-163 | tests/unit/test_control_cap_mint.py, tests/feature/test_cto_cap_mint_fail_closed.py, tests/test_live_cap.py, tests/unit/test_intent_from_control.py |
| Channel attach fail-closed | src/ux_compose/wire/boot.py:99-178; app.py:105-146 | tests/security/test_attach_fail_closed.py, tests/security/test_strict_attach_errors.py, tests/security/test_attach_secret.py, tests/regression/test_secret_fail_closed.py |
| CEK Cap Host | src/ux_compose/wire/cek.py:32-131; app.py:165-195 | tests/test_cek_door.py, tests/integration/test_build_cek.py |
| HTML sink contract | src/ux_compose/dom.py:128-166; wire/caps.py:183-206 | tests/security/test_html_sink_contract.py, tests/security/test_morph_strings_sanitized.py, tests/security/test_route_strings_sanitized.py |
| /act allow-list (demo apps) | apps/atelier_shop/server.py:172-186,361-400; apps/atelier_studio/server.py:361+,472+; apps/pulseboard/server.py:223-229 | tests/integration/test_act_allow_list.py |
| Kit catalog + `uxcompose add` | src/ux_compose/components/*; cli/add.py:9-72; cli/copy_component.py:166; cli/registry.py:752-756 | tests/unit/test_cli_add.py, tests/integration/test_add_kit_page_import.py, tests/unit/test_components_structure.py, tests/test_kit_*.py |
| Kit secrets (Login, PasswordField, Otp) | src/ux_compose/components/login.py:149-160,360-375; components/passwordfield.py:30-71; components/otp.py:79-80 | tests/security/test_posted_secrets.py, tests/security/test_login_typed_password.py (CI requires 4 Chrome passes), tests/security/test_passwordfield_hold_hide.py, tests/security/test_kit_wire_fields.py, tests/unit/test_kit_posted_fields.py |
| Placeholders | src/ux_compose/placeholder.py:25-100; component.py:161-216 | tests/unit/test_placeholders.py, tests/unit/test_component_params*.py |
| HTMX opt-in | src/ux_compose/htmx.py:125-201; build.py:272-275 | tests/unit/test_htmx.py |
| Motion | src/ux_compose/wire/boot.py:197-213; author.py:23-37 | tests/test_morph_then_play.py, tests/test_xor_helpers.py |
| Import isolation / ownership locks | src/ux_compose/doctor.py:148-224 | tests/test_cold_isolation.py, tests/security/test_isolation_and_sanitize.py, tests/regression/*, tests/unit/test_source_locks.py |

## Workflow: create-app -> serve dev -> edit UI -> state survives
<!-- mapped: 3c4befa | paths: src/ux_compose/scaffold.py, src/ux_compose/cli/serve*.py, src/ux_compose/hmr.py, src/ux_compose/build.py, src/ux_compose/wire/boot.py -->

1. `uxcompose create-app myapp` -> cli/create_app.py:24 -> `scaffold.create_app`
   writes app.py, settings.py, document.py, README.md, requirements.txt,
   routes/{__init__,index,hello}.py, assets/css/input.css (scaffold.py:828-864).
   `app.py` calls `build(PACKAGE, document=document, cek="require")` at import and
   exposes `asgi` (scaffold.py:75-109).
2. `uxcompose serve dev` -> cli/__init__.py:41-44 -> serve.py:43; stdlib-shadow check
   (serve.py:106-110); extras check fails closed (serve.py:134-143) -> `serve_dev.run`
   (serve_dev.py:457).
3. `run` binds two loopback listeners, exports `UXCOMPOSE_UI_URL`,
   `UXCOMPOSE_CHANNEL_URL`, `UXCOMPOSE_APP`, prepares the sqlite bag unless
   `REDIS_URL` (serve_dev.py:480-490; serve_state.py:38-50), starts Tailwind
   `--watch` (serve_dev.py:615-617), channel (619-624), ui (625-631), waits up to 12 s
   for both ports (633-649), writes the pidfile, installs SIGUSR1, runs origin (665-682).
4. Each worker imports `app:asgi` -> `build()` -> `App.use_channel(asgi_app=)` ->
   `wire.boot.attach_channel` -> `Behavior.attach` -> `Channel.boot`, which opens
   `FileStateStore` from the env (build.py:277-279; wire/boot.py:155-168;
   ux-channel host/channel.py:399-403@97e5e7b6).
5. Edit `routes/hello.py` -> uvicorn reloads only the ui worker (serve_dev.py:527-533).
   The HMR socket closes uncleanly; client reconnects, polls GET until 200, refetches
   the page and morphs (hmr.py:133-170).
6. State survives: MorphState is read from the shared sqlite by the new ui worker under
   `reading_as(visitor)` (wire/boot.py:94-96); the channel worker never restarted.
   RefState does not survive in the same way (see RISKS.md R1-R3).
   Test: tests/feature/test_serve_dev_shared_session.py (MorphState only).

## Workflow: build / deploy
<!-- mapped: 3c4befa | paths: src/ux_compose/cli/build.py, src/ux_compose/cli/product_build.py, src/ux_compose/cli/package.py, src/ux_compose/cli/deploy.py, src/ux_compose/tailwind.py -->

1. `uxcompose build` -> cli/build.py:13 -> `run_product_build` (product_build.py:125):
   resolve Tailwind (tailwind.py:374, order in tailwind.py:10-20), minify
   `assets/css/input.css` -> `assets/static/file/css/output.css` (assets.py:3-7), import
   check of `--app` (default `app:asgi`); secret refusal hint (product_build.py:291-300).
2. `--check` verifies freshness and bundle checks without writing (cli/build.py:30-45).
3. `--package` / `--archive` -> cli/package.py:542 `write_bundle`: allowlisted files
   (package.py:50-51), `run.sh`, `README.RUN.txt`, `MANIFEST.json`, reproducible
   tarball (`SOURCE_DATE_EPOCH`, package.py:486).
4. `uxcompose deploy --provider docker|fly|render|railway|vps|checklist`
   (deploy.py:266-286) writes configs that run `uvicorn app:asgi` and declare
   `UX_CHANNEL_SECRET` without a value (deploy.py:82-151).
5. `uxcompose serve prod` refuses when `secret_readiness()` fails (serve.py:162-167).

## Workflow: visitor cookie identity
<!-- mapped: 3c4befa | paths: src/ux_compose/visitor.py, src/ux_compose/wire/boot.py, src/ux_compose/wire/caps.py, src/ux_compose/cli/serve_dev.py -->

1. `use_channel(asgi_app=)` -> `_bind_visitors` derives `visitor_key` =
   HMAC-SHA256(channel secret, "ux-compose/visitor/v1") (wire/boot.py:59-65), sets
   `registry.auth_resolver` to `visitor.resolve` (wire/boot.py:82-86), and appends
   `VisitorMiddleware` as the innermost user middleware; raises if the app already
   started (wire/boot.py:87-96).
2. On each request `resolve`: logged-in `scope["user"].identity` (not `anon:`) wins,
   else a verified signed cookie (visitor.py:88-100).
3. Cookie name: `__Host-uxc_visitor` when scheme is https/wss or the first
   `X-Forwarded-Proto` is https, else `uxc_visitor` (visitor.py:29-30,65-75).
4. Mint only on GET/HEAD with no valid subject: `anon:<18 random bytes>.<mac>`,
   `Path=/; HttpOnly; SameSite=Lax` (+`Secure` for `__Host-`) (visitor.py:46-49,130-136).
   POST and WebSocket never mint (visitor.py:129-130,148).
5. The subject is bound in a ContextVar (visitor.py:33,146-155); `control_attrs` and
   `mint_cap` add `sub=<subject>` (wire/caps.py:94-95,152-154); in-process dispatch
   passes `principal=` (wire/caps.py:166-177).
6. serve dev: origin forwards the cookie on WS and sets `x-forwarded-proto`
   (serve_dev.py:196,216-222) so ui and channel choose the same cookie name.
   Tests: tests/security/test_visitor_identity.py, test_visitor_counter_isolation.py.

## Workflow: /act allow-list (demo apps, not scaffold)
<!-- mapped: 3c4befa | paths: apps/atelier_shop/server.py, apps/atelier_studio/server.py, apps/pulseboard/server.py, src/ux_compose/author.py -->

1. `author.act(action, label)` renders `<form method=post action="/act/{action}">`
   plus `control()` attrs (src/ux_compose/author.py:40-71). 11 catalog widgets
   hardcode `/act/...` (e.g. components/passwordfield.py:56, components/search.py:55).
2. Only demo apps define the door: `POST /act/{action}` parses JSON/multipart/urlencoded
   (apps/atelier_shop/server.py:95-116), special-cases named actions, else checks
   `_is_public_action`: `@action` with `caps=()` only (apps/atelier_shop/server.py:172-186),
   then `submit_intent_async(mint=True, once=True)` as the visitor (server.py:354-359).
3. Capped names in an explicit list are minted by the host itself:
   `cart.checkout` (apps/atelier_shop/server.py:379-384) and `MINT`
   (apps/atelier_studio/server.py:507-517).
4. The scaffold does not emit an `/act` door; created apps click through Channel.
   Test: tests/integration/test_act_allow_list.py.

## Workflow: kit / secrets
<!-- mapped: 3c4befa | paths: src/ux_compose/components/login.py, src/ux_compose/components/passwordfield.py, src/ux_compose/components/otp.py, src/ux_compose/cli/copy_component.py -->

1. `uxcompose add login [--page] [--force] [--root]` copies the module into the app's
   `components/` (cli/add.py:9-72; cli/copy_component.py:166), rewriting
   `ux_compose.components.X`.
2. Login keeps presence on MorphState and `email/password/name/err_*` on RefState
   (components/login.py:7-8,149-160); password input is never given `value=`
   (components/login.py:360-375). PasswordField keeps `secret = RefState("")`
   (components/passwordfield.py:30,70-71). Otp keeps `code` on RefState (components/otp.py:79).
3. Locks: posted secret never painted for any visitor (tests/security/test_posted_secrets.py);
   real-Chrome typed password kept (tests/security/test_login_typed_password.py; CI
   ci.yml:72-90). Known baseline: some posted non-secret fields still paint to other
   visitors (`_MAIN_PAINTS`, tests/security/test_visitor_isolation.py:22-34).
