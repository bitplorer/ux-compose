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
uxcompose serve restart-channel     # a new Channel worker now; --fresh clears its state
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
              /ux-channel*     → channel (new code when nothing is open)
              everything else  → ui (reload on *.py)
  sibling Tailwind --watch writes output.css
  client HEAD-polls /css/output.css and swaps the sheet
  .py save → morph page-unit [id]s; location.reload() only on fail
  ui worker late → banner, keep polling; hide banner on 200
  error at the first start → the reason in the terminal; a save that repairs it starts the app

serve prod
  browser → one uvicorn (app:asgi)
  no reload, no HMR, no CSS watch
  serves output.css already on disk

serve restart-channel
  not a clock — one token in a request file that origin polls
  origin replaces only the channel worker on the same fd (Windows: port)
  exit 0 only when the new worker answers
  new code does not start → exit 1 with the reason, the old worker stays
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
         → morph matching [id] (through ux-channel.js if present, else Idiomorph)
         → restore focus / selection / scroll (id, else name)
         → on fail: location.reload()
```

Morph choice, in order:

1. `ux-channel.js` is there → it paints each outermost element whose `id` is in the
   new HTML. JavaScript widgets and open dialogs go on working, and fields that you
   have changed keep what you typed or chose. If the save changes what the server puts
   into another field of the same form, the form is painted anew and the page says so.
2. Else `window.Idiomorph` exists → morph `document.body`.
3. Else replace live nodes whose `id` is in the new HTML
   (`Hello.id = "hello"` is the usual target).
4. Else hard reload.

Only the first way keeps typed text. A page without `ux-channel.js` loses it at a save.

Hard reload runs when the response is not HTML or parse throws.
If the worker stays down, the banner stays and polling continues.
A user tab navigation is not a save — that path does nothing.

CSS save is a different clock: stylesheet swap, no morph, no reload.
Full diagram: [../internals/hmr.md](../internals/hmr.md).

## What a `.py` save does to your actions

The page and the actions run in two processes. The page reloads at once. The
Channel, which runs the actions, gets the new code like this:

| At the save | What happens |
|---|---|
| Nothing is open | A new Channel worker takes over. Clicks wait for it. |
| A call, a stream or a socket is open, or an action still runs | It is not ended. The terminal and the page say `The code changed. Clicks still run the old code`. The new worker comes when all is closed, or when you run `uxcompose serve restart-channel`. |
| The new code does not start | The old worker goes on. The terminal and the page show the error with its file and line. A visitor who comes through a tunnel only reads that there is an error. |

What counts is the content of the `.py` files that the app has loaded, and new
`.py` files beside them. Many saves in a row are one restart. A new
folder deeper down is not seen: run `uxcompose serve restart-channel`.
`serve prod` never does this.

The stored state stays: what your visitors typed and clicked, who is signed in,
used once-Caps and revoked tickets. If you changed the fields of a component, a
stored value that no longer fits counts as not there. Variables of your
modules start anew, and so do rate limits.

To start with an empty state:

```bash
uxcompose serve restart-channel --fresh
```

It clears after your modules are imported, so what they store at import goes
too; what your start-up hook stores stays.
With `REDIS_URL` the state is in Redis, and `--fresh` does not clear it.

## Rules

- Do not put a file watcher in `hmr.py`.
- Do not spawn Tailwind inside the worker.
- CSS save must not kill the ui worker.
- Live CSS lives on `serve dev` only.
- `uxcompose build` is one-shot minify — no `--watch`.
- HMR is `HmrClientMiddleware`, not `Document.use`.
- Do not add a flag that couples Channel to the ui worker.
- A save never ends an open call, stream or action.
- Do not make `location.reload()` the happy path again.
  Soft morph first; hard reload is the fallback only.

## Windows

`serve dev` runs the same three processes on Windows, Linux and macOS.
Windows differences, all inside `serve_dev.py`:

- workers bind `--port N` on 127.0.0.1, not an inherited `--fd`. The
  port is free for a moment first (and the channel's each time its
  worker is replaced), so origin only routes to a worker that proves
  this run's key; if another process took the port, `serve dev` says
  so and stops, or at a restart waits until the port is free;
- `watchfiles` (part of `[serve]`, required on Windows) reloads the ui
  worker on `*.py`;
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
