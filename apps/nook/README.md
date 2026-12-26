# Nook

A quiet house desk. Authored in ux-compose. Every kit component sits in a real room — not a kitchen-sink gallery.

Python **≥ 3.14** with the pinned specialist stack (ux-dom, ux-channel, ux-behavior, ux-motion). Missing specialists fail loud — there is no Document-absent floor. Install from the ux-compose repo: `pip install -e ".[dev]"`, then `make nook PY314=python`.

## Rooms

| Path | Kit used |
|------|----------|
| `/` Desk | Sidebar, Breadcrumb, Tabs, PullRefresh, Accordion, Command, Toast |
| `/house` House | Typeahead, Combobox, Select, Dropdown, Sheet, Carousel, Table, Pagination, ContextMenu, ActionSheet |
| `/visit` Visit | Stepper, Plans, Calendar, Dialog |
| `/enter` Door | Login, OTP |

## Laws kept

- Tailwind `class_*` strings only. No companion CSS per card.
- Named keys on MorphState. Quantity stays on RefState.
- No viewport `sm:` inside cards. Containment is `min-w-0` + `overflow-x-hidden` + wrap.
- Channel grammar already on the kit: `swipe.horizontal`, `click swipe.left/right`, `input delay:`.
- Isolation: this package never imports `ux_channel`.
- The brand bar lives on Document wrap (`document_wrap`); `render()` stays a fragment.

## Run

From the ux-compose repo, with the Python you installed into. This builds the CSS, then
serves http://127.0.0.1:8080 in dev mode (`DEBUG=1`, a throwaway channel secret):

```bash
make nook PY314=python
```

The built `/css/output.css` is not in the repo. Any other way to run needs it built first,
and again after you change classes:

```bash
uxcompose build --skip-import --app apps/nook/app:asgi
```

`python -m uvicorn apps.nook.server:app --reset-contextvars` also needs `DEBUG=1`, or your own `UX_CHANNEL_SECRET`,
in the environment. Without either it refuses to start.

Create-app path (page units under `routes/`, composition root `app.py`):

```bash
uxcompose serve dev apps.nook.app:asgi
```

From the repo root it does not rebuild Nook's CSS: run the build above after you change classes.

## Own the kit

Product apps copy, then edit:

```bash
uxcompose add carousel
uxcompose add table
# …
```

Nook subclasses `ux_compose.components` so the library stays the source of truth while the house owns copy, keys, and card containment.
