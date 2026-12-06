# Kit posted fields

> **Diátaxis:** reference · **Canonical:** `docs/reference/kit-posted-fields.md` · **Layer:** ux-compose

How a live control posts a field, and whether that field arrives on the action.

A rendered control posts every named field of its enclosing form (`args` from `data-channel-args`, `cap` from `data-channel-cap`, `form` from `collectForm`). Each value arrives under the input's own name (`text`, `email`, `q`, `hex`, `tag`), never under `value`. Every kit action names the inputs its form posts, so ux-behavior binds them; a `set_field` stores the one field its control names. There is one instance per component id. Once Channel is attached, session-plane `MorphState` and `RefState` are both per visitor (ux-behavior @ `c18971c`, keyed by the verified Cap subject), so one visitor's input is on no other visitor's page or repaint. A visitor's own input (drafts, picks, lists, queries, slider values, login email) is per-visitor `MorphState`, so that visitor's page GET paints it too. `RefState` keeps errors and scratch: a page GET paints its seed; an action's repaint paints that visitor's value. World state (stock, feeds, comments, the chat room, kanban boards, presence) is `RefState(..., shared=True)`, one value for every visitor, so a write there changes every visitor's page. Chat and Comments store a neutral author (`Guest`), clip a post to 500 characters and keep the last 100 rows; Feed and ActivityFeed keep the last 100. Hiding a comment needs `Comments.can_moderate()`, False by default. It runs on the page GET (to paint Hide) and in `moderate`; a page GET has no verified Cap subject, so per-visitor state reads its seed there. Decide from `ux_compose.visitor.current_subject()` or the host's own session: compare the logged-in identity, never an `anon:` visitor id, and return False with no logged-in subject. Chat `peer_done` (the house reply into the shared room) needs the `chat.peer` Cap, which no visitor control paints. StockBadge `sell`/`restock` and KpiStrip `kpi.reset` (and `kpi.tick_up`) are open in the demo: any visitor with the page Cap changes the shared numbers, so a host must gate them. This does not start `@action(fields=...)` work.

`FilterBar.choose` names `q` and ignores it. The chips sit in the query form, so the click has to accept `q` or the action does not run. The query is not written. Secrets are never stored: Login's `submit` authenticates with the posted password, `Otp.verify` and `OtpGate.verify` check the posted code, and nothing keeps either after the action. A password and an OTP code are not painted back into the page. PasswordField does not keep the secret; its lede is eight bullets when that visitor has held one (`has_secret`, a per-visitor `MorphState` flag), and `empty` when not. Actions that already named their field on main (`submit`, `send`, `type_query`, `search`, `add`, `set_value`, `query_hits`) still store it, per visitor (Chat `send` adds to the shared room).

A named signature rejects an extra posted key, such as a host `csrf` field. That is a validation error: the action does not run. This strict behaviour stays: it is the mass-assignment guard. FormLayout names its default `FIELDS` (`name`, `email`, `note`). A host that overrides `fields` must override `set_field` and `submit` with its own names; otherwise every post is refused with that validation error (painted at `#formlayout.set_field-error`), never silently dropped.

`ux-channel.js` `fireControl` sends `data-channel-args`, every named field of the enclosing form, and the control's own name and value. Compose `App.dispatch` receives that payload. A key that is a named parameter arrives. Undeclared keys such as `is_admin` and `role` are the same validation error.

Measured by posting each rendered control exactly as `fireControl` does (`tests/security/test_kit_wire_fields.py`, `tests/security/test_kit_set_field_browser.py`). On main the kit `set_field` took the input only through `**kwargs` and stored nothing a browser typed. `FilterBar.choose` names `q` and does not store it. "Arrives" means the component state, read as the posting visitor, holds the posted value after that dispatch. Login's `set_field` and Otp's `set_field` accept the password and the code and discard them. Login never stores the password. An empty posted password is refused with "Enter your password.". OTP's verify never stores the code, and `ok` shows a successful check accepted the six digits. A password, an OTP code, and PasswordField's secret are neither stored nor painted.

**Static** means the posted names are written in the action. FormLayout's names are its default `FIELDS` (`_fields()` at `components/formlayout.py:82`); a host with its own fields names them in its own `set_field` and `submit`.

| Kit | Action | Posted fields | Main | Now |
|-----|--------|---------------|------|-----|
| FormLayout | `set_field` `components/formlayout.py:136` | `name`, `email`, `note` | no | the named field |
| FormLayout | `submit` `components/formlayout.py:148` | `name`, `email`, `note` | no | yes |
| Login | `set_field` `components/login.py:427` | `email`, `password`, `name` | no | `email` or `name`; never `password` |
| Login | `submit` `components/login.py:446` | `email`, `password`, `name` | `email` | `email` |
| Newsletter | `set_field` `components/newsletter.py:104` | `email` | no | yes |
| Newsletter | `subscribe` `components/newsletter.py:112` | `email` | yes | yes |
| Otp | `set_field` `components/otp.py:156` | `code` | no | no (discarded) |
| Otp | `verify` `components/otp.py:167` | `code` | checked, not stored | checked, not stored |
| Combobox | `set_field` `components/combobox.py:209` | `q` (also accepts `field="query"`) | no | yes |
| Combobox | `type_query` `components/combobox.py:202` | `q` | yes | yes |
| Command | `set_field` `components/command.py:259` | `q` (also accepts `field="query"`) | no | yes |
| Command | `type_query` `components/command.py:252` | `q` | yes | yes |
| Chat | `set_field` `components/chat.py:133` | `text` | no | yes |
| Chat | `send` `components/chat.py:140` | `text` | yes | yes |
| TagsInput | `set_field` `components/tagsinput.py:102` | `tag` | no | yes |
| TagsInput | `add` `components/tagsinput.py:109` | `tag` | yes | yes |
| SearchBar | `set_field` `components/searchbar.py:105` | `q` | no | yes |
| SearchBar | `search` `components/searchbar.py:112` | `q` | yes | yes |
| FilterBar | `set_field` `components/filterbar.py:177` | `q` | no | yes |
| FilterBar | `choose` `components/filterbar.py:184` | `q` (named so the chip click runs; not stored) | no | no |
| SpinButton | `set_value` `components/spinbutton.py:131` | `value` (no `**kwargs`: other keys refused) | yes | yes |
| Slider | `set_value` `components/slider.py:94` | `value` (no `**kwargs`: other keys refused) | yes | yes |
| ColorPicker | `set_field` `components/colorpicker.py:121` | `hex` | no | yes |
| FileUpload | `add` `components/fileupload.py:89` | `file` (the browser's fake path; not stored) | refused | runs |

Main and Now say whether the posted value is in component state, read as the posting visitor, after the action. On main the browser's `set_field` posts bound to nothing, so the typed value was lost on the next repaint, and FileUpload's file input was refused as an unknown argument.
