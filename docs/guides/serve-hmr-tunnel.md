# Serve, HMR, and tunnel

> **Diátaxis:** how-to · **Canonical:** `docs/guides/serve-hmr-tunnel.md` · **Layer:** ux-compose
> Architecture: [../internals/hmr.md](../internals/hmr.md)
> Decision: [../adr/0005-serve-dev-split.md](../adr/0005-serve-dev-split.md)
> Ownership: [../OWNERSHIP.md](../OWNERSHIP.md) · CLI: [CLI.md](CLI.md)

## Commands

```bash
uxcompose create-app myapp
cd myapp
uxcompose serve dev                 # origin + ui + channel + CSS watch
uxcompose serve dev --tunnel ngrok
uxcompose serve prod                # clocks off; build first
uxcompose serve restart-channel     # one-shot Channel RAM drop
uxcompose build                     # one-shot minify
uxcompose deploy --provider docker  # raw uvicorn, not serve
uxcompose doctor .
```

`uxcompose serve` with no mode prints help and exits 2.

`cli/__init__.py` is argv only. `serve_dev.py` starts sibling CSS `--watch` and
tunnel.

Need the origin extras once:

```bash
pip install -e ".[serve]"    # from the clone; not on PyPI
```

Missing `httpx` / `starlette` / `websockets` → `serve dev` exits 1.
There is no fallback flag.

## What each mode does

```text
serve dev
  browser → origin
              /ux-channel*     → channel (no reload)
              everything else  → ui (reload on *.py)
  sibling Tailwind --watch writes output.css
  client HEAD-polls /css/output.css and swaps the sheet
  .py save → morph page-unit [id]s; location.reload() only on fail
  ui worker late → banner, keep polling; hide banner on 200

serve prod
  browser → one uvicorn (app:asgi)
  no reload, no HMR, no CSS watch
  serves output.css already on disk

serve restart-channel
  not a clock — one token in a request file that origin polls
  origin respawns only the channel worker on the same fd (Windows: port)
  next *.py save still leaves Channel up
  missing / stale pidfile, or no answer → exit 1, fail closed
```

Daily author path is `serve dev`. Check what the user will see
with `build` then `serve prod`. Ship with `deploy`.

## What a `.py` save does in the browser

```text
*.py save → ui worker dies → new class imported
         → HMR socket drops → wait GET 200
         → late: banner, keep polling
         → fetch this URL
         → morph matching [id] (Idiomorph if present)
         → restore focus / selection / scroll (id, else name)
         → on fail: location.reload()
```

Morph choice, in order:

1. `window.Idiomorph` exists → morph `document.body`.
2. Else replace live nodes whose `id` is in the new HTML
   (`Hello.id = "hello"` is the usual target).
3. Else hard reload.

Hard reload runs when the response is not HTML or parse throws.
If the worker stays down, the banner stays and polling continues.
A user tab navigation is not a save — that path does nothing.

CSS save is a different clock: stylesheet swap, no morph, no reload.
Full diagram: [../internals/hmr.md](../internals/hmr.md).

## When Channel RAM is stale

Default: a `.py` save does **not** restart Channel. MorphState stays
(Channel `FileStateStore` on the serve-dev sqlite path when
`REDIS_URL` is unset, not channel-process RAM alone). `REDIS_URL`
wins inside Channel — serve-dev will not export both.

If that bag is wrong — stuck session, bad morph cache — drop it once:

```bash
uxcompose serve restart-channel
```

It is an action, not a flag. Do not add `--reload-channel` to `serve dev`.
The next save still leaves Channel up. No running `serve dev` in this
directory → exit 1.

## Rules

- Do not put a file watcher in `hmr.py`.
- Do not spawn Tailwind inside the worker.
- CSS save must not kill the ui worker.
- Live CSS lives on `serve dev` only.
- `uxcompose build` is one-shot minify — no `--watch`.
- HMR is `HmrClientMiddleware`, not `Document.use`.
- Do not add a flag that couples Channel to the ui worker.
- Channel RAM drop is `serve restart-channel`, not a sticky clock.
- Do not make `location.reload()` the happy path again.
  Soft morph first; hard reload is the fallback only.

## Windows

`serve dev` runs the same three processes on Windows, Linux and macOS.
Windows differences, all inside `serve_dev.py`:

- workers bind `--port N` on 127.0.0.1, not an inherited `--fd`. The
  port is free for a moment first (and the channel's on each
  `restart-channel`), so origin only routes to a worker that proves
  this run's key; if another process took the port, `serve dev` stops
  with one line saying so;
- `watchfiles` (part of `[serve]`, required on Windows) reloads the ui
  worker on `*.py`; channel still never reloads;
- Ctrl-C or Ctrl-Break stops origin, which ends each child tree with
  `taskkill /T /F`. Every worker, the Tailwind watch and the tunnel sit
  in a Job Object that only origin holds, so killing origin itself
  (Task Manager, a test timeout) ends them too. On POSIX a SIGKILLed
  origin still leaves its workers running.

## Tunnel

```text
uxcompose serve dev --tunnel ngrok|cloudflare
  → health wait → provider → public URL
```

A tunnel that you start yourself needs its name: `uxcompose serve dev
--allow-host dev.example.com`. Origin refuses every name it does not know
with a 403 that says so, before a worker sees the request. IP addresses,
`localhost` and `*.localhost` always work.

See [CLI.md](CLI.md) for the hard-cut table (`uxcompose` vs `uxdom`).
