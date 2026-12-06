# Kit posted fields

> **Diátaxis:** reference · **Canonical:** `docs/reference/kit-posted-fields.md` · **Layer:** ux-compose

How a live control posts a field, and whether that field arrives on the action.

A rendered control posts every named field of its enclosing form (`args` from `data-channel-args`, `cap` from `data-channel-cap`, `form` from `collectForm`). Kit `set_field` matches main `c22e419`: the control's name is not a parameter, `**kwargs` does not receive it, and the value is not stored. There is one instance per component id. Once Channel is attached, session-plane `MorphState` and `RefState` are both per visitor (ux-behavior @ `c18971c`, keyed by the verified Cap subject), so one visitor's input is on no other visitor's page or repaint. A visitor's own input (drafts, picks, lists, queries, slider values, login email) is per-visitor `MorphState`, so that visitor's page GET paints it too. `RefState` keeps errors and scratch: a page GET paints its seed; an action's repaint paints that visitor's value. World state (stock, feeds, comments, the chat room, kanban boards, presence) is `RefState(..., shared=True)`, one value for every visitor, so a write there changes every visitor's page. Chat and Comments store a neutral author (`Guest`), clip a post to 500 characters and keep the last 100 rows; Feed and ActivityFeed keep the last 100. Hiding a comment needs `Comments.can_moderate()`, False by default. It runs on the page GET (to paint Hide) and in `moderate`; a page GET has no verified Cap subject, so per-visitor state reads its seed there. Decide from `ux_compose.visitor.current_subject()` or the host's own session: compare the logged-in identity, never an `anon:` visitor id, and return False with no logged-in subject. Chat `peer_done` (the house reply into the shared room) needs the `chat.peer` Cap, which no visitor control paints. StockBadge `sell`/`restock` and KpiStrip `kpi.reset` (and `kpi.tick_up`) are open in the demo: any visitor with the page Cap changes the shared numbers, so a host must gate them. This does not start `@action(fields=...)` work.

`FilterBar.choose` names `q` and ignores it. The chips sit in the query form, so the click has to accept `q` or the action does not run. The query is not written. Secrets are never stored: Login's `submit` authenticates with the posted password, `Otp.verify` and `OtpGate.verify` check the posted code, and nothing keeps either after the action. A password and an OTP code are not painted back into the page. PasswordField does not keep the secret; its lede is eight bullets when that visitor has held one (`has_secret`, a per-visitor `MorphState` flag), and `empty` when not. Actions that already named their field on main (`submit`, `send`, `type_query`, `search`, `add`, `set_value`, `query_hits`) still store it, per visitor (Chat `send` adds to the shared room).

A named signature rejects an extra posted key, such as a host `csrf` field. That is a validation error: the action does not run. This strict behaviour stays. `**kwargs` does not receive that key either. FormLayout still runs, and its dynamic names are not stored.

`ux-channel.js` `fireControl` sends `data-channel-args` plus the named control (and, for a submit control, the rest of the form). Compose `App.dispatch` receives that payload. A key that is a named parameter arrives. Undeclared keys such as `is_admin` and `role` are the same validation error.

Measured with `App.dispatch` on compose main `c22e419` (ux-behavior `2ae5c3de6c60756cfccfa0174355037436bb3f14`) and on the `09a9a65` branch (ux-behavior `09a9a658e7dbd06f51acf6104a85c3ba608dfe7a`). Kit `set_field` matches main. `FilterBar.choose` is the exception: it names `q` and does not store it. "Arrives" means the component state, read as the posting visitor, holds the posted value after that dispatch. Login never stores the password. An empty posted password is refused with "Enter your password.". OTP's verify never stores the code, and `ok` shows a successful check accepted the six digits. A password, an OTP code, and PasswordField's secret are neither stored nor painted.

**Static** means the posted names are written in the action. **Dynamic** means the names come from the form (`FormLayout._fields()`), so they are not known as parameters when the action is written.

| Kit | Action | Posted fields | Kind | Main | `09a9a65` |
|-----|--------|---------------|------|------|-----------|
| FormLayout | `set_field` `components/formlayout.py:131` | names from `_fields()` (default `name`, `email`, `note`) | Dynamic | no | no |
| FormLayout | `submit` `components/formlayout.py:143` | same names | Dynamic | no | no |
| Login | `set_field` `components/login.py:431` | `email`, `password`, `name` | Static | no | no |
| Login | `submit` `components/login.py:446` | `email`, `password`, `name` | Static, already parameters | yes | yes |
| Newsletter | `set_field` `components/newsletter.py:104` | `email` | Static | no | no |
| Newsletter | `subscribe` `components/newsletter.py:112` | `email` | Static, already a parameter | yes | yes |
| Otp | `set_field` `components/otp.py:156` | `code` | Static | no | no |
| Otp | `verify` `components/otp.py:165` | `code` | Static, already a parameter | yes | yes |
| Combobox | `set_field` `components/combobox.py:212` | `q` (also accepts `field="query"`) | Static | no | no |
| Combobox | `type_query` `components/combobox.py:205` | `q` | Static, already a parameter | yes | yes |
| Command | `set_field` `components/command.py:262` | `q` (also accepts `field="query"`) | Static | no | no |
| Command | `type_query` `components/command.py:255` | `q` | Static, already a parameter | yes | yes |
| Chat | `set_field` `components/chat.py:133` | `text` | Static | no | no |
| Chat | `send` `components/chat.py:140` | `text` | Static, already a parameter | yes | yes |
| TagsInput | `set_field` `components/tagsinput.py:102` | `tag` | Static | no | no |
| TagsInput | `add` `components/tagsinput.py:109` | `tag` | Static, already a parameter | yes | yes |
| SearchBar | `set_field` `components/searchbar.py:105` | `q` | Static | no | no |
| SearchBar | `search` `components/searchbar.py:112` | `q` | Static, already a parameter | yes | yes |
| FilterBar | `set_field` `components/filterbar.py:177` | `q` | Static | no | no |
| FilterBar | `choose` `components/filterbar.py:184` | `q` (named so the chip click runs; not stored) | Static | no `q` parameter | no |
| SpinButton | `set_value` `components/spinbutton.py:131` | `value` | Static, already a parameter | yes | yes |
| ColorPicker | `set_field` `components/colorpicker.py:121` | `hex` | Static | no | no |

FormLayout is the dynamic case. Its field list is the `fields` seam (`_fields()` at `components/formlayout.py:77`). Those names are not parameters, so they are not stored.

The Main and `09a9a65` columns are whether the posted name is in component state after dispatch. The static `set_field` rows are no on both: the control's name is not a parameter. This branch matches that. It does not declare those names. Login never stores the password: its `password` field is gone. SpinButton, and the other actions that already named their fields, were already yes on both.
