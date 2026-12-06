# Examples — 99% of product UI

Every pattern is one `Component`. `render()` returns a **ux-dom tag tree**.
Behavior (MorphState / RefState / `@action`) is the live unit. Tags are the
return type, not the class.

The same class is valid at L1 (offline `dispatch`) and L3 (`use_channel` +
`use_motion`). Zero rewrite.

**Components come from `ux_compose.components`.** `src/ux_compose/components/`
is the single source of every component class. These files are thin usage
demos: they import the classes and show how to boot, add and dispatch them.
Do not copy a component class into `examples/`; a test fails if you do. To own
and edit a component, run `uxcompose add <slug>`.

Play them: the Atelier of Patterns host (`apps/atelier_studio`) serves every
card. Product shop lives at `/shop`.

## Encoding rule

| What | Where |
|------|--------|
| Open / value / query / named step / named band | `MorphState` (qualitative) |
| A visitor's own lists, ISO dates, file names, typed text | `MorphState` (per visitor, shows on a page load) |
| Errors, scratch | `RefState` + `dirty = MorphState("idle")` |
| One-shot message | `notify(...)` |
| Domain stock / money source | Host DB, never the client plane |
| Protected verb | `@action(caps=("orders.place",))` + live `submit_intent` |

Channel's session plane refuses a bare number or numeric string under a
risky key (`{id}.{field}` with a segment such as `cart`, `order`, `price`,
`total`), and a `Quantity` under any key. Other numbers are stored.

## Map

| Group | File | Cases |
|-------|------|--------|
| Foundation | `foundation.py` | Counter, toggle, Morph vs Ref, return algebra, Cap reset |
| Presence | `presence.py` `modal.py` `shell.py` | Tabs, accordion, dropdown, sheet, modal, app frame, breadcrumbs, bottom nav, popover, overflow |
| Overlays | `overlays.py` | Toasts, confirm, lightbox, command palette, banner |
| Forms | `forms.py` `fields.py` | Validation, wizard, typeahead, radio/checkbox, combobox, date, files, slider, OTP (Cap), password, autosave, limited note |
| Collections | `lists.py` `table_board.py` `feeds.py` | Filter+sort+stagger, optimistic, pagination, undo, table bulk, kanban, carousel, comments (Cap moderate), timeline, empty/error/retry, reorder, activity |
| Navigation | `navigation.py` | Region swap, master/detail |
| Commerce | `cart.py` `systems.py` `commerce_more.py` | Cart, stepper (finish Cap), rating, wishlist, coupon (Cap), checkout (Cap), stock band, compare |
| Live Caps | `live_caps.py` | Fail-closed offline, mint vs refuse live |
| Motion | `motion_xor.py` | XOR, Morph-then-Play, `scene.share` |
| Systems | `systems.py` `ops.py` `pulseboard.py` | Chat, inbox, tree, skeleton, consent, locale, chips, inline edit, calendar, progress, copy, settings (Cap), offline, presence, KPI, shortcuts, Pulseboard desk |
| Host | `document_boot.py` `live_asgi.py` `cart_document.py` `page_unit_mount.py` | Document SSoT, `build()` Clock A GET, Isolation door; `App.mount` is catalog scan |
