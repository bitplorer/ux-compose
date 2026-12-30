# Examples

Every pattern is one `Component`. `render()` returns a **ux-dom tag tree**.
Behavior (MorphState / RefState / `@action`) is the live unit. Tags are the
return type, not the class.

The same class is valid at L1 (offline `dispatch`) and L3 (`use_channel` +
`use_motion`). Zero rewrite.

These files show pages, mounting and serving. The examples of the ready-made
components, and the host that shows them all, are in
[ux-components](https://github.com/bitplorer/ux-components).

## Encoding rule

| What | Where |
|------|--------|
| Open / value / query / named step / named band | `MorphState` (qualitative) |
| A visitor's own lists, ISO dates, file names, typed text | `MorphState` (per visitor, shows on a page load) |
| Errors, scratch | `RefState`, and the action ends with `return update_with(self)` |
| One-shot message | `notify(...)` |
| Domain stock / money source | Host DB, never the client plane |
| Protected verb | `@action(caps=("orders.place",))` + live `submit_intent` |

Channel's session plane stores plain numbers and refuses a `Quantity`.

## Map

| Group | File | Cases |
|-------|------|--------|
| Commerce | `cart.py` | Cart |
| Desk | `pulseboard.py` | The components of `apps/pulseboard`, offline |
| Host | `live_asgi.py` `cart_document.py` `page_unit_mount.py` | `build()` Clock A GET, one Document, Isolation door; `App.mount` is catalog scan |
