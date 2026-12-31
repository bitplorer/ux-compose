# HMR architecture

> **Diátaxis:** explanation · **Canonical:** `docs/internals/hmr.md` · **Layer:** ux-compose
> Decision: [../adr/0005-serve-dev-split.md](../adr/0005-serve-dev-split.md)
> How-to: [../guides/serve-hmr-tunnel.md](../guides/serve-hmr-tunnel.md)
> Ownership: [OWNERSHIP.md](../OWNERSHIP.md)

This is the source of truth for `uxcompose serve`.
It is **not** Next.js Fast Refresh. A page unit is a Python class.
A `.py` save starts a new ui worker. The browser then **morphs**
matching nodes. `location.reload()` is only the fallback.

## Product surface

```bash
uxcompose serve dev               # origin + ui + channel + CSS watch
uxcompose serve prod              # one process, clocks off
uxcompose serve restart-channel   # a new Channel worker now; --fresh clears its state
uxcompose build                   # one-shot minify
uxcompose deploy                  # raw uvicorn — does not call serve
```

`uxcompose serve` with no mode prints help and exits 2.
There is no flag that changes the process shape.

## `serve dev` — three processes

One browser URL. Names match what each process owns.

```text
browser → origin :8080            serve_dev.make_origin_asgi  (no reload)
            /ux-channel*       → channel worker app:asgi (new code when nothing is open)
            everything else    → ui worker hmr:asgi_factory (reload *.py)
```

| Process | Code | Owns | Reloads? |
|---------|------|------|----------|
| **origin** | `serve_dev.make_origin_asgi` | the URL the browser hits; forwards HTTP + WebSocket | no |
| **ui** | `hmr:asgi_factory` wrapping `app:asgi` | routes, Document HTML, `/css`, HMR WS `/__uxcompose/hmr` | yes, `*.py` only |
| **channel** | `app:asgi` | `/ux-channel*` (Intent, morph, session) | when its code changed and nothing is open |

`worker_for(path)` is the only router. Env origin reads:
`UXCOMPOSE_UI_URL`, `UXCOMPOSE_CHANNEL_URL`. Do not set them by hand.
Session lives with Channel (`ch.shared` → `ch.state`). When `REDIS_URL`
is unset, compose prepares `UX_CHANNEL_STATE_FILE` (sqlite path) and
`Channel(...)` opens Channel's `FileStateStore` so Document GET on ui
paints the same MorphState Caps wrote on channel. Channel refuses
to start with `REDIS_URL` as well: serve-dev will not export both. Do not send HTML GET
to channel.

Origin passes the browser's `Host` on, because Channel compares `Origin` with
it. So it answers only for a `Host` that no other site can point at this
machine (`host_refused`). `X-Forwarded-Proto` and `X-Forwarded-For` are
origin's own values; what a client sent in such headers stops there. An event
stream goes through piece by piece, every other answer in one piece.

`serve_dev.run` binds a held loopback socket (`listen_loopback`) and
passes uvicorn `--fd`. No probe-and-close port race.

Windows has no `pass_fds`, `killpg` or SIGHUP. There:

- each worker gets `--host 127.0.0.1 --port N` from a closed probe
  socket (`worker_bind`; a small bind race, noted in the code);
- `watchfiles --filter python` restarts a plain uvicorn for the ui
  (`ui_command`). uvicorn `--reload` restarts its worker with a
  console-wide CTRL_C_EVENT, which would stop origin too;
- children start in a new process group, and teardown is
  `taskkill /T /F` per child tree. Each child also starts suspended and
  joins a kill-on-close Job Object that only origin holds, so a
  TerminateProcess on origin ends every worker as well.

## New code for the Channel

The rule: **a save never ends a call, a stream or an action that is open.**
Until 2026-12 that was reached by never reloading the Channel, and an author
clicked old code without knowing it. Now `serve_channel.py` does this:

1. The worker records each file of the app it runs, with a hash of its content
   (an audit hook, so modules that leave `sys.modules` count too). Origin
   compares them with the disk every 0.4 s.
2. Something changed and nothing is open: origin shuts the `Gate`, so requests
   to `/ux-channel*` wait. It asks the worker whether an action still runs:
   the worker counts them itself, because an action can outlive its request.
   Then it waits until 0.8 s pass without another save.
3. The new worker loads the app, says that it is ready, and waits. Only then
   does the old one stop and the new one take the port. Code that does not
   start never reaches this point: the old worker goes on. The next try comes
   when a file changes that the old worker or the failed one has run.
4. Something is open: nothing happens, and origin says so in the terminal and
   on `/__uxcompose/note`, a socket that the live-reload client listens to.
   A browser on another computer (`--tunnel`, `--host`) does not get the
   author's error, only that there is one.

