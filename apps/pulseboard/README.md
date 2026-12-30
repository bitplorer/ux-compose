# Pulseboard

Atelier Pulse — a live SaaS command center, written with ux-compose alone.

Dense dark-first desk: six KPI tiles, a three-lane pipeline, activity timeline,
presence, filter chips, rating, quarter progress, forecast horizon, skeleton
loading, empty saved views, and a Cap-gated quarter close.

## Run locally

Python **≥ 3.14** with the pinned specialist stack.

From the ux-compose repo:

```bash
python3.14 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"

PYTHONPATH=src:. uxcompose serve dev apps.pulseboard.server:app --host 127.0.0.1 --port 8080
```

Or the Makefile target:

```bash
make pulseboard PY314=python
```

Open http://127.0.0.1:8080

| Path | Room |
|------|------|
| `/` | Overview — full desk |
| `/pipeline` | Kanban focus |
| `/signals` | Timeline + feed |
| `/api/health` | Live surfaces |
| `/api/doctor` | Doctor report, in development only |

`uxcompose serve dev apps.pulseboard.app:asgi` is the Clock A product path
(origin + ui + channel). `serve prod` is one process, clocks off.

## Components

All of them are in `widgets.py`. Many have a ready-made relative in [ux-components](https://github.com/bitplorer/ux-components).
This app does not import it: ux-components needs ux-compose, and not the other way round.

| Component | Pulseboard id | Role |
|-----|---------------|------|
| Stats | `desk_kpis` | Six named magnitudes |
| Timeline | `desk_timeline` | Lane-filtered activity |
| Rating | `desk_rating` | CSAT stars (named keys) |
| Progress | `desk_progress` | Quarter close bar |
| Slider | `desk_horizon` | Forecast horizon |
| EmptyState | `desk_empty` | Saved views void |
| Skeleton | `desk_skeleton` | Live refresh bars |
| ThemeSwitch | `desk_theme` | Ink / paper / house |
| Badge | `desk_chips` | Region filter |
| Feed | `desk_feed` | APG feed |
| Avatar | `desk_avatar` | Operator mark |
| Kanban | `desk_kanban` | Three columns, the same for everybody |
| Presence | `desk_presence` | You, and who else is there |
| Wishlist | `desk_watch` | Your list |
| Close | `desk_close` | Needs the Caps `quarter.close` and `admin.reset` |

## Laws kept

- Isolation: this package never imports `ux_channel`.
- What everybody shares is `RefState(..., shared=True)`. What a visitor chooses is `MorphState`.
- The brand bar lives on Document wrap. Widget morph stays a fragment.
- Cap door is Channel / `submit_intent` — not a second Cap Host.
- Tailwind `className` strings. No companion CSS per card.

## Tests

```bash
PYTHONPATH=src:. python -m pytest tests/integration/test_pulseboard_live.py tests/unit/test_pulseboard_board.py -q
```
