# ADR 0005 — serve dev isolates Channel from ui reload

> **Status:** accepted · **Date:** 2026-08-30 · **Layer:** ux-compose
> Architecture: [../internals/hmr.md](../internals/hmr.md)
> How-to: [../guides/serve-hmr-tunnel.md](../guides/serve-hmr-tunnel.md)

## Decision

`uxcompose serve` has two modes. Modes choose clocks. They do not
choose a second architecture.

| Command | Process shape | Clocks |
|---------|---------------|--------|
| `serve dev` | origin + ui + channel | all on |
| `serve prod` | one uvicorn (`app:asgi`) | all off |
| `deploy` | raw uvicorn | all off. does not call `serve` |

There is no `--one-process`, `--no-hmr`, `--no-reload`, or
`--css-watch`. Missing origin extras fail closed:

```text
pip install -e ".[serve]"    # from the clone; not on PyPI
```

The old single-uvicorn-with-reload path is deleted. It was a second
product pretending to be a fail-safe.

## Why this shape

A page unit is a Python class. A `.py` save must start a new ui
worker so the new class is imported. uvicorn reload kills that
process.

If Channel lives in the same process, in-memory session and morph
draft die with the page class. That is the bug this split exists to
stop.

Origin is a reverse proxy, not an app. It cannot replace ui or
channel. It only asks `worker_for(path)`:

- `/ux-channel*` → channel worker (replaced for new code when nothing is open)
- everything else, including `/css` and `/__uxcompose/hmr` → ui worker
  (reload on `*.py` only)

`serve prod` does not reload, so nothing dies, so origin is unused.

## Benefits

- One story for authors: `serve dev` or `serve prod`.
- An open call or stream survives a page-class reload.
- CSS save does not kill the ui worker (`reload_excludes` + HEAD poll).
- No flag a developer can leave on and silently couple Channel to ui.
- Missing extras print an install line instead of quietly degrading.

## Side effects / costs

- `serve dev` needs `httpx`, `starlette`, `websockets` (and
  `watchfiles` so CSS excludes actually work).
- Origin is another hop. Latency is local-loopback, not a product
  concern on the author machine.
- Process isolation is not a durable store. Restart channel (or the
  whole `serve dev`) and in-memory Channel state is gone unless the
  workers share a store. The share is Channel's `FileStateStore`
  (JSON sqlite), prepared by compose serve-dev — see
  [0006-serve-dev-shared-store.md](0006-serve-dev-shared-store.md).
  Redis is the product multi-worker path (`REDIS_URL`).
- Hitting a worker port directly bypasses origin. Workers bind
  `127.0.0.1` only.
- This is live reload, not Next.js Fast Refresh. The page remounts.

## Rejected alternatives

| Alternative | Why not |
|-------------|---------|
| One uvicorn + reload | Channel dies on every `.py` save |
| Origin + one backend | Extra hop, Channel still dies |
| `--one-process` fail-safe | Second architecture. Easy to leave on |
| Clock flags (`--no-hmr`) | Mode soup. Prod exists for clocks off |
| `build --watch` next to serve | Two writers on `output.css` |

## Consequences for the tree

- `src/ux_compose/cli/serve_dev.py` owns origin, `worker_for`, held sockets.
- `src/ux_compose/hmr.py` owns client JS + HTML insert. No watcher.
- `src/ux_compose/cli/serve.py` owns mode + extras check. `cli/__init__.py` is argv only.
- `src/ux_compose/cli/serve_dev.py` starts sibling Tailwind `--watch` and tunnel.
- `src/ux_compose/tailwind.py` owns sibling Tailwind `--watch` spawn.
- Dead names: `devstack`, `glue_factory`, `pages` worker, `public_asgi`,
  `owner_for`, `A`/`X`/`Y`, `--one-process`, `--no-css-watch`, `--no-hmr`.

## Amendment, 2026-12-28: new code reaches the Channel

"The channel does not reload" had a cost: after a save an action ran its old
code, and nothing said so. The reason for the rule stays: no open call and no
stored state may die on a save. So the Channel worker is replaced when its
code changed and nothing is open, with the state kept; when something is open,
the terminal and the page tell the author. How: [../internals/hmr.md](../internals/hmr.md).