The secret of the session and the state store stay the same, so a used
once-Cap, a revoked ticket and an ended sign-in stay so. An app that gives the
Channel a store in memory of its own loses what is in it.

An error in the app does not end `serve dev`, also not at the first start:
origin says why and starts the worker when a save repairs it. A Channel
worker that dies is started again. `serve dev` ends when the first start ran no
file of the app (a wrong folder), or when the ui's reloader dies.

While there is no Channel worker and none starts, origin answers `/ux-channel*`
with a 503 itself. It asks no port, which on Windows another program could have.

A sibling Tailwind `--watch` writes `output.css`. That is a compiler
next to the three servers, not a fourth server.

## `serve prod` — clocks off

One uvicorn. The browser talks to `app:asgi` directly.
No process reload. No HMR WebSocket. No Tailwind `--watch`.
Whatever `output.css` is on disk is what the page gets.

```bash
uxcompose build
uxcompose serve prod
```

Origin is unused. Nothing is dying, so Channel does not need its own
process. Channel still runs — it just shares the one process.

`serve prod` is a local prod-like check. It is not deploy.
`uxcompose deploy` starts raw uvicorn and never calls `serve`.

## `serve restart-channel` — one shot

Not a fourth clock. The origin writes `.uxcompose-serve-dev.pid`.
The command writes `.uxcompose-serve-dev.restart-<token>`, and origin takes
it by removing it. A command that gives up (10 s, or Ctrl-C) removes it itself,
so nothing runs after it has said that it failed. It sends no signal, so a leftover pidfile whose number
belongs to another process by now hurts nobody. Origin replaces only
the channel worker, in the same way as after a save, but also when
something is open. Ui and origin stay up. `--fresh` clears the sqlite
state when the new code has loaded, so code that does not start keeps it.

Exit 0 only when the new worker answers. New code that does not start,
a missing or stale pidfile, or no answer → exit 1. Extra flags → exit 2.

## Three clocks (`serve dev` only)

| Clock | Owner | What happens |
|-------|-------|----------------|
| Process reload | ui worker, uvicorn `--reload` + `*.py` (Windows: `watchfiles --filter python`) | new ui process, cold import, new page class |
| Browser live-reload | `hmr.py` WebSocket `/__uxcompose/hmr` | ui death → GET 200 → morph page units; `location.reload()` on fail |
| CSS | `tailwind.py` sibling Tailwind `--watch` + client HEAD `/css/output.css` | stylesheet swap. No process dies |

`hmr.py` does not watch files and does not spawn Tailwind.
HTML insert is `HmrClientMiddleware`, not `Document.use`.
`WebAssets.mount_css` answers HEAD with `ETag` + `Last-Modified`: Starlette
`StaticFiles` on both hosts, and around any other callable.

CSS writes are excluded from the ui reloader (`*.css`, `assets/*`).
Install `watchfiles` or uvicorn may ignore those excludes.

## Why Channel is a separate process

A `.py` save must reload the page class. uvicorn reload kills the
process that imported that class. Channel in that process dies too,
with every call and stream that is open.

`serve dev` keeps Channel in its own process. The ui worker can die.
Origin keeps forwarding `/ux-channel*` to the living worker.

This is process isolation, not a durable store: what the Channel holds
in memory goes with its worker.

HMR does **not** add Channel attributes. The only HMR marker in HTML
is the script tag `data-uxcompose-hmr`.

Channel state surviving a save and the document staying alive are
different facts. Channel survives because it is another process.
The document stays alive because the client morphs instead of calling
`location.reload()`.

## Fail-safe (not a second architecture)

If `httpx`, `starlette`, or `websockets` are missing, `serve dev`
prints `pip install -e ".[serve]"` (from the clone; not on PyPI) and exits 1.

It does **not** fall back to one uvicorn with reload.
If the ui's reloader dies after bind, origin stops; a Channel worker is started again.
Tailwind missing: CSS watch is skipped, the three processes still run.
SIGINT, SIGTERM or SIGHUP to origin stops every child's process group
(SIGTERM, 3 s, then SIGKILL). Requests that are open get 3 s before that.
Ctrl-C exits 0. SIGTERM and SIGHUP end
origin by that signal. A signal the parent ignores (SIGHUP under
`nohup`) stays ignored. POSIX only. SIGKILL to origin cannot be caught
and leaves the children running.
The origin WebSocket proxy closes the other side with the same code and
reason, so a ui reload's 1012 reaches the browser.

## What a save does

**Python file save (`serve dev`)**

