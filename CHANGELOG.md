# Changelog

All notable changes to this project are documented here.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## Unreleased

### Changed

- Dialog, Sheet, ActionSheet, AlertDialog, Command, Confirm and ConfirmModal
  paint a native `<dialog>`: Escape closes the top one, the page behind is
  inert, Tab stays inside, and the focus goes back to the opener. **Breaking:** the
  `{id}-scrim` element, `class_scrim`, `class_stage`,
  `OverlayEdge.scrim_id`, `dismiss_on()` and `focus_attrs()` are gone; the
  backdrop is a `backdrop:` class of the panel. Confirm and ConfirmModal
  keep their resting content under the question.
- `ux_compose.dialog` is the HTML element.
- Dialog, Sheet, Popover, HoverCard and Card take a component or tags: write
  `content()` in a subclass. The panel then keeps only its closing button. See
  "A component inside a dialog" in `docs/guides/UI.md` (#248).
- Popover, HoverCard, Dropdown, Select, MultiSelect, Menubar, NavMenu, UserMenu,
  ContextMenu, Fab, DatePicker and Tooltip close on Escape, and all but the
  Tooltip on a click outside, which now also does its own thing. **Breaking:** the
  invisible button over the page (`class_scrim`) is gone: the panel names its opener in
  `data-channel-popover`. The opener closes it too.
  **Breaking:** `MultiSelect.close` and `Menubar.close` are gone, the opener does the same.
  A long press leaves ContextMenu open, however long the finger stays down (#263).

### Security

- `sign_out_everywhere(user.id)` ends every sign-in of a user, for a changed or stolen
  password: cookies, buttons, tickets and open connections (#247). A login that is
  under way with the old password is refused. A user has 50 sign-ins at most.
- A sign-in has a cookie of its own, `uxc_sign_in_...`, beside the one of the
  anonymous visitor. A page that loads slowly can no longer sign its visitor out (#243).
- **Breaking:** the kit Login signs a visitor in for the whole app, and out
  again. Before, it only remembered on the server that this visitor had filled
  it in: the app did not know the user, and "Sign out" left the visitor's id,
  buttons and open connections as they were. `Login.authenticate` now refuses
  everyone until you write it, `Accept` takes the user's id, and `authed`,
  `set_field` and `Reject(blocked=...)` are gone. Its card works without the script.
- A page with Caps goes out with `Cache-Control: private, no-store`, so a shared
  cache cannot give one visitor the Caps of another.
- `App.csrf_guard` puts Channel's cross-site check on a POST route of your own:
  `dependencies=[Depends(app.csrf_guard)]`. Put it on every POST route that acts
  for the visitor; a route without it has no such check.
- PasswordField and Login hide what is typed. Their "Reveal" and "Show" buttons show it
  in the browser alone, without a request (ux-channel #363). They need `ux-channel.js`.
  The password field of Login and the code field of Otp have no action of their own
  any more: only the submit needs the value.
- A call with arguments that the action does not take no longer uses up a Cap that
  works one time.
- OtpGate marks its input as a one-time code, so a refused code is not painted back.
- What a visitor types into a kit form no longer ends up in the page address,
  the browser history or the access log. Chat, Combobox, Command, FilterBar,
  FormLayout, Login, Newsletter, Otp, SearchBar and TagsInput now have
  `method="post"` on the form and `type="submit"` on the main button, so Enter
  runs the action. FilterBar has a new "Filter" button for it (`class_btn`).
  Copied one with `uxcompose add`? Copy it again, or make the same two changes.
- A request without a visitor (a write or a WebSocket with no valid cookie and
  no login) reads the session defaults (#183). uvicorn can start it in a copy of
  the context of the request before it on the same connection, and it then read
  that visitor's values.
- What runs outside `VisitorMiddleware`, such as an app's own handler for
  unhandled exceptions (the 500 page), no longer sees the visitor of an earlier
  request on the same connection (#189). Middleware outside it that calls
  `current_subject()` while it passes a message on now gets `None`; use
  `ux_compose.visitor.identity(scope)` for the logged-in user.
- `host="asgi"` sends the Document's `Content-Security-Policy` with a fresh
  nonce per request, on pages, streams, JSON, 404 and 500, and stamps that
  nonce on every `<script>` / `<style>` tree. It sent no policy before (#146).
  The FastAPI host is unchanged. The `attach_live_client` script tags carry
  the nonce on both hosts; the policy blocked them before.
- `host="asgi"` serves `/ux-dom/static/*` (`x_element.js` was a 404) through
  the same `document.mount` call as FastAPI, and `/css/*` carries the policy.
  `DirectoryASGI` has Starlette's `add_middleware`, `add_route` and `mount`,
  so types, caching, HEAD and 405 match FastAPI. `WebAssets.mount_css` returns
  that host itself, not a wrapper (#146).
- **Breaking:** `host="asgi"` needs Starlette (a declared dependency) to serve
  those files; without it `build()` raises. The docs promised it did not.
- `GET /css/%3F` on Windows is a 404 with the policy on both hosts. It was a
  500 without it on FastAPI.
- `uxcompose serve` and every `uxcompose deploy` / `build --package` template
  start uvicorn with `--reset-contextvars`, so an HTTP request never starts
  with the `ContextVar` values of the request before it on the same
  connection. **Breaking:** uvicorn 0.48 or newer is required, and a
  `ContextVar` set while the app is imported is not visible in requests; give
  it a `default=`. That includes a rounding mode set with
  `decimal.getcontext()` at import: set it on `decimal.DefaultContext`.
  Add the flag to a start command you wrote yourself.
- `uxcompose serve restart-channel` no longer signals the process in the pid
  file. After a killed `serve dev` that number can belong to another program,
  and on Linux and macOS SIGUSR1 ended it. The command now asks through a
  request file on every OS, as it did on Windows, and says so when no
  `serve dev` answers. **Breaking:** SIGUSR1 to origin no longer restarts the
  channel.
- A Cap for one `@action` runs that action and no other. Client data could
  choose a different registered action behind `bridge_actions`, and it ran as
  Cap-verified. The bridge now takes the name from the registration only
  (#186).
- Typed per-visitor kit strings are capped like the search queries, so a
  visitor cannot park a request-sized string in the session store: chat
  and limited-note text 500, form-layout values 500, tags-input draft and
  each tag 64, coupon code 64,
  newsletter / signup / login email 255, wizard / checkout / login name
  200, autosave draft 2000, inline-edit text 200, color-picker hex 32.
  Tags input holds at most `MAX_TAGS` (20) tags. Newsletter, signup and
  login refuse an email over 254 characters, posted or stored, instead of
  accepting its first 254 (the store keeps 255 so a cut address is seen).
- **Breaking:** slots passed to `render(...)` hold for that render only
  (#176). They stayed on the one instance that serves every visitor, so a
  kit page on a `[title].py` route showed one visitor's URL in the next
  visitor's page. Every outermost `render` now runs on a copy of the instance,
  with or without parameters, so what it sets on `self` ends with it, and two
  renders at once no longer lose the stored constructor parameters. What to
  change:
  - `app.behavior.get("stepper").render(steps=...)` to set a widget up: write
    `app.add(Stepper(steps=...))` or a subclass. Actions and morphs do not see
    a slot passed to `render`.
  - A value cached or counted on `self` in `render`, also in a
    `RefState(shared=True)`: set it in an action or when the app starts.
  - A list or dict changed in place (`self.rows.append(...)`) is still the
    shared one.
- A slot given to the constructor is on the instance, so actions see it, also
  before the first render. `render` no longer puts it back over what an action
  has set: a dismissed `Toast(items=...)` row came back.
- `render(title=...)` for a slot backed by a state field shows for that render
  and writes no visitor state. On a live page GET it was a 500 for `Avatar`,
  `UserMenu`, `Dialog`, `AlertDialog`, `Sheet`, `Toast` and `Countdown` (#177).
- **Breaking:** `Chat.peer_done` (the house's reply into the shared room)
  needs the `chat.peer` Cap. It was public (`caps=()`), so any visitor
  could POST it through a host `/act` door and push the room's 100-row
  window. A host that runs it calls it with that Cap.
- A Comments reply is clipped after its `↳ ` prefix, so it is at most
  `MAX_TEXT` characters.
- `Comments.can_moderate()` documents that it also runs on the page GET,
  where per-visitor state reads its seed: decide from
  `ux_compose.visitor.current_subject()`, and return False without one.
- A visitor is minted only on a `GET` or `HEAD`. A `POST` without a valid
  visitor cookie gets no visitor and no cookie, so its per-visitor writes
  are refused (401). A cross-site form can no longer plant an
  attacker-filled anonymous session, and cookieless POSTs no longer grow
  the store.
- `VisitorMiddleware` is installed innermost, so an
  `AuthenticationMiddleware` added before `use_channel` is seen: the
  logged-in user is the subject, not `anon:`.
- Over https the visitor cookie is `__Host-uxc_visitor` with `Secure`
  (Path=/, no Domain), and only that name is read. https is the request
  scheme or the first `X-Forwarded-Proto` value, so it holds behind a
  TLS-terminating proxy that sets that header. Plain http keeps
  `uxc_visitor` without `Secure`. `uxcompose serve dev` forwards
  `X-Forwarded-Proto` on both hops (HTTP and WebSocket). See
  [host reference](docs/reference/host.md#visitor-identity).
- A logged-in identity that starts with `anon:` is not accepted as the
  subject, so a login cannot take an anonymous visitor's state.
- A new visitor cookie is not a new rate limit (#206). Channel counts anonymous
  visitors by client address, logged-in users by id. `submit_intent[_async]`
  has the same limit, also without a visitor. Behind a proxy it needs the
  visitor's address: see the entry on `uxcompose deploy` (#209).
- **Breaking:** outside dev the channel secret needs 32 characters, not 16, and
  Channel runs with its production settings: a POST needs the `X-Channel`
  header (`ux-channel.js` sends it), a Cap lasts 15 minutes instead of an hour,
  and one visitor can call one action 300 times a minute.
- `uxcompose serve restart-channel` keeps ux-channel's records of used
  once-Caps and nonces and of revoked tickets when it empties the shared
  sqlite bag, so all three are still refused after the restart.
- `host="asgi"` no longer decodes a page path a second time. `/%2561dmin`
  served `/admin` there and got past a middleware that compares
  `scope["path"]`; a path parameter `100%25` arrived as `100%`. FastAPI was
  not affected (#171).
- `host="asgi"` serves a page only for its exact path. `GET admin` (no slash),
  `/admin/`, `/admin//` and `/team/1/edit%0A` served the page past the same
  guard. A trailing slash is now a 307 to the exact path, as on FastAPI; the
  others are a 404. `/item/%7Bid%7D` is no longer a 500 (#171).
  On `host="fastapi"` with Starlette before 1.11.1, `/admin%0A` still serves
  `/admin` past such a guard: upgrade to `starlette>=1.11.1` (#173).
- The `uxcompose serve dev` origin forwards the path as the browser sent it.
  `/a%2Fb`, `/100%25` and `/%2561` reached the worker decoded once too often.
  A redirect from a FastAPI page no longer sends the browser to the worker's port,
  also when it has no slash after the port, and keeps its bytes.
- `uxcompose serve dev` no longer answers with a 500 while a worker restarts.
  The origin waits a few seconds for the worker, then sends a 503 page that
  reloads itself. It never sends a request twice: a POST that may already have
  run is a 500 that says so. A page that takes over 15 s is a 504 without a reload.
- **Breaking:** `uxcompose serve dev` listens on 127.0.0.1, not on every
  interface. Dev mode shows error texts and trace pages, and anyone on the same
  Wi-Fi could open them. For a phone or a container, add `--host 0.0.0.0`.
  `serve prod` still listens on every interface.
- A page opened as `http://localhost:8080` or by the machine's network address
  works through `uxcompose serve dev` (#218). Channel refused every click there:
  the origin did not pass the browser's `Host` on. It does now, for HTTP and
  WebSocket.
- **Breaking:** the `uxcompose serve dev` origin answers only under an IP
  address, `localhost`, `*.localhost`, and the names given with `--host` and
  `--tunnel`. Any other name is a 403 that says what to add: `--allow-host NAME`.
- `uxcompose serve dev` delivers server push (`data-channel-push-topic`). The
  origin waited for the end of the event stream, so no event arrived.
- A worker behind `uxcompose serve dev` sees the address of a phone on the
  network, not `127.0.0.1`, and never one that the client wrote in a header.
- `uxcompose serve dev apps.pulse.server:app` starts from a folder without
  `routes/`. It exited with 1, because `serve dev` watched `./routes` too. It
  watches `.` with everything below it, so `routes/` is still covered.
- `make shop`, `make studio` and `make pulse` serve on 127.0.0.1 in dev mode by
  default, as `make nook` does. They listened on every interface.

### Added

- `sign_in(user_id)`, `sign_out()` and `current_user()`: who is signed in, for the
  page, the action, the buttons and the tickets at once. [Guide](docs/guides/SIGN_IN.md)
  with a users table, password hashing and a limit on wrong passwords.
- `go(href)` of ux-behavior reaches the browser: an action can return it to load
  another page.
- A page takes a component like a tag: `div(Tasks())` shows it with the state of
  the visitor who loads the page (#224). `Tasks().render()` in a page does the same; it
  showed the start values, so a visitor's data looked deleted after a reload. A
  component that the app does not know, the same one twice, or arguments that its
  next update would lose raise with the line to write.
  [Guide](docs/guides/UI.md#several-components-on-one-page)
- Forms work when `ux-channel.js` did not load: `post_form(...)`, `act(...)` and all kit
  forms post to Channel with the Cap of the page. A refused form comes back on its page
  with the message, the error at its field and the typed text. See `HOST.md`, "Forms".
- `@action(once=True)`: every Cap for the action works one time, a second click gets the
  first answer.
- **Breaking:** `act()` has no `target=` any more, and its form no longer posts to
  `/act/{action}`. Delete your `/act` route: Channel takes the post.
  Copied a kit form with `uxcompose add`? Copy it again.
- Session state is per visitor. Pins ux-channel @ `97e5e7b` (per-visitor keys expire after `session_ttl_s`): a
  session-plane `MorphState` belongs to the verified Cap subject.
  `VisitorMiddleware` reads it as the request's visitor (`reading_as`), so
  a page GET paints that visitor's values. Counter's count and Newsletter's
  email are `MorphState` now, so one visitor's clicks or address never show
  on another's page. `mint_cap` inside a request binds the Cap to the
  visitor (`sub=`) unless `sub=` is given. In-process
  `submit_intent[_async]` runs as the request's visitor. The example apps'
  `/act` and `/action` doors run actions through Channel as that visitor.
  atelier_shop's door now runs only public actions, like the other apps.
  atelier_shop's `/intent/{action}` route is removed: it minted a Cap for
  any posted action name, so it ran capped actions for anyone. A Cap
  without a visitor is refused with a 401 (`NoSessionSubject`) when it
  writes per-visitor state.
- Every page Cap is bound to its visitor (`sub=`). A logged-in user is
  `scope["user"].identity`. Anyone else gets a server-minted `anon:<random>`
  in a signed, HttpOnly, SameSite=Lax visitor cookie (name and `Secure`
  as in the Security entry above). A forged cookie gets a new visitor. The Channel principal is the
  same subject, so a Cap painted for one visitor does not run for another.
  See [host reference](docs/reference/host.md#visitor-identity). Pins
  ux-channel @ `c7b763b`.
- `uxcompose build --check` verifies without writing anything (no CSS,
  no bundle, no Tailwind cache change, no `__pycache__`; it passes on a
  read-only tree): `app.py`; `tailwind` compiles to a temp file and FAILs
  when `output.css` differs from it (stale) or is missing, never
  downloading or repairing the cached CLI
  (`resolve_tailwind(read_only=True)`); the `doctor` law scan; and
  `package`, every `--package` check (file set, `doctor --prod`, import
  from the bundle alone, then ASGI lifespan startup (a failure, an
  exception or a 30 s hang FAILs) and an in-process `GET
  /ux-dom/static/x_element.js` and `/css/output.css` that must return 200
  with a JS/CSS content-type, so a library-JS 404 FAILs `--package` too;
  ux-compose pin) on a copy in the system temp dir, with the same one-line FAIL messages. Exit 1 on any FAIL. It does
  not import the source tree. `--package`, `--archive`, `--out`, `--name`
  and `--skip-import` with `--check` exit 2. Library:
  `ux_compose.cli.package.check_bundle`. The "no product app found" error
  for an `app/main.py` tree now says to start one with
  `uxcompose create-app`. A guard test keeps sources and docs on
  `uxcompose build` and on package static `/ux-dom/static/x_element.js`
  as the only library JS source.

- `uxcompose build --package` writes a runnable bundle to `dist/<name>/`
  (`--out`, `--name`) after every build step passes; `--archive` adds a
  byte-identical `dist/<name>.tar.gz` (sorted members, one `<name>/` root,
  uid/gid 0, mtime `SOURCE_DATE_EPOCH` or 0). The bundle is an allowlist:
  root `*.py`, `requirements.txt`, `README.md`, existing deploy files, and
  source/asset/config file types under `routes/`, `components/`, `assets/`
  and `deploy/`, plus every `*.py` under the app root (`lib/`, nested
  packages); every other file is left out and listed. Before the bundle
  is moved into place, `python -I -B` imports the entry from a copy of it
  alone, and a failure refuses the build. Generated:
  `run.sh` (`exec uvicorn app:asgi --app-dir .`, one-line secret refusal
  before boot), `README.RUN.txt`, `MANIFEST.json` (bundle marker,
  per-file sha256, `resolved` commits for ux-compose and the four
  specialists; no absolute path, no timestamp). Refused, with nothing
  written: an `--out` that is the app, one of its parents, inside its
  source, or a non-empty directory not made of this tool's marked bundles
  (checked on the resolved path; only a marked bundle is ever replaced,
  through a temp dir and rename); a key-shaped file (`.env*`, `id_rsa*`,
  `*.pem`, `*.key`, `*.p12`, `*.pfx`, `.netrc`, `.npmrc`, private-key
  content, …; best-effort, so secrets belong in the environment) inside
  an allowed directory; any symlink in the tree;
  a `doctor --prod` FAIL row on the bundle; a ux-compose line that is not
  the running ux-compose; `-r`/`-c` includes. A dirty editable checkout
  prints a `WARNING:` line. Library:
  `ux_compose.cli.package.write_bundle`.

- `uxcompose doctor --prod` checks product readiness after the law scans:
  `product` (`app.py` at the root; an empty dir fails), `dep:uvicorn` and
  `dep:fastapi` (importable in the running interpreter), `requirements`
  (`scaffold.scan_requirements` reads the file as pip does: continuations,
  comments, option lines, `-e`, local `-r` includes; one line per
  distribution, ux-compose named, no specialist beside it; a remote `-r`
  is WARN), `secret`
  (`secret_readiness`), `DEBUG` (ux-behavior's `debug_requests_dev`),
  `.env` (WARN when present; FAIL when a Dockerfile exists and
  `.dockerignore`, read the way Docker reads it, does not exclude it), `deploy:render` and `deploy:vps` (the
  generated file declares `UX_CHANNEL_SECRET`), and with `--port N` a
  `SO_REUSEADDR` bind test on `--host` (default `0.0.0.0`; WARN). A FAIL row exits 1 unless `--no-fail`. The
  check is static: no app import, no network. `doctor` without `--prod`
  prints the same report and exit code as before. Library:
  `ux_compose.doctor.scan_product_readiness(root, *, env=None, port=None,
  host="0.0.0.0")`. `packaging` is now a declared dependency.

- CI PyPI installs use `uv pip install --exclude-newer`, set to 14 days
  before the run. `ci/check_dependency_cooldown.py` fails the job when a
  resolved distribution is younger than that. Git SHA siblings stay pinned;
  their PyPI dependencies use the same cutoff. There is no override: a
  newer dependency waits out the 14 days, or it gets an explicit pin in a
  reviewed pull request. The cutoff is CI-only. Makefile `pip install`
  targets are not under it.

- Trust now comes from `dispatch_verified(name, payload)` (one wire call after Channel accepts a Cap) or `app.trust()`, and the `_trusted` keyword is gone. `async_dispatch_verified` is the async twin. Developer-authored server code uses `app.trust()`. A bool no longer grants trust (ux-behavior #20, pin `09a9a65`).
- Outside dev, a live FastAPI attach failure fails the boot. `wire/boot.py` sets `strict_attach=True`. `use_channel` raises when attach returns no channel, and a `TypeError` from attach is not retried. A missing secret raises `RuntimeError` (`attach() requires UX_CHANNEL_SECRET or UX_BEHAVIOR_SECRET outside dev`). A 13-character secret raises `RuntimeError` from attach itself (`[ATTACH_SECRET_REQUIRED] ux_channel refuses the channel secret: capability secret must be at least 16 characters`), with or without `strict_attach`: attach checks the secret with ux-behavior's `attach_secret_problem` (pin `f12321f`, ux-behavior #22) before `Channel.boot`. A `REDIS_URL` that `Channel.boot` refuses, or anything else `attach` raises, stops the process instead of continuing without Caps. Atelier shop and studio fail at boot the same way.
- `App.dispatch` takes the action name positionally (`dispatch(self, action, /, **kwargs)`). A payload key named `action` passes through as a normal keyword.
- A posted key a named signature does not declare is a validation error (ux-behavior pin `09a9a65`), including a payload key named `self` and a host field such as `csrf`. The action does not run. The result is the ordinary validation result, never a 500. The component instance stays the component. A `**kwargs` signature does not receive that key either.
- Kit `set_field` keeps what a browser typed. `fireControl` posts the value under the input's own name (`text`, `email`, `q`, `hex`, `tag`), and `set_field` took it only through `**kwargs`, so nothing was stored. Chat, ColorPicker, Combobox, Command, FilterBar, FormLayout, Login, Newsletter, Otp, SearchBar and TagsInput now name those inputs in `set_field`; `FormLayout.submit`, `Login.submit`/`_take_fields`, `Otp.verify` and the Combobox/Command/Typeahead `_take_q` extras drop `**kwargs` the same way. Unknown keys stay a validation error. Login's password and Otp's code are accepted by `set_field` and discarded, never stored. FormLayout names its default `FIELDS`: a host that overrides `fields` overrides `set_field` and `submit` with its own names, or every post is refused with a validation error. `FileUpload.add` names `file`, which its file input posts, so a browser pick runs instead of being refused. `Slider.set_value` and `SpinButton.set_value` drop their unused `**kwargs`: they name `value`, and any other posted key is now refused instead of silently dropped.
- `FilterBar.choose` names `q` and does not store it, so a chip inside the query form still applies.
- `Otp.verify` clears the posted code after a successful check and on every refusal, including a code rejected for its length. The page says the secret is cleared. The refused code is not left on the shared instance. The input stays `value=""`.
- `Login.submit` uses only the password posted in that request. A missing password (`""`) is refused with "Enter your password." and does not keep a previous visitor's password. A whitespace password is a password: under 8 characters gets the length error, and 8 or more reaches `authenticate` unchanged, including leading or trailing spaces. A short password still gets the length error. A posted password, a posted OTP code, and PasswordField's secret (the lede and the type=text input, including after Reveal) are not painted back into the page. The lede is eight bullets when a secret is stored, and `empty` when it is not, so the length is not painted.
- `scripts/chrome_floor.py` is the Chrome 155 check. CI and the Login and PasswordField browser tests call that script. A major below 155, a version with no digits, a broken binary, and a missing binary exit non-zero.
- Login's password input carries `data-ux-keep-value`. The server still paints `value=""`. ux-channel @ `0ffe8e9907cd1a0701ffc8cb2e5414d6b39d2996` (#64 merge) copies the live value in that browser after Show and Hide. Password and text are one class, so Show keeps the typed password. PasswordField's secret input does not carry the mark: Hold and Hide clear the plain-text field, because Reveal is what puts the secret on screen and this field is always `type="text"`.
- `App.control` and `App.mint_cap` take the action name positionally. A payload key named `action` passes through, as it does for `App.dispatch`.

### Changed

- The example apps have no `/act` and `/action` routes any more: their forms and buttons go
  to Channel. The shop's review dialog is part of `Cart`, checkout is `once=True` and asks
  `may_order()`, and the shop works without JavaScript.
- **Breaking:** the kit `LiveOrder` has one "Place order" button. `place_minted` and
  `mark_refused` are gone: they were for the studio's own `/act` route.
- The first hour with a new app stops at the mistake, with one clear message:
  - A file in `routes/` whose component is not named like the file is an error
    that names the file and the expected class. The page was missing without a
    word. `my_page.py` now takes `MyPage`; start the name of a file that is no
    page with an underscore.
  - A `render()` that can only return nothing is an error at the start.
  - `build(base=...)` with a folder that does not exist raises.
  - A misspelt name in `channel_settings` names the right one.
  - `serve dev` and `serve prod` say so when the folder has no app or the port
    is taken, before they print an address.
- `create-app` writes a `.gitignore` (`.env`, the files of `serve dev`), and its
  `requirements.txt` has the `[serve]` extra, which `serve dev` needs.
- The install lines in the docs work in PowerShell too, and the first example
  no longer turns the Channel off.
- Sibling pins. **Breaking** where marked; the rest is in the changelogs of ux-channel ([CHANGELOG.md](https://github.com/bitplorer/ux-channel/blob/851f59a/CHANGELOG.md), newer entries in [changelog.d](https://github.com/bitplorer/ux-channel/tree/851f59a/changelog.d)) and [ux-behavior](https://github.com/bitplorer/ux-behavior/blob/81516d8/CHANGELOG.md).
  - ux-channel @ `851f59a`, now with its `asgi` extra, so form posts to `/action` work. **Breaking:** a `TypeError` in an action is a logged 500 and no longer a `bad_request` (#229); arguments get the type the action asks for (#248); the client never fills a parameter that starts with `_` (#234); a stored value comes back equal or is refused at the write (#249); a session number is no longer refused because of its key's name, so `cart.count = 3` is stored (#226); a Redis URL that cannot be used is an error, and every store uses that one Redis (#246); production needs shared once-Cap and idempotency stores (#133); `ChannelConfig` refuses values without a meaning (#280) and loses settings that did nothing (#276). A page left open longer than its Caps goes on without a reload (#275). Typed text goes out once and in order (#254, #258). **Security:** the rate limit counts per visitor and action (#252), one body limit holds for every POST (#197), one config per registry (#276), a revoked ticket stays refused (#273), one caller cannot use up the idempotency store (#118).
    **Security, breaking:** what an action sends is filtered (`morph_html_policy="strict"`, ux-channel #306): a patch loses `script`, `iframe`, `template` and the like, and `navigate` leaves the site only for a host in `navigate_allowed_hosts`. `channel_settings=` sets both. Every POST route of the Channel refuses a post from another site, in development too (ux-channel #300), and a form post without `X-Channel: 1` needs an allowed Origin (ux-channel #310). **Breaking:** a push is painted as for nobody, so `ctx.principal` is `None` in it, and `render` runs in a thread after an `async def` action (ux-channel #298).
    **Security, breaking:** production refuses a secret that can be guessed, such as 32 equal letters (ux-channel #355), and `UX_CHANNEL_ENV` decides over `DEBUG` when it is set (ux-channel #361, ux-behavior #42); `serve dev` stays development. A second submit during the first one is sent, and typed text stays (ux-channel #346).
    **Breaking:** `set_attr` with `False` removes the attribute, and on `aria-*`, `translate`, `autocomplete` and the like a boolean writes its word (ux-channel #311, #378); `/batch` takes its list only as `intents` (ux-channel #314); `ops` that are not a list are refused (ux-channel #357); a page read by an agent counts in its call budget (ux-channel #352). A cancelled request ends at once and its action is finished on its own (ux-channel #345), so FastAPI can close a database session from a dependency while a sync action still uses it: open the session inside the action. A `ContextVar` set in an action no longer reaches the caller of `async_dispatch`. **Security:** a WebSocket message has the limits of an HTTP body (ux-channel #326), and the trace and the recorder keep no Caps (ux-channel #325).
    **Breaking:** `ux_channel.components` is gone (ux-channel #397). `ch.wrap`, `ch.control(extra=...)` and the other
    functions that write attributes read names and values as `set_attr` and ux-dom do, and raise for a name that HTML
    cannot have or one given twice (ux-channel #402, #407). **Security, breaking:** the `X-Channel` check accepts only `1`
    (ux-channel #412), and the widgets show a value of the app as text: pass markup as `{"html": ...}` (ux-channel #394).
    **Security:** the widget libraries and the LiveKit client load with a hash (ux-channel #384, #388), and the JSON of a
    plugin bag cannot end its script (ux-channel #390).
    A widget survives a paint around it, and what a visitor does in it can run an action (ux-channel #401). The client
    paints HTML with a refused attribute without that attribute, and no longer empties the region (ux-channel #405).
    A refused value no longer uses up a Cap that works one time (ux-channel #367). Live updates go on after a lost connection (ux-channel #354). Field errors mark the form that was sent (ux-channel #364). For your own components: `<dialog open data-channel-modal>`, `data-channel-popover` and `data-channel-reveal` for a password (ux-channel #356, #363).
  - ux-behavior @ `81516d8`. **Breaking:** a field and an action of one component cannot share a name (#34); outside dev `attach()` uses the production settings (#36). `attach()` takes Channel settings such as the rate limit (#40), mounts at the path it is given (#28), and counts a start value set on the instance for session fields (#29). A page GET reads a fresh copy of a RefState seed (#26). `@action(once=True)`: each Cap for the action works one time (#41). **Breaking:** `dispatch()` raises `ValidationError` for arguments that do not fit, and an action can raise it with a message and fields; the visitor gets a failed Result with both, no morph to an `…-error` id that no page had (#43). **Breaking:** `RefState(shared=True)` lives in the Channel's state store, so every worker and `serve dev`'s page show one value and a restart keeps it; it takes text, numbers, lists and dicts, and a change in place is lost (#44). **Security:** a Cap must name its action (#32).
  - ux-dom @ `334ed98` (#142: UTF-8 sources, `system()` removed). **Breaking:** `True` and `False` write the word on `aria-*`, `data-*`, `draggable`, `translate`, `autocomplete` and the like: `aria_expanded=False` renders `aria-expanded="false"`. Pass `None` to leave one out (#147, #149). New `dialog` tag (#151). **Security:** `str()` of a parsed tree escapes its text and values (#144).
    A component in a `Fragment` gets the attributes of the group as a tag does (#156). **Breaking:** two `x-data` that
    cannot be merged raise (#154), a `ReactiveComponent` keeps no tags and takes no children or attributes from outside
    (#157), and a `render()` that returns a `dict` of attributes raises (#164). `hx_on__after_request` and
    `tag["hx_on_click"] = ...` write the names that htmx knows (#160, #166).
  - ux-motion @ `b190eea` (#22: the player strips unsafe HTML from `html=` payloads; #24: `set_attr` with `False` or `None` removes the attribute).
- **Breaking:** an action refuses values with `raise ValidationError("Check the fields",
  fields={"email": "Enter an email"})`, now also exported here. The form comes back one time with the
  message, each error at its field and the typed text, with `ux-channel.js` and without. Login,
  FormLayout, Otp, OtpGate, Newsletter, SignupForm and Coupon work this way: their `err*`, `error`
  and `errors` fields and the `class_input_err`, `class_hint_err` and `class_alert*` strings are gone.
  Style the errors with `class_form` and `aria-[invalid=true]:` in `class_input`. Before, the error of
  Newsletter, OtpGate, SignupForm and Coupon stayed after a reload.
- **Breaking:** `post_form` refuses a second action button. Without the script every button sent the
  first one's action. Put the second action in its own `act(...)`.
- `use_channel()` again with the same `channel_settings=` is no longer refused when ux-channel spells a value its own way, such as `{"cek": " Require "}`.
- `uxcompose serve dev` gives your actions new code. After a save an action ran
  its old code, and nothing said so. Now a new Channel worker takes over when
  nothing is open, and the stored state stays. A call, a stream or an action
  that is open is not ended: the terminal and the page say that clicks still
  run the old code. Code that does not start leaves the old worker up, and the
  page shows the error with its file and line.
- `uxcompose serve restart-channel` keeps the stored state; `--fresh` clears
  it. It reports success only when the new worker answers, and says why when it
  does not start. It reported success before the worker was up.
- The bar "waiting for ui worker" also appears when the page's code has an
  error. The page waited for it only after the worker was back.

### Fixed

- `uxcompose serve restart-channel` always gets its answer from a running serve dev
  (#256). Before, a request was lost when another program held the answer file for
  a second, it waited for as long as files were saved, and two commands at once
  lost each other's answer. Each command now has files of its own.
- A page answers GET and HEAD also when a route with other methods has its path
  (#252). With `host="asgi"` such a route made GET a 405. Both hosts now answer the
  same: HEAD on a page is a 200 (it was a 405 with `host="fastapi"`), another method on
  a page is a 405 (it was a 404 with `host="asgi"`), and the `Allow` of a 405 names
  every method that something on the path takes. Where a route of yours answers GET, the
  page does not answer HEAD.
- Every button of the example apps sends its click once, to a route that exists
  (#222). In the Atelier studio they did nothing (404), and in Pulseboard each
  click ran its action twice. `pulseboard.js` now only applies the theme.
- The kit `Slider` sends its value on `change`, so the arrow keys work too
  (#222).
- `uxcompose deploy` says which proxies uvicorn believes about a visitor's address (#209). On Render the platform's default is everybody, so the address was not reliable; on Fly every visitor had the same one. Render and Railway publish no proxy addresses, so there all visitors count as one. For files you already have, run it again with `--force`. See [host reference](docs/reference/host.md#visitor-address-behind-a-proxy). uvicorn 0.48 is the minimum now.

- Cross-OS leftovers of the CLI. `uxcompose build --package` reads its
  import check as UTF-8 on every OS, so an app's error text is shown on
  Windows instead of `exit 1`; the `import:` step does the same.
  `--archive` retries a briefly locked `.tar.gz` like the folder.
  `doctor --prod --port N` also warns about a listener on `127.0.0.1`,
  which macOS hides from a `0.0.0.0` bind. `deploy --provider docker`
  prints a PowerShell line on Windows, `README.RUN.txt` has the Windows
  commands, and printed `pip install` hints use double quotes (cmd.exe
  keeps single ones). macOS CI runs the whole unit suite. Printed `cd`
  lines quote the path. `deploy` turns the folder name into a safe app
  name (`My App` is `my-app`) and refuses an unsafe `--name`. A port the
  user may not bind is "cannot bind", not "in use".
- `uxcompose build --package` / `--archive` replace a bundle completely
  or not at all: a bundle or archive locked by a running app is named in
  one line instead of a `PermissionError` traceback, and the old bundle
  and archive stay as they were. Both new ones are finished before the old
  pair is touched, the next build undoes one that was killed, and a second
  build into the same `--out` stops with one line. A leftover work folder
  or temp archive no longer blocks a build or ships as app source.
  A stray file there (`.DS_Store`) does not undo a finished build or block
  the next one, and a link there is refused before anything moves. `--name`
  may not end in a dot or `.tar.gz`.
  A read-only source file no longer makes
  the next build fail on Windows (the bundle's copy is owner-writable;
  the source keeps its mode). `serve dev --tunnel cloudflare` reads
  cloudflared's output as UTF-8.
- `uxcompose serve dev` on Windows no longer leaves its workers running when origin is killed hard (Task Manager, a test timeout, a killed parent). Each run left four processes behind: the channel uvicorn, the ui watchfiles, and their children. Every worker, the Tailwind watch and the tunnel now sit in a Job Object that kills them when origin's handle closes, however origin ends. POSIX is unchanged: a SIGKILLed origin still leaves its workers.

- `uxcompose serve dev` works on Windows. It crashed at once with `AssertionError: pass_fds not supported on Windows`. Same origin + ui + channel processes. On Windows each worker binds `--port` on 127.0.0.1 instead of an inherited `--fd`, `watchfiles` reloads the ui worker on `*.py` (uvicorn `--reload` there stops every process on the console), Ctrl-C ends each child tree with `taskkill /T /F`, and `serve restart-channel` pokes origin through its request token instead of SIGUSR1 (a read that overlaps the token write no longer stops it for the session). Origin routes only to a worker that proves this run's key, so a process that takes a worker port in the moment before uvicorn binds it gets no traffic; serve dev stops with one line instead. Channel never reloads on a ui edit. POSIX is unchanged. `watchfiles` is required for `serve dev` on Windows. CI runs a serve dev smoke test on Linux, macOS and Windows.

- The serve dev origin keeps repeated headers apart. Two `Set-Cookie` headers became one broken header, and a repeated request header kept one value. WebSocket subprotocols now pass through to the worker. The serve banners print `http://127.0.0.1:PORT` instead of `0.0.0.0`, and keep the brackets of an IPv6 host.

- `uxcompose build` no longer crashes with a `TimeoutExpired` traceback when the app takes over 30 seconds to import, as on a busy machine. The import step allows 120 seconds, like `--package`, and then fails with one line. A Tailwind compile that takes over 180 seconds is one line too, also in `--check`.

- **Breaking:** `build(live="auto")` raises when Channel, the Cap Host or Motion cannot attach (#192). It started the app without them and said nothing. `live="null"` is the way to start without Channel; an unknown `live=` value raises `ValueError`. `cek="off"` with a Channel raises too; the Cap Host stayed on.

- **Breaking:** `build(level=1)` attaches no Channel (#199), as the docs say. `live="auto"` attached it anyway, also in an app from `create-app --level 1`. `level=1` with `live="channel"` and `level=2` or `3` with `live="null"` raise `ValueError`. So does any level other than 1 to 3: `build` treated 0 as 1, and `create-app` refuses it too. The quickstarts leave `--level 1` out, so their app answers clicks.

- **Breaking:** `cek=` is `require` or `off` (#196). `adapt` is gone and raises `ValueError`: the app said `adapt` while the Cap Host decided. `use_cek()` no longer changes a running Channel. It raises when the Channel was booted with another Cap service, and so does a `use_channel()` after `use_cek(mode="off")`. Pick the service with `ChannelConfig(cek=...)`.

- **Breaking:** `app.mount(asgi_app=)` raises for an app that is no FastAPI app, for `host="asgi"` and for `bind_pages=False` (#204). The pages went nowhere, or `host=` was ignored. Gone: `base_directory=`, its second name for `base=`, and `package_name=` of `app.mount()`, `mount_surfaces()` and `scan_surfaces()`, which was dropped when no such package could be imported. `create_app(host=)` raises for an unknown host; it wrote `auto`.

- Without a Channel (`level=1` or `live="null"`) the page no longer loads `ux-channel.js`, which nothing served (#202). `build()` logs one warning for each component in `routes/` with live actions, because a click on them does nothing there.

- **Breaking:** `build()` and `use_channel()` use every argument or raise (#198). They accepted these and ignored them: `use_channel(asgi_app=, config=)`, any argument of a second `use_channel()`, an object that is no FastAPI app or no Channel; for `build()`, an `asgi_app` that is no FastAPI app, or with `host="asgi"`; `openapi=` with `host="asgi"` or your own app.

- **Breaking:** an `@action` that Channel cannot serve stops the app at startup (#188). An id such as `my-box` is fine in HTML but not in an action name. Such an action worked in `app.dispatch(...)` and was missing live, without a message. The error names the action and what is wrong with its name. `App.boot(level=2)` and `level=3` raise attach errors too; they were only a note. The checkout dialog of the demo shops had such an id and now opens.

- `build(..., channel_settings={"rate_limit_per_minute": 600, "max_cap_age": 1800})` and `use_channel(channel_settings=...)` set fields of ux-channel's `ChannelConfig` (#211). An app could not change its call limit or the life of its Caps. An unknown name, a wrong value, or a setting without a Channel raises.

- `build(host="asgi")` with a live Channel answers actions (#194). The pages rendered, but there was no Channel endpoint and their buttons did nothing. A FastAPI app now carries the Channel, at the same path and with the same secret as `host="fastapi"`, and passes every other request on. **Breaking:** an `asgi_app` that cannot carry the Channel raises; it was dropped without a message. `use_channel()` without an app takes `UX_CHANNEL_SECRET` or `UX_BEHAVIOR_SECRET` too, with the production settings unless `DEBUG` is on; it used a random secret and the development settings. A WebSocket on a path without a route is closed (403) with `host="asgi"`; it was a 500.

- An `@action` behind Channel gets the types it asks for, like an ux-channel action: a form's `"5"` is `5` for `n: int` (ux-channel #248). It was refused, with `ok: true` in the answer. A value that does not fit is a 422 that names the field, and a missing one is refused by Channel too. An action that declares `principal` gets the caller. `app.dispatch(...)` in the process stays strict. **Breaking:** an annotation that names nothing at runtime stops the app at startup, as in ux-channel.

- `python app.py` in a fresh create-app no longer prints a `dispatch:` error on a live app. The demo ran `hello.inc` with no visitor, and per-visitor state refuses that. Live apps skip the demo; click in the browser (`uxcompose serve dev`).

- A fresh install 500'd on every request: opentelemetry-api 1.46.0 made
  `get_logger`'s arguments keyword-only and FastAPI 0.165.1 passes them
  positionally. ux-compose now requires `opentelemetry-api<1.46` (so
  create-app bundles get it too) until a FastAPI release works with 1.46.
- `docs/internals/PLACE.md`: identity for authorization is the verified
  principal; a subject-bound Cap requires principal == subject
  (ux-channel#68); a subject-less Cap's `ctx.principal` may come from client
  args (ux-channel#72), so it is not identity.
- Security: a route body that is a plain `str` or `bytes` is untrusted HTML
  and goes through ux-dom `sanitize_html` on both hosts, with or without a
  Document, and through `brand_wrap`; main sent it through `raw()` (or as
  is, with no Document) unsanitized, so `'<img src=x onerror=alert(1)>hi'`
  ran script. Morph HTML follows the same rule: every HTML field the
  client inserts goes through `wire.caps.ops_to_wire`, where a plain `str`
  / `bytes` is sanitized, whether it comes from `update_with(html=)`, a
  string `render()` (`Component.__render__`, `update_with`, `morph_play`,
  ux-behavior's refresh), `ux_behavior.update(target, str)` (validation
  messages included), a `morph` / `swap` dict, or a motion `enter`
  `html=`. HTML compose renders from a ux-dom tree is trusted
  (`helpers.TrustedHtml`, `__html__`), so `hx-*` / `x-*` attributes on a
  tree survive the morph; a `Markup` stays as written. The pinned
  ux-channel `0ffe8e9` client has no morph guard of its own, so this is
  the only layer. Every HTML sink (route body, stream chunk, `render()`,
  `update_with(html=)`, `ux_behavior.update`, `morph` / `swap` ops, motion
  `enter` html, `brand_wrap`) applies one closed type contract,
  `ux_compose.dom.html_value` / `html_text`: `__html__` (`Markup`) and real
  ux-dom trees (ux-dom `dom_tag` / `Component`, `Document`, compose
  `Component`) are trusted and rendered by ux-dom; `str`, and `bytes` as
  strict UTF-8, are sanitized; `None` is empty; anything else (list,
  tuple, dict, numbers, an object whose `__str__` returns HTML) raises
  `TypeError` naming the sink, and undecodable bytes raise `ValueError`.
  Main `str()`-coerced those values, so a list or `__str__` object reached
  the client as raw HTML and `bytes` from `render()` were sent as written;
  a route that returns one is now a 500. A generator body
  goes through `sanitize_html_stream`: `str` / `bytes` chunks are untrusted
  (bytes decoded as one UTF-8 stream), tree and `Markup` chunks are sent as
  written, and the joined output equals `sanitize_html` of the joined text
  wherever the chunks split. A stream that holds more than 1 MiB without a
  safe HTML boundary raises `HtmlStreamOverflow` and sends none of the held
  text: a logged 500 before the first byte (any other error before the
  first byte is now a 500 too, not an empty 200), an aborted response with
  no final chunk after it. `Markup` stays explicit trust; a Response object
  passes through as before. Behavior change for apps that relied on
  unsanitized strings: `<script>`, `<style>`, `<link>`, event-handler
  attributes, `javascript:` URLs, `<!doctype>` and unknown tags are removed
  or unwrapped, attributes come out sorted and double-quoted, and
  `return tree.__async_render__()` (plain `str` tokens) is sanitized too.
  Return `Markup(html)` for HTML you trust, a tree, or
  `StreamingResponse(tree)`. Output gains no trailing newline. Tests:
  `tests/security/test_route_strings_sanitized.py` (attack strings through
  real routes, both hosts, random chunk splits; Chromium with the CSP
  bypassed: 0 executions, while the same strings as `Markup` execute) and
  `tests/security/test_morph_strings_sanitized.py` (each morph path through
  the real `ux-channel.js` / ux-motion player in Chromium: 0 executions;
  `Markup` executes; a tree's `hx-*` / `x-*` attributes survive).
- `doctor --prod`'s requirements scan (#140) names every requirement by
  what it installs, in every form, and FAILs when that is a specialist
  (ux-dom, ux-channel, ux-behavior, ux-motion; PEP 503 spelling): the
  declared name (`name`, `name @ url`, `#egg=`), else a wheel filename
  (now also with a marker, `#sha256=`, `?query`, `file://` or a local
  path), else a `bitplorer/<repo>` URL (now also `-e` without `#egg`),
  else an sdist filename, else a local checkout's `[project].name` or
  specialist folder name (`-e ./vendor/ux-dom`). Before, a specialist
  wheel URL with a marker, an sdist URL and a local checkout were only a
  WARN or not reported. Forks and other repos do not FAIL; a URL that
  names nothing is a WARN with its text. A diamond `-r` include (A→B,
  A→C, B→D, C→D) reads D's lines once instead of failing "listed twice";
  a cycle is still a file in its own include stack. Duplicate lines whose
  markers can both hold (`python_version>='3.13'` and
  `sys_platform=='linux'`) are "listed twice"; disjoint markers stay one
  install (evaluated with `packaging.markers` over CPython/PyPy 3.8–3.16
  on linux/darwin/win32).

- The Tailwind standalone download (#140) removes its temp file on SIGTERM
  and SIGHUP too (docker stop, systemd, `timeout`), then still ends by that
  signal. Only a default handler is replaced, on the main thread.

- The Tailwind standalone download (#120) removes its temp file on every
  exit (Ctrl-C and `SystemExit` included, not only `OSError`); on Windows,
  an `os.replace` refused because a parallel build runs the binary
  succeeds when a verified file is already in place; musl is detected only
  from this machine's loader (`ld-musl-x86_64.so.1` / `ld-musl-aarch64.so.1`),
  not another arch's on a hybrid image. `docs/guides/TAILWIND.md`
  documents `UXCOMPOSE_TAILWIND` as the override when detection still
  picks the wrong asset.

- `ux_compose.components`' docstring, ADR 0004 §3 and the doctor teaching
  line describe the catalog as it is (import a component, or
  `uxcompose add` copies it to own) instead of the removed
  `ux_compose.kit` package (#134). A regression test keeps `src/` and
  `docs/adr/` free of `ux_compose.kit`.

- `doctor --prod`'s requirements scan (#129) reads three more cases the way
  pip does: a missing `-c`/`--constraint` file FAILs; lines pip installs as
  one distribution (different environment markers on both, or one pin
  with different extras) are not "listed twice"; a
  `github.com/bitplorer/ux-*` URL (VCS over https or ssh, archive,
  tarball, codeload) is named by its repo with or without `#egg`, so a
  bare specialist URL FAILs like a named pin; `name @ url;marker` (no
  space) splits as pip splits it; any other URL requirement with no name
  is a WARN naming it, and a wheel URL is named by its filename.

- The stdlib-shadow check (#136) counts every importable top-level file
  (`importlib.machinery.all_suffixes()`), so a sourceless root
  `secrets.pyc` or an extension `secrets.so` FAILs like `secrets.py`.
  `uxcompose doctor <subdir>` checks the app root's names (nearest
  directory with `app.py`, else the first directory above the regular
  packages) instead of the subdirectory's: `doctor routes` no longer flags
  `routes/email.py`.

- An app module named like a standard library module (`secrets.py`,
  `email/`, `types.py`, …) at the app root shadowed it for every library
  in the process: ux-dom's `import secrets` got the app's file and every
  library JS URL returned 404 (#131). `uxcompose doctor` (plain and
  `--prod`), `build` (all modes) and `serve dev` / `serve prod` now FAIL
  first with one line naming every top-level offender from
  `sys.stdlib_module_names`: "app module `secrets.py` shadows the Python
  standard library module `secrets`; rename it". Library:
  `ux_compose.doctor.stdlib_shadows`. The `--package` library-JS GET stays
  as the backstop.
- `build --package` / `--check` follow-ups from the #130 review (#131): a
  blocking import or sync ASGI startup FAILs in one line after 120 s, not
  a `TimeoutExpired` traceback; a planted `pyvenv.cfg` + `bin/python` no
  longer hides `routes/` (or `components/`, `assets/`, `deploy/`) from the
  bundle and `doctor`; a bundle holding files uxcompose did not write is
  refused naming them (`dist/demo holds .env, .venv/ …`), even when an
  earlier step failed, and `doctor` notes it; a copied file with more than
  one hardlink is refused; `--package` no longer also imports the source
  tree, so import side effects run once. `README.RUN.txt` no longer
  suggests a `./.venv` inside the output dir. `test_cli_package.py` stubs
  the smoke import except where it is the subject (60 s → 14 s).

- `doctor(paths)` skips, when it walks a directory, a bundle written by
  `uxcompose build --package` (its `MANIFEST.json` marker, file list and
  hashes all match the dir, whatever `--out` was), a venv (`pyvenv.cfg`
  and an interpreter), and `__pycache__/`, `.git/`,
  `node_modules/`, `.pytest_cache/`, `.mypy_cache/`
  (`ux_compose.doctor.is_skipped_dir`). A stray `pyvenv.cfg` or marker does not
  hide a dir. A bundle inside the app no longer
  reads as a second Document, so the next `uxcompose build` passes.

- `uxcompose serve dev` stops all of its processes on SIGTERM and SIGHUP,
  not only on Ctrl-C. Before, uvicorn re-raised SIGTERM after the origin
  shut down, the default handler killed the origin, and the Tailwind
  watcher and the ui and channel workers kept running with their ports.
  Each child now leads its own process group. On SIGINT, SIGTERM or SIGHUP
  the origin sends SIGTERM to each group, waits up to 3 s, then sends
  SIGKILL to what is left. The exit status is unchanged: Ctrl-C exits 0,
  and SIGTERM or SIGHUP end the origin by that signal. A channel respawn
  from `serve restart-channel` that races the stop is stopped too, or it
  does not start. A stop signal the parent ignores (SIGHUP under `nohup`)
  stays ignored. POSIX only; `serve dev` already needs `--fd`. SIGKILL to
  the origin still leaves its children running.
- The `serve dev` WebSocket proxy ends the pair when either side closes,
  and the other side gets the same close code and reason. Before, a ui
  reload's 1012 never reached the browser through origin, so the HMR
  clock did not fire. A closed tab also kept its upstream socket. An
  open HMR or Channel socket held the origin's shutdown forever.
  `tests/feature/test_hmr_browser_reload.py` (Chrome 155+) locks the
  save → morph path: the text changes with no navigation.
- create-app's `requirements.txt` resolves. It listed ux-compose at
  `24a182f` (which pins ux-dom `e8be99a`) and ux-dom `8422b9a` beside it,
  so `uv pip install -r` failed with conflicting URLs and `pip install -r`
  with ResolutionImpossible, the Dockerfile too. It now has one
  ux-compose line and no specialist lines; the specialists come with that
  commit's pins. The line is the running ux-compose: the git commit from
  `direct_url.json`, the `HEAD` of an editable checkout (with a note, and a `WARNING` when
  HEAD is on no remote branch), or a remote archive URL. Any other
  install (no `direct_url.json`, such as `PYTHONPATH=src` with a stale
  egg-info, or a local wheel) makes create-app exit 1 with
  `ComposeRefError` and write nothing; ux-compose is on no index. `COMPOSE_VCS_PIN`
  and the specialist `*_VCS_PIN` constants are gone.
  `test_pins_agree_in_all_four_places` reads the specialist pins from the
  `pyproject.toml` of the commit create-app pins. `apps/nook` and
  `apps/pulseboard` lose their `requirements.txt` (same conflict; the apps
  run from the repo on `pip install -e ".[dev]"`). CI resolves the
  scaffold's file with `uv pip compile`.
- The `uxcompose deploy` Dockerfile is two stages. `python:3.14` (has
  git) builds a venv from `requirements.txt`; `python:3.14-slim` copies the
  venv and the app. The one-stage slim image had no git, so the git-pinned
  ux-compose line failed with "Cannot find command 'git'".
- The standalone Tailwind CLI runs only after its SHA256 matches
  `TAILWIND_STANDALONE_SHA256` (v4.1.12, from the release's
  `sha256sums.txt`). A download that does not match is deleted and the build
  fails with `TailwindIntegrityError`. The cached binary is checked on
  every use and downloaded again when it does not match. Another
  `UXCOMPOSE_TAILWIND_VERSION` needs `UXCOMPOSE_TAILWIND_SHA256`; `latest`
  is refused. pytailwindcss counts only when its v4.1.12 binary matches;
  `python -m pytailwindcss` (which downloads `latest`) is no longer run.
- The npx last resort is removed: it never compiled `@import "tailwindcss"`
  and could not be verified. With no CLI (downloads off, a failed download,
  or a platform outside the digest table) `uxcompose build` fails with one
  error naming the platform and `UXCOMPOSE_TAILWIND`. `ensure_tailwind` is
  removed; `resolve_tailwind(ensure=True)` raises instead. A failed
  download names the URL, the requested version and the cause. Parallel
  cold-cache builds each download into their own temp file and
  `os.replace` a verified binary into the cache. musl Linux gets the
  upstream `-musl` assets. `TAILWINDCSS` is no longer read
  (`UXCOMPOSE_TAILWIND` is the one knob), and an unusable
  `UXCOMPOSE_TAILWIND` is an error.
- A secret config that attach would refuse (missing outside dev, under 16
  characters, the published dev secret, or `REDIS_URL` without one) gets
  one line, not a traceback: `Channel secret refused: <reason>`. `build`
  adds "for a local build, set DEBUG=1 or set UX_CHANNEL_SECRET" only when
  dev mode would be accepted; `doctor --prod` adds "set UX_CHANNEL_SECRET
  on the host" and never suggests DEBUG=1.
  `uxcompose build` exits 1 and `uxcompose serve prod` exits 2.
  `ux_compose.doctor.secret_readiness` calls ux-behavior's
  `attach_secret_problem` (pin `f12321f`, #22), the check `attach()` runs,
  so no rule is copied here.
  `serve dev` gives its ui and channel workers `DEBUG=1` and one secret per
  session (minted when the env has none, never written or printed), so it
  serves `/` without `DEBUG` set. Scaffold `settings.py` and the apps read
  `DEBUG` with ux-behavior's `debug_requests_dev()`: unset is prod, as it is
  for Channel attach. `uxcompose deploy` declares `UX_CHANNEL_SECRET` for
  every target without a value; render.yaml uses `generateValue: true` and
  drops `DEBUG=false`. Outside dev a missing secret still fails boot (#114).
  ux-behavior pin `938832d` (#21, public `DEBUG_TRUTHY` /
  `debug_requests_dev`).

- `uxcompose serve prod` imports `app:asgi` from the current directory
  without `PYTHONPATH=.`. It passes the cwd as uvicorn's `app_dir`, the
  same default the `uvicorn` CLI uses. Before, the installed console script
  failed with `Could not import module "app"`.
- Same-name `build()` calls import one package at a time, pinned to that
  directory, so one app cannot serve another app's helper. A second thread
  that waits too long gets `BuildLockTimeout` naming the package instead of
  blocking on the import lock.
- A folder's route module stays in `sys.modules` after `build()`, so
  `import` returns the served module and `typing.get_type_hints` can read
  it. The file runs again only when its bytes change. A different directory
  with the same package name is what replaces it. If another thread is
  still importing that name, `build()` waits for the import to release,
  bounded by the same timeout as the build lock, then loads this folder.
  The package-name lock is not held during that wait. Holding it
  deadlocks when that import calls `build()` for the same name, so the
  lock is released and taken again. If the importer is blocked on the
  lock, or the folder is still the other one after that `build()`,
  `build()` raises `PackageImportConflict` and names both folders. It
  also raises `PackageImportConflict` when a module this folder also has
  is still the other folder's copy. If that wait runs out, `build()`
  raises `BuildLockTimeout` and does not serve the other folder. Main
  silently served that other folder's code. This is a security fix.
- The import pin does not make an off-path package importable. When
  that name is not on `sys.path`, `build()` raises `ModuleNotFoundError`,
  the same as an ordinary import.
- Known limitation: a shared `sys.modules['myapp']` means a thread that
  isn't building can see the building folder's helpers. Its `__path__`
  points at the folder being built, so the meta_path finder isn't involved.
- Helper packages stay imported. `models/__init__.py` is not dropped after
  `build()`, so `typing.get_type_hints` can still see its names and a later
  import is the module the route captured.
- `UX_COMPOSE_BUILD_LOCK_TIMEOUT` and `build(lock_timeout=...)` are new
  in this release. `build()`, `App.mount`, and `DirectoryRoutes.discover`
  share one parser. Unset or blank is 60 seconds. `0` tries once and
  raises `BuildLockTimeout` with no wait. `none` and `inf`, any case,
  wait until the other import ends (`infinite` is `inf`). `abc`, `-1`,
  and `nan` raise `ValueError` naming `UX_COMPOSE_BUILD_LOCK_TIMEOUT`
  (`-1` does not wait forever). `BuildLockTimeout` names the package
  and the setting.
- Security: two folders with the same package name keep their own
  component HTML. While one folder is building, the other folder's
  `main.py` calling `build()` does not make the in-progress build serve
  that other folder's HTML. The in-progress build raises
  `PackageImportConflict` and reports its own folder. Main served the
  other folder's component.
- `build()` does not pop a package out of `sys.modules` while another
  thread is importing a child of that package, so that import does not
  raise `KeyError`.
- `make nook` builds `/css/output.css` before it serves; it was a 404 on a
  clean checkout (#139). `apps/nook/README.md` gives the build command for
  the other ways to run it.
- `make nook` and `make pulseboard` start in a fresh shell: they default to
  `DEBUG=1` and listen on 127.0.0.1 only. They exited with "attach() requires
  UX_CHANNEL_SECRET". `make nook DEBUG=0` is production mode and still refuses
  to start without a secret.
- Nook's production CSP lists Google Fonts, as Pulseboard's does; browsers
  blocked its stylesheet and fonts.

### Changed

- **Breaking (kit state):** a visitor's own kit data is per-visitor
  `MorphState` (the session plane) instead of `RefState`, so it shows on
  that visitor's page load and survives a reload, `restart-channel` and
  several workers: chat, autosave and tags-input drafts; action-sheet
  pick; tags, chips, wishlist, compare-tray, choice-group extras,
  multi-select, datatable and table selections (and the table's
  archived skus, `gone`); colour hex, date ISO, inline-edit and limited-note
  text; reorder-list order; form-layout values; questionnaire answers;
  wizard name and piece; checkout-flow name; login email and name;
  search-bar, filter-bar, combobox, command and typeahead query; avatar
  name; shop-view selected piece; optimistic-list lines (sku labels,
  capped at 99); attachment, file-drop and file-upload
  names; undo-snack items and the removed sku; spinbutton, slider and
  slider-field value (`{id}.value`: keep a subclass `id` free of
  Channel's risky segments such as `cart`, `order`, `price`). App
  examples: pulseboard watchlist ids and horizon slider. Errors, notices,
  dialog copy and search hits stay `RefState`. Lists come back from the
  JSON stores (sqlite, Redis) as lists, so kit code reads any sequence.
- Table stores only the archived skus (`gone`, bounded by `ROWS`); rows
  and prices are always painted from `ROWS`, so no price enters the
  session store and a host's price change shows. `items` and `cleared`
  are gone.
- Coupon no longer stores the discount: it is derived from the code
  (`off` is gone). A reloaded page showed "Held · 0 off." before.
- NotifyCenter stores `seen` (bool) instead of the `unread` count; the
  badge is derived from the items.
- The atelier and pulse carts store one sku per piece (`lines` is
  `MorphState`; counts are derived; prices stay in the catalog) and hold
  at most `MAX_ITEMS` (99) pieces. No number is kept in session under the
  risky `cart` key. The taught Cart (`examples/cart.py`,
  `examples/cart_document.py`, the Cart in docs/guides/UI.md) follows the
  same pattern: its `count = MorphState(0)` under id `cart` was refused
  (500, `QuantityError`) once Channel was attached. `examples/cart.py`'s
  button now names `cart.add` (it painted `add`, an unknown action live).
- Docs: the encoding rule (docs/guides/UI.md, examples/README.md,
  examples/fields.py) says what Channel refuses: a bare number or numeric
  string under a risky key, and a `Quantity` under any key.

- Pins ux-behavior @ `c18971c` (#24, #25; `REF_SHARED` is info): once Channel is attached, `RefState`
  is per visitor (the verified Cap subject), in process, starting from a
  deep copy of the seed. An action's repaint paints that visitor's value,
  so one visitor's Login email, search query, tags or draft is on no other
  visitor's page or repaint. A `RefState` write with no subject raises
  `AuthorityError` (the client sees `unauthorized`).
- Known gap: a page GET (a full reload) paints the RefState seed, not the
  visitor's own value, until that visitor's next action repaints it. Seen
  on NotifyCenter `unread`, TagsInput, Wishlist, CompareTray, Chips, Login's
  email and errors, and the example carts. A public reading-subject hook in
  ux-channel and ux-behavior will fix it; until then a per-visitor value
  that must survive a reload belongs on session `MorphState`.
- Kit and demo world state is `RefState(..., shared=True)`, one value for
  every visitor: StockBadge `qty`, KpiStrip `bag`/`held`/`placed`, Presence
  `peers`, ActivityFeed and Feed `items`, Comments `lines`/`_seq`, Chat
  `lines`, Kanban columns, Shelf `items`, Stats `items`, and pulseboard's
  progress `value`, feed `items`, deal columns and `peers`. A visitor's own
  input and selection stay per visitor (Chat `draft`, NotifyCenter `items`
  and `unread`, pulseboard slider and watchlist).
- Shared rows are bounded and neutral. Chat and Comments store the author
  `Guest` (not `You`) and clip a post to 500 characters (`MAX_TEXT`);
  Chat, Comments, Feed and ActivityFeed keep the last 100 rows
  (`MAX_ROWS`).
- Comments: "Hide last" is painted, and `moderate` runs, only when the new
  `can_moderate()` hook returns True (False by default); otherwise it is
  refused and the shared thread is unchanged.
- StockBadge `band` is derived from the shared `qty` in render (a
  read-only property), so every visitor's band matches the number.
  ActivityFeed `has_more` and `cursor` are read-only properties derived
  from the shared log. KpiStrip's "In bag" reads "In carts" (a store
  total). StockBadge `sell`/`restock` and KpiStrip `kpi.reset` /
  `kpi.tick_up` stay open in the demo; a host gates them.
- Login `submit` authenticates with the posted password and keeps nothing.
  `Otp.verify` and `OtpGate.verify` check the posted code only; OtpGate's
  form posts to `verify` and "Fill 2468" became "Verify 2468".
  PasswordField's eight-bullet lede reads a per-visitor `has_secret`
  MorphState flag.
- `ux-bridge.js` is opt-in. It runs any method a `bridge.call` op names on a
  bridged widget, so pages without bridges no longer load it. ux-dom pin
  `2b7c851` → `23dcbe1` (ux-dom#141: `ux_dom.Channel` defaults to
  `bridge=False`) in `pyproject.toml`, `Makefile` and `test_hard_deps.py`; a
  page that mounts bridges opts in with `Channel.optional(bridge=True)` in
  `document.py`. The Document owns script injection, so `build()` has no
  bridge flag. `live_client_script_tags`, `LiveClientMiddleware` and
  `attach_live_client` default to `bridge=False` and take `bridge=True`.
- ux-dom pin `d87a21b` → `2b7c851` (ux-dom main: ux-dom#140 removed its
  HTMX runtime, routes and middleware; `hx-*` attributes still render) in
  `pyproject.toml`, `Makefile` and `test_hard_deps.py`. HTMX moved into
  `ux_compose.htmx`: `Htmx` (htmx.org 2.0.4, optional idiomorph 0.7.4 and
  htmx-ext-sse 2.2.3, each pinned with a sha384 SRI hash), `HtmxDetails`,
  `HtmxMiddleware`, `HtmxRoutes` and `is_partial`. `build(use_htmx=True)`
  now answers an `HX-Request` page GET that is not a history restore with
  the fragment, and its HTML page responses send `Vary: HX-Request`. Import `Htmx` from `ux_compose.htmx`, not `ux_dom`.

- ux-dom pin `6ac2e5e` → `d87a21b` (ux-dom main: ux-dom#123 public
  `ux_dom.response.sanitize_html` / `sanitize_html_stream` /
  `HtmlStreamOverflow`, and ux-dom#44, whose `ux-valio` dependency
  resolves from its pinned commit) in `pyproject.toml`, `Makefile` and
  `test_hard_deps.py`; create-app's `requirements.txt` follows through the
  ux-compose commit it pins.
- ux-dom pin `8422b9a` → `6ac2e5e` (ux-dom main, 21 commits) in
  `pyproject.toml`, `Makefile` and `test_hard_deps.py`; create-app's
  `requirements.txt` follows through the ux-compose commit it pins. No
  compose code changed: none of the ux-dom removals in that range
  (ux-dom's product-build and bundle CLI, whose product path is
  `uxcompose build`; doctor rows, `escape=`, `xhtml`, CLI aliases, `ux_dom.htmx.Htmx` → `HtmxRoutes`, `map_parallel`, `filter`,
  py2 aliases) is used by compose; `ux_dom.Htmx` (the control) stays.
  Rendered app pages differ only in whitespace from ux-dom's
  pretty-render fixes (inline elements and short text stay on one line).
- ux-dom pin `0440ccb` → `8422b9a` (ux-dom main) in `pyproject.toml`,
  `Makefile`, `scaffold.py` (`DOM_VCS_PIN`, so create-app's
  `requirements.txt`), `apps/nook` and `apps/pulseboard`. No compose code
  changed: every ux-dom import compose uses works at that commit.
  `test_pins_agree_in_all_four_places` fails when `pyproject.toml`,
  `Makefile`, `scaffold.py` and `test_hard_deps.py` disagree on any
  specialist SHA.
- `component.py`, `dom.py` and `routing/core.py` import `Component`,
  `dom_tag` and `raw` from ux-dom's public `ux_dom.dom`, not the private
  `ux_dom.dom.src.*` modules. `tests/regression/test_no_tombstones.py`
  fails on any `ux_dom.*.src` or underscore-module import of a specialist
  from `src/`.

### Removed

- **Breaking:** kit secrets are no longer state. Removed public attributes:
  `Login.password`, `Otp.code`, `OtpGate.digits`, `PasswordField.secret`.
  Removed route: the `otpgate.type` action, with OtpGate's `.otp-face`
  digit face. A host or subclass that read `inst.password`, `inst.code`,
  `inst.digits` or `inst.secret` takes the value from the action argument
  instead. StockBadge `band` and ActivityFeed `cursor`/`has_more` are no
  longer `MorphState` fields (read-only, derived).
- The `host="batteries"` / `"directory_router"` tombstone
  (`ProductBatteriesRejected`, `_BATTERIES_TEACH`) in `routing/host.py`
  and `surfaces_host.py`. Every host name other than `auto` | `fastapi` |
  `asgi` gets the one `ValueError("unknown host … use auto|fastapi|asgi")`.
- Doctor's teaching scanners for names that never shipped:
  `scan_leftover_aliases` (`_LEFTOVER_TOKENS`: `host="batteries"`,
  `DirectoryRouter`, `serve="webassets"`, `routing.adapters`,
  `host="starlette"`) and `scan_kit_product_imports`
  (`from ux_compose.kit import`, which is an `ImportError` anyway). The law
  scans and `scan_render_chrome` are unchanged.
- The `UXDOM_TAILWIND*` / `UXDOM_CACHE` tombstone (`LEGACY_ENV`,
  `LegacyTailwindEnvError`, `_reject_legacy_env`, the CLI's
  `_legacy_env_guard`). Only `UXCOMPOSE_*` is read; a `UXDOM_*` variable
  is ignored like any other unknown variable. `UXDOM_TAILWIND_DOWNLOAD=0`
  no longer blocks the download: use `UXCOMPOSE_TAILWIND_DOWNLOAD=0`.
  Every download is SHA256-verified before it runs (UC5).
- `wire.boot.attach_channel(..., **_ignored)`: an unknown keyword (a typo
  such as `use_channel(asgi=...)`) is a `TypeError` instead of being
  swallowed.
- Kit synonyms: `Drawer` (`Drawer = Sheet`, `components/drawer.py`, the
  `drawer` catalog entry, `OverlayEdge` `kind="drawer"`) and the
  `treeview` → `tree` alias in `uxcompose add`. Use `Sheet` /
  `uxcompose add sheet` and `uxcompose add tree`. `examples/presence.py`
  and `examples/catalog.py` use `Sheet`.
- Tombstone prose for names that never shipped: argv `create`,
  `development` / `production` / `restart_channel` and
  `start_css_watcher=` in `cli/__init__.py`, `cli/serve.py`,
  `cli/serve_dev.py`, `AGENTS.md`, `START_HERE.md`, `docs/OWNERSHIP.md`,
  `docs/guides/CLI.md`, `docs/guides/serve-hmr-tunnel.md` and
  `docs/internals/hmr.md` (its "Dead names" list). `docs/ARCHITECTURE.md`
  "Leftovers that expire by teaching" becomes "Doctor residual"
  (`scan_render_chrome`) plus "Design rules (do not recreate)". ADR 0004
  point 4 ("leftovers expire by teaching") is amended to "removed names are
  gone", and ADR 0005's dead-names list drops the same names. Unknown
  verbs and serve modes already get the one generic error; the tests that
  pinned the prose now assert the names are absent.

## 0.2.0 — remove deprecations and bloat cleanup

ux-compose and its ux-* specialists are not on PyPI, so these are removed
outright, with no shims. Call sites, docs and tests are updated.

### Removed — bloat cleanup (no shims)

- Empty extras `[dom]`, `[behavior]`, `[motion]`, `[channel]`, `[full]`.
  They installed nothing. Use `pip install -e .` (or `.[serve]` / `.[dev]`).
- `Component.dirty_fields()` / `Component.clear_dirty()`: a best-effort
  half-feature that read an attribute nothing set. Use `ux_compose.author.mark_dirty`.
- `ProbeResult.summary_lines()` (no callers) and the ignored
  `requested_level=` argument of `ProbeResult.incomplete_stack_messages()`.
- The ignored `channel_scripts=` argument of
  `ux_compose.wire.boot.attach_document_runtimes()`.
- `SurfaceBundle.action_names()` (no callers), the ignored
  `route_file_name` argument of `surfaces._file_url`, and the dead
  `cli.copy_component._wire_css_import` helper.
- 368 unused imports / locals across `src/` (mostly the ported
  `ux_compose.components` modules, which carried the example modules'
  full import lists).

### Changed — examples dedupe (components/ is canonical)

- `src/ux_compose/components/` is the single source of every component class.
  `examples/*.py` are thin usage demos that import from `ux_compose.components`.
  70 duplicated classes were removed from `examples/` (54 byte-identical ports,
  16 older clashing designs and the example `Drawer`).
- The 16 clashes resolve to the kit class. No example copy carried a fix for the
  kit class, so nothing was merged back. Demo behaviours that only the old copies
  had are gone: the quantity `Stepper` (`stepper.inc`/`dec`), the booking
  `Calendar` (`calendar.book`, Cap `bookings.create`), the counting `Badge`
  (`badge.inc`), `Popover.pin_to`, `Timeline.filter`, `Rating.set`,
  `Combobox.type`, `Carousel.go` and the example `Drawer.open_drawer`.
  Use the kit verbs.
- Atelier Studio refuses `stepper.finish` without a Cap (was `calendar.book`).

### Added — bloat cleanup

- `tests/unit/test_bloat_cleanup.py` keeps the removals gone and gates
  `src/`, `tests/`, `apps/` and `examples/` on ruff pyflakes (`--select F`).
- `tests/unit/test_fastapi_none_tree.py`: a render returning `None` yields an
  empty-body ux-dom `HTMLResponse`.
- `tests/unit/test_examples_import_components.py`: fails if `examples/`
  redefines a component class, or if a catalogued demo class does not come
  from `ux_compose.components`.

### Added

- ``tests/unit/test_version_gate.py`` (ux-dom pattern): the version is read
  from ``pyproject.toml``. A fixed list of files must state only that version
  (with required forms for the README row, ``__version__``, the
  ``SECURITY.md`` supported row and this heading). A repo-wide scan fails on
  any "ux-compose X.Y" brand line naming another version. ``pyproject.toml``
  is the source of the version and is not in the file list, because its
  ``cek-host`` / ``cek-surface`` ``>=0.2.0`` floors would break the next bump.
  ``CHANGELOG.md``, ``CRITIC.md`` (the 0.1.0 critic pass), ``docs/plans`` and
  ``docs/adr`` are history. ``SECURITY.md`` now lists 0.2.x as supported.

### Changed (breaking) — fail closed by default

- ``morph_play(target, plan, *, component)``: ``component`` is required. The
  deprecated no-component path (an empty patch that cleared the node, with a
  DeprecationWarning) is removed. An explicit ``component=None`` raises
  ``TypeError`` too.
- ``examples/form_validation.py``, ``list_stagger.py``, ``page_transition.py``
  and ``optimistic_list.py`` (back-compat aliases) are removed. Use
  ``examples/forms.py``, ``lists.py`` and ``navigation.py``.
- Tailwind: the ``UXDOM_TAILWIND`` / ``UXDOM_TAILWIND_DOWNLOAD`` /
  ``UXDOM_TAILWIND_VERSION`` / ``UXDOM_CACHE`` aliases and the leftover
  ``$XDG_CACHE_HOME/ux-dom/`` binary lookup are removed (use ``UXCOMPOSE_*``).
  The ``UXDOM_TAILWIND_OWNED`` env write is dropped too: no ux-dom,
  ux-behavior, ux-channel or ux-motion code reads it.
  **Fail closed:** if any removed variable is still set, ``resolve_tailwind``
  and ``cache_dir`` raise ``LegacyTailwindEnvError`` and name the
  ``UXCOMPOSE_*`` replacement. Silently ignoring it would fail open: for
  example, ``UXDOM_TAILWIND_DOWNLOAD=0`` forbade network downloads, and
  dropping it would let the tool download and execute a binary.
- ``examples/live_caps.py`` ``place_minted`` is gated with ``orders.place``,
  the same as ``place`` and the component copy.

- **Pins:** ux-compose needs ux-behavior **0.4.0** (no Channel-attach
  cap bypass, single-use continuations, per-context ``trust()``), pinned at
  the bitplorer/ux-behavior#17 merge commit ``2ae5c3d`` on ``main``; and
  ux-dom **0.2.0**, pinned at ``0440ccb`` on ``main`` (escapes ``'`` as
  ``&#39;`` in text and attributes; asserts compare ``html.unescape``d
  output). Pins move in lockstep across ``pyproject.toml``, ``Makefile``,
  ``scaffold.py`` and ``apps/*/requirements.txt``.

- ``App(...)`` / ``App.boot(...)`` now default to ``strict_caps=True``
  (best-practice default; matches ux-behavior). A capped ``@action`` dispatched
  with no authority raises ``AuthorityError`` instead of running. ``build()``
  boots strict too. Opt out only for an unchecked sandbox:
  ``App.boot(name, strict_caps=False)``. Public actions (``caps=()``) are
  unaffected; examples and docs no longer pass ``strict_caps=False``.
- ``LiveOrder.place_minted`` now needs ``orders.place`` (same Cap as
  ``place``); it was an ungated copy of ``place``.
- ``Login.logout`` now needs ``auth.logout`` (same as ``UserMenu.sign_out`` /
  ``Command.sign_out``).
  **Breaks:** on a Level-1 page with no Channel, the Login "Log out" button is
  now refused (``AuthorityError``). Migrate one of three ways: (a) attach the
  Channel (``app.use_channel()`` / ``build(live="auto")``) so ``control()``
  mints the Cap; (b) call it from trusted host code with ``app.trust()``,
  or after a verified Cap with ``dispatch_verified``; (c) in your own copy
  (``uxcompose add login``) set ``@action(caps=())`` on ``logout`` if sign-out
  is purely local in your app.
- Gated (server state / user content): ``StockBadge.sell`` / ``restock`` →
  ``stock.adjust``; ``SignupForm.submit`` → ``account.create``;
  ``Comments.post`` → ``comments.post``; ``Chat.send`` → ``chat.send``. Same
  in the teaching copies under ``examples/``; Atelier Studio routes them via
  its ``MINT`` set. Same migration as above.
- ``build(..., strict_caps=True)``: new keyword, default fail-closed.
- Scaffold ``hello.pulse`` cap renamed ``pulse`` → ``pulse.refresh``
  (``namespace.verb``).
- Cap-policy test: the namespace allow-list is replaced by a cap-shape check
  plus a runtime fail-closed check; Cap names are labels, not policy.

### Removed

- ``ux_compose.kit`` package (re-export shim, ``kit.catalog``, ``kit.copy``)
  and the 79 stale widget copies left under ``src/ux_compose/kit/``. Import
  from ``ux_compose.components``, ``ux_compose.cli.registry`` and
  ``ux_compose.cli.copy_component``.
- ``ux_compose.kit_construct`` (``apply_slots`` / ``kit_shell``). Use
  ``ux_compose.arrange.arrange_slots`` / ``wrap_in_card``. All components and
  ``apps/pulseboard`` now import ``ux_compose.arrange`` directly.
- ``ux_compose.routing.DirectoryRouterError`` alias. Use ``DirectoryRoutesError``.
- ``include_directory_router=`` on ``App.mount`` / ``mount_surfaces``. Use ``bind_pages=``.
- ``uxcompose add`` no longer rewrites ``ux_compose.kit`` imports.


### Added

- L5 httpx locks on existing Pulse rooms (home / lab / shop /
  settings + ``/ux-channel/action``) in
  ``tests/integration/test_pulse_feature_matrix.py``. No new Pulse
  room or MATRIX.md teaching surface. Cap / ``Channel.boot`` /
  ``mount_channel`` KEEP. Walker escape KEEP.

### Changed

- Depend on `cek-host>=0.2.0` and `cek-surface>=0.2.0`, and pin
  ux-channel @ `f1a93fcf298c97a59fa6538697731e19aac8586d`.
  Versions before 0.2.0 teach `cek_host.legal`. Do not pin them.
  `0.1.0`, `0.1.2`, and `0.1.3` are yanked. An exact pin still installs them.
  Makefile / scaffold / nook /
  pulseboard lockstep. Cut C floor ``985e58a`` stays.
- Pin ux-channel @ `9e43bb4e1da5ea2a1aadfeee1c99b59d1ced67a9` and
  cek-host / cek-surface @ cek-python `0626a10b36535942f9687dbe2eb298742263a780`.
  A clean install of channel `a6ab159` plus PyPI `cek-host` 0.1.3
  still speaks `legal` / `to_s` and does not consume a once-Cap before
  side-effects. The pin is the catalog Host (CORE 08, 11, 14, 26).
  Makefile / scaffold / nook / pulseboard lockstep. Cut C floor
  ``985e58a`` stays. Cap door ``Channel.boot`` unchanged.
- Pin ux-dom @ `cdb0dd1486e58746c51e98aa51f5fd4d26841196`
  (ux-dom [#22](https://github.com/bitplorer/ux-dom/pull/22)). A clean
  install of `2e894cd` has no `style-src-attr`. Dev CSP now emits
  `style-src-attr 'unsafe-inline'` so element `style=""` is not blocked
  by the style-src nonce. Makefile / scaffold / nook / pulseboard
  lockstep. Cap door ``Channel.boot`` unchanged.
- Pin lockstep to Python ≥3.14 tips: ux-channel @
  `a6ab1594959b287b4754afe09d8aced5504edd8f` (channel
  [#39](https://github.com/bitplorer/ux-channel/pull/39)), ux-behavior @
  `7d46979f59f284bc2d6d961ed372ec849e851dfc` (behavior
  [#12](https://github.com/bitplorer/ux-behavior/pull/12)), ux-motion @
  `bbe7d73466a6c1eccb47e711568c80ce3b4d5487` (motion
  [#8](https://github.com/bitplorer/ux-motion/pull/8)). Makefile /
  scaffold / nook lockstep. ux-dom stays `2e894cd` (docs-only tip
  KEEP). ``COMPOSE_VCS_PIN`` / #56 chicken-egg lag stays. Cap door
  ``Channel.boot`` unchanged. HOLD compose #30. Valio out of scope.
- Pin ux-dom @ `2e894cd7bca66e1da6c2f9d42b2d1a8bb937c92c`
  (ux-dom Soft extract-by-id [#20](https://github.com/bitplorer/ux-dom/pull/20)
  / plan [#19](https://github.com/bitplorer/ux-dom/pull/19); compose
  [#80](https://github.com/bitplorer/ux-compose/pull/80) C2 owner gap
  closed on tip). Makefile / scaffold / nook lockstep. Cap door
  ``Channel.boot`` unchanged. Soft USE of ``extract_by_id`` is a
  separate PR.
- Pin ux-channel @ `d0412c62b5180f69e76d16c913809f6c34dee269`
  (channel Soft 3 kit leftover-teach + Soft 4 ``render/response.py``
  prefers ux-dom). Makefile / scaffold / nook lockstep. Cut C floor
  ``985e58a`` stays. Cap door ``Channel.boot`` unchanged. No Soft
  relaunch.
- scaffold/nook: ``COMPOSE_VCS_PIN`` tracks main tip ``24a182f`` so cold
  ``pip -r`` installs pin-aligned compose (includes channel Soft 1+2 #78;
  same #56/#75 honesty).
- Pin ux-channel @ `ae5a675991db5c168d0b6df018e929d808c7511f`
  (channel Soft 1 HTML→ux-dom + Soft 2 create-app lab honesty).
  Makefile / scaffold / nook lockstep. Cut C floor ``985e58a`` stays.
  Soft 3 kit teaching and Soft 4 ``render/response.py`` are not this PR.
- Pin ux-channel @ `985e58aee76ca683774c4d4d58ab30a1d3b6efee`
  (channel Cut C: empty Content-Type on HTTP ``/action`` is
  ``bad_request``). Makefile / scaffold / nook lockstep. Compose does
  not POST without a declared type. Plan: #73.
- scaffold/nook: ``COMPOSE_VCS_PIN`` tracks main tip ``957f81f`` so cold
  ``pip -r`` installs pin-aligned compose (includes channel Cut C #74;
  same #56 residual). Plan: #73.

### Fixed

- Soft USE: ``helpers._fragment_for_target`` prefers
  ``ux_dom.response.serialize.extract_by_id`` when importable
  (ux-dom [#20](https://github.com/bitplorer/ux-dom/pull/20) /
  plan [#19](https://github.com/bitplorer/ux-dom/pull/19); compose
  [#80](https://github.com/bitplorer/ux-compose/pull/80) C2). Homemade
  walker KEEP as escape if absent. No ``fragment.py``. Cap door
  ``Channel.boot`` / ``mount_channel`` KEEP. Leftover teaching + locks
  in the same commit. Pin lockstep landed
  [#82](https://github.com/bitplorer/ux-compose/pull/82).
- Cut B leftover teaching: homemade ``helpers.py`` fragment walker
  (``_fragment_for_target``) stays until ux-dom owns extract. Serialize
  remains ``to_html_bytes``. No ``fragment.py``. Same-commit source locks.
  Kit Cut 2 stretch skipped — no evidenced leftover dual door / shadow
  export in kit vs channel ``15cb1ed`` / compose locks.

### Changed

- Pin ux-channel @ `15cb1ed9dd03dbee8826823a7ab46efd4f215b5c`
  (channel Cuts 1–2: CLI script honesty, ``ops/`` ``enhance/`` mapped,
  region CLI → scaffold). Makefile / scaffold / nook lockstep. Cap /
  Isolation / store doors from #69 stay (``Channel.boot``, Redis wins,
  wire/ frozen imports).

### Fixed

- Cut 4 encyclopedia honesty after Cut 3 dual-door locks: START_HERE /
  AGENTS / OWNERSHIP / CLI / ADRs / package docs name leftover
  ``start_css_watcher=``, serve argv synonyms, ghost ``cli/`` /
  ``serve/`` / ``services/``, Cap door ``Channel.boot``, and channel pin
  ``15cb1ed``. ADR 0004 attach fail-loud. CONTRIBUTING pulse serve needs
  a mode. Compose has no FEATURES.md / ONTOLOGY.md — ARCHITECTURE +
  OWNERSHIP are the encyclopedia.

- Cut 3 leftover dual doors: ``cli.py`` is argv only. ``serve_dev.py``
  starts sibling Tailwind ``--watch`` and tunnel (clock body). Leftover
  ``start_css_watcher=`` hook is gone.
- Serve argv synonyms ``development`` / ``production`` / ``restart_channel``
  fail closed (frozen names: ``dev`` / ``prod`` / ``restart-channel``).
- Console script ``uxcompose = ux_compose.cli:main`` is import-resolve
  locked. On-disk packages (``dx`` ``kit`` ``routing`` ``wire``) stay on
  the concern table — no ghost dirs, no ``cli/`` / ``serve/`` /
  ``services/``. Channel ``ops/`` / ``enhance/`` are not compose doors.

### Changed

- Pin ux-channel @ `b0cc17d87348fa65578f41e95879b35c43b0ecfa`
  (channel #27: ``from_config`` applies the Cap adapter; health
  ``formats`` vs ``codecs``). Makefile / scaffold / nook lockstep.

### Fixed

- Cap door honesty after channel #27: ``Channel.boot`` is the compose
  door (same machine as ``ActionRegistry.from_config``). ``attach_cek``
  still calls ``apply_host_adapter`` (idempotent). Do not assume classic
  ``CapService`` when ``cek=require``. wire/ stays on frozen imports
  (``Channel``, ``ChannelConfig``, ``apply_host_adapter``, ``Intent``).
- serve-dev / doctor do not set ``UXCOMPOSE_STATE_STORE`` and
  ``REDIS_URL`` as if both were the session. Channel prefers Redis;
  ``prepare_shared_state`` skips the sqlite env when Redis is set.
  ``scan_store_precedence`` fails closed if both remain.
- Product host spec notes Channel ``/ux-channel/health`` ``formats``
  (HTTP today) vs ``codecs`` (library), matching the Rust peer.
  Clock A ``/health`` is still ``dict`` JSON.
- Public ``__all__`` lock now covers host / surface / motion names
  (``WebAssets``, ``Directory*``, ``Surface*``, ``DoctorResult``,
  ``scene`` / ``fade`` / ``rise`` / ``slide``) (LOCK-1).
- Concern table names delivery files that already exist: ``tunnel.py``,
  ``deploy.py``, ``serve_restart.py``, ``author.py``, ``progressive.py``,
  ``dom.py``, ``attach_notes.py``. Still no ``docs/MODULE_MAP.md`` (MAP-2).
- Cold-import isolation test no longer asserts ``or True``. ``__init__.py``
  is AST + text locked against ``wire`` / ``ux_channel`` imports (ISO-2).
- ``AGENTS.md`` public-name paragraph matches ``__all__`` in three bands.
  Kit is ``uxcompose add``, not a product import path (DOC-4).
- ``CRITIC.md`` names four product apps (``atelier_shop``,
  ``atelier_studio``, ``nook``, ``pulse``). Walker residual stays (CRIT-2).

### Changed

- Folder law locked in ``docs/ARCHITECTURE.md`` / ``AGENTS.md``: ``kit/``
  is the ownable-copy prefix, ``kit_construct.py`` stays next to
  ``Component``, CLI verbs stay as library modules not a ``cli/`` package.
  Do not add ``cli/`` or ``kit/kit_construct.py``.
- serve-dev shared session store is Channel's ``FileStateStore``
  (JSON sqlite). ``serve_state.py`` is lifecycle only: env, path,
  prepare / clear / drop (ADR 0006). Isolation unchanged (``wire/``
  remains the only ``ux_channel`` door). ``Channel.boot`` honors
  ``UXCOMPOSE_STATE_STORE``; compose no longer duck-assigns
  ``channel.state``. Doctor ``scan_store_clone`` fails closed if a
  store class reappears in this tree.
- Pin ux-channel @ `d0fe7169e687d2935f8b74d40b990b1ee63ef3d4`
  (FileStateStore). Makefile / scaffold / nook lockstep with pyproject.

### Fixed

- Leftover table in ``docs/ARCHITECTURE.md`` splits doctor-scanned
  tokens from agent-only locks (cli/ package, kit_construct placement,
  argv ``create``, MODULE_MAP). Doctor is not credited for names it
  does not scan (LEFTOVER-split).
- ``build()`` catalog scan (``App.mount`` / ``scan_surfaces``) and HTTP
  path law (``DirectoryRoutes.discover``) are two walkers. ADR 0004 no
  longer claims one filesystem implementation (SURF-1-claim). Both
  walks stay. Product door is still ``build()``.
- Command palette no longer imports OverlayChrome. Local ``{id}-scrim`` /
  ``{id}-panel`` / ``{id}-dismiss`` and ``click keydown.escape`` (KIT-1).
  Dialog / Sheet / ActionSheet / AlertDialog stay on the primitive.
- ``insert_live_client`` leaves HTML fragments unwrapped. No synthesized
  ``<!DOCTYPE html>`` shell (HMR-shell). Complete documents still get
  Channel scripts before ``</body>``.
- Sibling Tailwind ``--watch`` spawn lives in ``tailwind.py``
  (``start_tailwind_watch``). ``cli.py`` dispatches; ``hmr.py`` still
  does not ``Popen`` (CSS-spawn).
- ``helpers._live_channel`` swallows ``ImportError`` only. Other errors
  fail loud so live ``control()`` cannot emit no-cap dual attrs (SWALLOW-1).
- ``ChannelConfig(secret=)`` and ``Channel.boot`` in ``wire/boot.py`` fail
  closed (no silent ``cfg=None`` / ``ch=None``). ``App.use_channel`` stamps
  L2 only when a Channel instance exists (SWALLOW-boot).
- Brand tables no longer claim PyPI. Install is git clone +
  ``pip install -e ".[serve]"`` (PYPI-1).
- ``App.mount`` is taught as a page-unit scan step, not a second
  product path. The method stays (DOOR-1).
- ``CRITIC.md`` thin-root row names the homemade fragment walker
  residual. Walker stays (CRIT-1).
- ``docs/ARCHITECTURE.md`` holds the concern→file table. Do not add
  ``docs/MODULE_MAP.md`` (MAP-1).
- Deleted ``routing/adapters/`` shims. Import ``routing.asgi`` /
  ``routing.fastapi``. Doctor leftover-teaches the old path (SHIM-1).
- CLI argv ``create`` is gone. Frozen verb is ``create-app`` (DOOR-2).
- Doctor leftover scan reports every leftover token in a file, not the
  first hit (SCAN-1).
- Doctor render-chrome scan reports every ``render()`` hit, not the
  first (SCAN-2).
- ``uxcompose add`` copies keep ``from ux_compose.kit_construct import``
  (COPY-1).
- Cite OWNERSHIP, not FLOW, as the ownership law. ``docs/FLOW.md`` stub
  stays (DOC-3).
- ``docs/internals/OWNERSHIP.md`` is a Moved stub. Canonical is
  ``docs/OWNERSHIP.md`` (OWN-1).
- ``docs/START_HERE.md`` is not a second ``create-app`` recipe.
  CONTRIBUTING no longer syncs the two START_HERE files (DOC-1).
- Makefile / TESTING.md no longer name a missing ``tests/property``
  tree (MAKE-1).
- ``wire/boot.py`` names the package door (three files), not a single
  module (ISO-1).
- Unknown ``host=`` names (including leftover ``starlette``) fail closed
  instead of degrading to DirectoryASGI (HOST-1-allow).
- serve-dev no longer pickle-serializes MorphState into a cwd file.
  JSON matches the Redis production domain.
- Kit Batch A APG holds: menubar submenu ids ``{id}-m-{key}`` stay in the
  tree with ``hidden`` when closed (no dangling ``aria-controls``). Toolbar
  one-shot commands use ``aria-current``, not ``aria-pressed``. Filterbar
  radios rove ``tabindex``.
- Kit Batch D APG holds: FAB menu id ``{id}-menu`` stays in the tree with
  ``hidden`` when closed (no dangling ``aria-controls``). Resizable split
  chips are ``role=radio`` ``aria-checked`` inside the radiogroup.

### Added

- Kit Cut 1: render slots + ``shell=False`` usable units. Kits stay
  ``Component`` subclasses (no ``Kit`` base). ``render(*, shell=None, **slots)``
  writes documented seams through to instance attrs (``actions``→``ACTIONS``,
  ``links``, ``title`` / ``body``, ``items``, …) so later morph keeps them;
  omitted slots leave class const / current instance; unknown slots fail
  closed per file. ``shell=False`` drops the Atelier kicker/title/lede card.
  Helpers are ``apply_slots`` / ``kit_shell`` in ``ux_compose.kit_construct``
  (not under ``kit/``, so ``uxcompose add`` is unchanged). Zero-arg
  ``Behavior.add(cls)`` still greens. Soft-parked work (open-mint blurbs,
  navbar menuitem, flat tree, chart legend) and stretch stems stay out.
- Kit Batch A chrome P1: `menubar`, `toolbar`, `togglegroup`, `spinbutton`,
  `themeswitch`, `filterbar`. APG roles (menubar/menu, toolbar+separator,
  radiogroup, spinbutton valuemin/now/max, theme radiogroup ≠ switch).
  Spinbutton magnitude is RefState. Caps stay off chrome. Isolation: kit
  still never imports `ux_channel`.
- Kit Batch B product: `chat`, `questionnaire`. Chat log is `role=log`;
  composer label↔id; send is public. Questionnaire is fieldset radiogroups;
  submit spends `form.submit`.
- Kit Batch C marketing: `pricingsection`, `logocloud`, `timeline`, `rating`.
  Pricing is a comparison table (choose on the button, not the row). Rating
  stars are named keys. Caps stay off.
- Kit Batch D P2: `chart`, `resizable`, `tree` (`treeview` alias),
  `colorpicker`, `fab`, `diff`, `countdown`, `mockup`, `attachment`,
  `scrollarea`, `feed`. APG tree/feed/timer; magnitudes on RefState.
  Caps stay off. Isolation: kit still never imports `ux_channel`.
- Kit expansion: harden existing widgets (ARIA APG, label↔id, Escape dismiss,
  table row-select vs header select-all, overlay focus attrs) and add P0 +
  cheap P1 cards (`navbar`, `navmenu`, `usermenu`, `popover`, `tooltip`,
  `alertdialog`, `formlayout`, `fieldset`, `datepicker`, `switch`, `card`,
  `emptystate`, `stats`, `alert`, `banner`, `progress`, `skeleton`, `hero`,
  `footer`, `cta`, plus `avatar`, `badge`, `hovercard`, `searchbar`,
  `fileupload`, `tagsinput`, `multiselect`, `descriptionlist`, `featuregrid`,
  `testimonials`, `newsletter`, `bottomnav`, `separator`, `slider`).
  `drawer` is a Sheet alias (same Host). OverlayChrome `dismiss_on()` adds
  Escape. Isolation: kit still never imports `ux_channel`.
- FastAPI product host disables Swagger by default (`docs_url=None`,
  `redoc_url=None`, `openapi_url=None`) so `routes/docs.py` owns GET
  `/docs` (Document wrap, including `brand_wrap`). Opt in with
  `build(openapi=True)` or `settings.OPENAPI = True`. Doctor residual
  warns when a surface path collides with `/docs` `/redoc`
  `/openapi.json` and recommends `/about`.
- `uxcompose create-app` rejects reserved dest basenames (`site`,
  `test`, `email`, other stdlib modules and keywords) that would shadow
  `import site.routes`. Error suggests `fullsite`, `app`, or `web`.

### Changed

- Kit APG residuals after #59: namespaced tabs/login tabpanels (`{id}-tab-{k}` /
  `{id}-p-{k}`, inactive `hidden`); calendar/datepicker `role=grid` + `row` /
  `gridcell` + `aria-selected`; alertdialog Escape/scrim do not dismiss;
  table row select binds the checkbox, not the `<tr>`; actionsheet autofocus
  on open; navbar builds two link trees. Ride-along: fileupload demo names
  `sketch.png`; combobox/accordion ids follow the instance id; select
  `label for`; plans radio APG; contextmenu `aria-controls`; command Sign out
  spends `auth.logout`.
- scaffold/nook: `COMPOSE_VCS_PIN` tracks main tip `6d61c9e` so cold `pip -r` installs pin-aligned compose (soft residual after #55).
- pin-align: specialist tips (ux-dom `e8be99a`, ux-behavior `793f120`; channel/motion kept) + cold `pip -r` VCS honesty; Python ≥3.14 floor unchanged.
- apps: Bucket B host sync (Document path + Cap Host require; kill HAS_DOM/HTML-string soft shells) after #52.
- examples: kill residual Document-absent / unlock soft after #52/#53.

### BREAKING

- **Python floor is ≥3.14.** ux-compose hard-depends on pinned ux-dom,
  ux-channel, ux-behavior, and ux-motion (plus `cek-host>=0.1.3` /
  `cek-surface>=0.1.3`). Day-one install is the full stack. Missing
  specialists fail loud — no optional L1 / `HAS_DOM=False` / Document-absent
  product path.
- Kit HTML-string fallbacks (`_render_html`, `html_fallback`) and
  `create-app` dual-floor (`document=None`, `shell.py` / `wrap_get_chrome`)
  are gone. Scaffold emits Document-only `render()` trees.
- `doctor` exits non-zero when the stack is incomplete (unless `--no-fail`).
  Progressive Superpower is additive levels on a complete install, not an
  unlock ladder of optional packages.
- Product extras `[dom]` / `[behavior]` / `[motion]` / `[channel]` / `[full]`
  are empty aliases. Specialists live in `[project].dependencies`.
- CI product-green is full-stack py3.14 only. The py3.12 offline-shim job
  is retired.

### Removed

- `ux_compose.chrome.wrap_get_chrome` / `shell.py` Document-absent primary.
- Kit HTML-string fallbacks (`_render_html`, catalog `html_fallback`).
- CI py3.12 offline-shim job and Makefile `test312`.
- Optional `_LocalBehavior` / specialist soft-import shims on the product path.
- `build()` / `surfaces` auto-attach of live-client when no Document is given.
- Parallel HTML-string helpers (`html_escape` / `html_attrs`) and dict-Op
  fallbacks. Morph HTML serializes through ux-dom; Ops are ux-behavior.
- Optional motion swallows (`optional_*` returning None / `scene is None`).
  Those names still exist; they import and use ux-motion.

### Fixed

- `uxcompose add dialog|sheet|actionsheet` copies rewritten kit siblings
  (``components/overlay.py``) so `add --page` can `import routes.dialog`
  without a manual overlay copy. Overlay stays out of the catalog.

### Added

- `ux_compose.chrome.brand_wrap(document, brand=…)` — Document-path GET
  nav brand (`wrap(child)`). Clock A GET includes brand once; Clock B morph
  HTML has brand=0. `Component.render()` stays a fragment. Optional
  `uxcompose create-app --brand LABEL` wires `wrap=`. Not a
  `wrap_get_chrome` / `shell.py` Document-absent string shell.
- `create-app` `requirements.txt` pins the full specialist stack (CI SHAs)
  plus `cek-host>=0.1.3` / `cek-surface>=0.1.3`. Doctor fail-loud when
  `cek=require` and Channel is live but `registry._caps` is not
  `CekHostCapService` / `kernel_ssot=cek-runtime`.
- `build(cek="require")` (default): after `use_channel`, attach product Cap
  Host through `App.use_cek` (cek-runtime). Skip when `live="null"` / no
  Channel. Scaffold emits `cek="require"` so authors never hand-wire.
- `create-app` emits `routes/index.py` so GET `/` is not 404; `/hello` stays.
- `uxcompose build` names the cwd in `FileNotFoundError` and finds the app
  root from `--app path/to/app:asgi` when not already in the app directory.
- Cap Law demos/tests show `mint_cap(action, {}, once=True)` where once
  matters (checkout/place). Default remains `once=False`.
- `uxcompose serve restart-channel`: one-shot Channel RAM drop for a
  running `serve dev` (pidfile + SIGUSR1). Not a sticky flag.
- Ownable kit (`uxcompose add`): login, tabs, accordion, dropdown, dialog, sheet,
  toast, command, table, pagination, combobox, sidebar, breadcrumb, stepper,
  carousel, calendar, select, otp, plans.
- Kit Wave 1 (Signal grammar): `actionsheet`, `contextmenu`, `typeahead`, `pullrefresh`.
  Tailwind `class_*` only. `data-channel-on` for swipe.vertical / longpress / input delay:.

### Changed

- Docs/docstrings honesty scrub after #48: kill residual optional-deps /
  unlock-ladder / `HAS_DOM` soft speech. Hard-deps fail loud (Python ≥3.14,
  pinned specialists). Levels 0–3 are additive attach APIs on a complete
  install — not an optional-package unlock ladder. No Document-absent L1
  / HTML-string fallback product speech.

- Vocab: `@action(caps=())` is **open mint / no Cap predicate** (Intent still
  requires the control-minted cap under Cap Host require). Scaffold
  `ROUTES_HELLO_PY`, PATH, and HOST no longer call `caps=()` "public".
- `uxcompose add toast`: page docstring + catalog blurb teach sealed-args
  (Intent POST with `{}` is 401; replay html-unescaped `data-channel-args`).
- Channel pin: `31a60bdd40a1b52aea1fd13159ad09c293c63fd6` (Makefile + CI).
  Soft Cap install: `cek-host>=0.1.3`.
- Nomen cut: `maybe_*` → `optional_*`; MorphState `stamp` / helper `tick` →
  `dirty` / `mark_dirty`; kit Cap `flow.finish` → `stepper.finish`;
  `docs/FLOW.md` → `docs/OWNERSHIP.md`.
- `serve dev` soft-morphs page units after a `.py` save
  (`softReload` / `morphLive`). `location.reload()` is the fallback only.
- Typeahead: `input delay:300`. Later `input`/`change` of the same
  control aborts the in-flight Intent (Channel AbortController on
  `postIntent`). Live Results morph `#typeahead-hits` only — the field
  (`#typeahead-q`) is not in that HTML, so a pause-fired Result cannot
  rewrite what is still being typed. Pick still morphs the card so the
  name can land in the field. No kit JS. No companion CSS.

- Dialog: card drops `relative` / overflow so a `fixed` overlay is not remapped
  or clipped on a narrow stage. Swipe lives on Keep it
  (`click swipe.down`), not a root swipe and not Delete (Cap). Panel, scrim,
  dismiss and confirm keep stable ids. Open composes a Motion enter plan
  (fade scrim, rise panel) — selectors only, no Channel attr, no kit JS.
  Cancel / confirm are morph-only: after apply the panel is gone.
- Sheet: card drops `relative` / overflow so a `fixed` overlay is not remapped
  or clipped on a narrow stage. Swipe lives on Close / Done
  (`click swipe.right`), not a root `swipe.horizontal`. Panel, scrim,
  dismiss and done keep stable ids. Open composes a Motion enter plan
  (fade scrim, slide panel) — selectors only, no Channel attr, no kit JS.
  Close is morph-only: after apply the panel is gone.
- ContextMenu: floating panel (`list-none`, no native ul tab), overlays the
  canvas, card no longer `overflow-hidden` (that clipped the menu). Rows are
  `menuitem`. Root stamps `data-channel-id`.
- Pagination: windowed numbers, not one button per page. Host seam `WINDOW`
  (neighbors each side, default 1). Sliding core is always visible. First /
  last + gaps are `max-sm:hidden` so page 1 cannot sit on Prev on a phone.
  Prev is one named page back (p6 → p5), disabled on the first page. 44px
  chevrons on one nowrap row. Demo has 12 named pages.
- ActionSheet: 3-door. Card drops `relative` / overflow so a `fixed`
  overlay is not remapped or clipped. Swipe lives on the handle and
  Cancel (`click swipe.down`), not a root `swipe.vertical` (that swallowed
  row clicks). Panel, scrim, dismiss and cancel keep stable ids. Open
  composes a Motion enter plan (fade scrim, slide panel) — selectors
  only, no Channel attr, no kit JS. Close / pick are morph-only: after
  apply the panel is gone.
- Carousel chrome: Prev / Next overlay the stage (44px chevrons, left / right).
  Dots overlay a locked `h-72` stage so unequal title wrap cannot
  translate the rail. One `#id-thumb` pip translates across equal slots
  (`transition-transform` / `translate3d`), so the active indicator
  coalesces into the next instead of jumping. Root stamps
  `data-channel-id` so the slot is `#id` and `[data-channel-id]` together.
  No wrapping text bar — that stacked the buttons on a narrow card.
  Copy is the live region (chrome is not). Dots label the slide title.
  Prev / next / dots keep stable ids across morph.
- Carousel / Lightbox / Drawer: `data-channel-on` swipe + directional slide/rise/fade.
- Accordion open uses `optional_plan`; Confirm overlay open uses rise.
- `act(..., on=)` and `optional_slide` in `examples/_common.py` (already on main).


## [0.1.0] — 2026-08-26

This is **0.1**. Clock A is the product host for this version, not a rewrite
and not a 0.2 line.

### Added

- **Product FastAPI host (Clock A).** `routing/host.py` owns process order
  (`open` then `bind`). `routing/fastapi.py` owns page GET. DirectoryASGI is
  the no-Starlette degrade. ADR:
  [docs/adr/0002-product-host.md](docs/adr/0002-product-host.md).
- **Host spec.** Payload law, path law, created-app layout, file map, CSP
  layers, wrap-vs-mount, and future protocol:
  [docs/reference/host.md](docs/reference/host.md). Author recipes:
  [docs/guides/HOST.md](docs/guides/HOST.md).
- Community health files: Code of Conduct, Security, Support, Governance, issue and pull-request templates.
- Standard Readme README with canonical (non-stub) doc links.
- Documentation contract: [docs/DOCUMENTATION.md](docs/DOCUMENTATION.md).
- Product `uxcompose build` — CSS minify via `ux_compose.tailwind`. App folders: `ux_compose.assets.WebAssets`. ux-dom keeps className + `<link>` + package static.
- `create-app` teaching surface: `settings.py`, `document.py`, `assets/css/input.css`, `requirements.txt`.
- Tailwind CLI finder / download / ensure moved here (`ux_compose.tailwind`). ux-dom does not compile CSS (`TailwindCommand` fail-closed).
- Product path fail-closed: `build()` honors `level` / `live=null`; `WebAssets.mount_css` wraps DirectoryASGI (no silent `/css` 404); discover CSS is pure (no leftover `app/tailwindcss.py` branch); `uxcompose doctor` prints the teaching report; browser HMR is opt-in (`--hmr`); product root is `app.py` only.
- Package static `/ux-dom/static/x_element.js` is the only library JS source (the `serve="webassets"` alias was removed in ux-dom 0.2.0 and now raises; doctor still flags it). Not `WebAssets`.

### Changed

- `App.boot("auto")` is Level 1. Channel attaches in `build()` on the real
  ASGI process; `use_channel(asgi_app=)` rebinds if a headless wire landed
  first. `Behavior.attach` is no longer passed a nonexistent `channel_config=`.
- Page units have no HTTP verbs. One path law (`http_path`): `index.py` /
  `route.py` → `/`, `[param]` → `{param}`. Scaffold `Hello` is `render()` only.
- `host="batteries"` (leftover ux-dom DirectoryRouter) fails closed.
- FastAPI is not given an HTML `default_response_class` — author JSON routes
  stay JSON. Page `render()` that returns a `dict` is JSON automatically;
  a generator / async generator is `StreamingResponse` automatically
  (payload type picks media type; HTML strings stay buffered HTML).
  Leftover `StreamingRoute` is not the product path.
- GET wrap uses the author `document=` only. A synthesized Document is
  mount-only (CSP/static). HTML strings go through `apply_html_document`
  (`raw()`), so a positional str is never treated as a script `src`.
- `attach_motion()` returns instances (`Motion()`, `MotionChannel()`).
  Passing the class made `document.mount` call `served_files()` unbound.
- `App.mount` / `attach_page_router` pass `wrap=` (author Document) the same
  way `build()` does. A synthesized Document never wraps GET.
- `App.dispatch("x", args={...})` unpacks Channel-style Intent payloads
  (also in ux-behavior `bind_action_args`, which binds the @action function
  not `BoundAction.__call__(*args)`). Clock A tests speak ASGI (no
  Starlette TestClient / httpx2).
- `materialize(route_class=)` / `mount(route_class=)` fail closed.
- Scaffold no longer emits leftover `page()`. Host wraps `render()` with the
  author Document. Motion Scene IR becomes `transition.play`.
- `_is_response` recognizes FileResponse / RedirectResponse / body_iterator.
- **Docs:** teaching pages no longer name leftover DirectoryRouter /
  `host=batteries` as something to run. Stub cites (`docs/CLI.md`, `docs/DX.md`,
  `docs/TESTING.md`) point at `docs/guides/`. Product path is the only path taught.
- CI pins ux-behavior / ux-motion / ux-channel / ux-dom to origin/main SHAs;
  leftover `httpx2` is gone. Teaching is `create-app` + `build()` (`App.mount`
  is a secondary door). Clock A GET asserts `Content-Security-Policy` when
  Document mounts Csp.
- Product path is `create-app → build → serve → deploy`. `uxcompose build` compiles CSS.