```text
*.py save
    |
    v
ui reloader sees *.py -- ui worker dies
    |                        new worker cold-imports the page class
    v
HMR WebSocket /__uxcompose/hmr drops
    |
    v
client reconnects, softReload() gets location.href (cache: no-store) until it is 200
    |                        3 s late → bar "waiting for ui worker"
    |                        keep polling until the socket drops again; so one loop runs
    v
the same answer is painted
    then restores focus / selection / scroll (id, else name)
    |
    +-- parse / type fail ---------------------+
    v                                              |
morphLive(html)                                    v
    |                                   hardReload() = location.reload()
    +- uxChannel on window? - yes - uxChannel.applyResult(one morph for each outermost [id])
    | no
    +- Idiomorph on window? - yes - Idiomorph.morph(body, next body)
    | no
    v
replace live nodes whose [id] exists in the new HTML
    (skip html, body, data-uxcompose-hmr)
    |
    +- zero ids matched -----------------+
    v                                              |
document stays          open calls untouched       v
scroll / focus outside  /ux-channel stays          hardReload()
the replaced unit stay
```

Client functions in `src/ux_compose/hmr.py`: `softReload`,
`morphLive`, `hardReload`, `showBar`, `watchNote`, `restoreUi`.
There is no `reloadPage`.

**CSS / className save (`serve dev`)**

```text
className or input.css save
    |
    v
Tailwind --watch rewrites output.css
    |
    ui reloader ignores *.css / assets/*
    v
client HEAD /css/output.css sees a new ETag
    |
    v
swapStylesheets() — new <link>, old node removed on load
    |
    v
no process dies, no morph, no location.reload()
```

**Any save (`serve prod`)**

Nothing. Rebuild CSS with `uxcompose build`. Restart the process
yourself if Python changed.

## How morph is chosen

`morphLive(html)` in the HMR client, in this order:

1. `DOMParser` the fetched HTML. No `body` → throw → hard reload.
2. Copy `document.title` from the new document if present.
3. If `ux-channel.js` is on the page, `uxChannel.applyResult` paints each
   outermost `[id]` that both documents have. Only that paint keeps JavaScript
   widgets and open dialogs working, and with `keepTyped` the fields that the
   visitor has changed. What stands outside of every `[id]` keeps
   its old text until the page is loaded again. No such id, HTML that Channel
   would change (an `onclick`), or a paint that fails: throw, and hard reload.
   A part of an `svg` whose `svg` has no id is replaced as in step 5.
4. Else, if `window.Idiomorph.morph` exists, morph `document.body` onto the
   new body. That is the full-tree path.
5. Otherwise walk every `[id]` in the new body. For each id that
   already exists in the live document, `replaceWith` a clone of the
   new node. Skip `html`, `body`, and `data-uxcompose-hmr`.
   This is the page-unit path — `Hello.id = "hello"` is the target.
6. If step 5 matched zero ids → throw `hmr-no-target` → hard reload.

HMR does not import Channel. Channel and Idiomorph are used only when the
page already put them on `window`. Level 1 apps without Channel still morph
by id.

## When hard reload runs

`hardReload()` is `location.reload()`. It runs only when soft reload
cannot apply a coherent patch:

| Trigger | Why |
|---------|-----|
| The GET fails or is not 200 | no reload: banner stays, polling continues |
| Response is not `text/html` | `hmr-type` |
| Parse yields no `body` | `hmr-parse` |
| No `[id]` targets, and no Idiomorph or with Channel | `hmr-no-target` |
| Channel would leave out a part of the HTML | `hmr-refused` |
| A paint of Channel fails | `hmr-paint` |
| Idiomorph throws | catch → hard reload |

A user navigation closes the HMR socket with code `1000`.
That path does not morph and does not reload.

## Files

| File | Owns |
|------|------|
| `src/ux_compose/cli/serve_dev.py` | origin, `worker_for`, held sockets, supervisor, sibling CSS watch + tunnel |
| `src/ux_compose/cli/serve_channel.py` | which code the Channel runs, `Gate`, `ChannelKeeper`, the swap with a standby worker |
| `src/ux_compose/cli/serve_restart.py` | pidfile + one-shot restart request |
| `src/ux_compose/serve_state.py` | env / path / prepare / clear / drop. Not a store class |
| `src/ux_compose/hmr.py` | client JS (`softReload` / `morphLive` / `hardReload`), HMR WS, HTML insert |
| `src/ux_compose/cli/__init__.py` | argv dispatch. `cli/serve.py` owns `serve dev` / `serve prod` / `serve restart-channel` and the extras check |
| `src/ux_compose/tailwind.py` | sibling Tailwind `--watch` spawn (`start_tailwind_watch`) |
| `src/ux_compose/assets.py` | HEAD + ETag for `/css` |
| `pyproject.toml` extra `serve` | `httpx`, `starlette`, `websockets`, `watchfiles` |
| `docs/adr/0005-serve-dev-split.md` | process split |
| `docs/adr/0006-serve-dev-shared-store.md` | Channel-owned file store |
