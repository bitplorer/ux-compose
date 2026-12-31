# UI catalog — pick-and-use Components

> **Diátaxis:** how-to · **Layer:** ux-compose
> Path: [PATH.md](PATH.md) · Map: [../INDEX.md](../INDEX.md)
> Ready-made ones: [ux-components](https://github.com/bitplorer/ux-components).

Each widget is **one `Component`**. Copy the class into `routes/{stem}.py`
(stem == class name) or `app.add(TheClass)`. The same class is valid at L1
(offline `dispatch`) and L3 (`use_channel` + `use_motion`). Zero rewrite.

Public names only: `Component`, `MorphState`, `RefState`, `action`, `bind`,
`notify`, `update_with`, `div`, `button`, `span`, … from `ux_compose`.

**State rule used throughout**

| Kind | Field |
|------|--------|
| Open / value / query / named step / named band | `MorphState` (qualitative) |
| A flag that decides whether a button or form is shown | `MorphState`: a page load paints it, so an open dialog goes on when its Caps expire |
| A visitor's own data: typed text, picks, lists of ids, a cart as one sku per piece | `MorphState` (per visitor; shows on a page load, survives a reload and a restart) |
| Errors, dialog copy, search hits, scratch | `RefState` (per visitor, process-local; a page load paints its seed) |
| Money, stock, anything with authority | Host DB; session holds only references (skus, order ids) |
| One app-wide value (stock, a feed, a chat room, presence) | `RefState(..., shared=True)`. Text, numbers, lists and dicts; assign a new list, a change in place is lost |
| Password, OTP code, any secret | not stored: read it from the action argument |
| One-shot message | `notify(...)` |
| The focus, when the pressed button is gone after the update | `update_with(self, extra_ops=[focus("other-button")])` |
| Protected verb | `@action(caps=("…",))` |

Channel's session plane stores a number under any key and refuses a
`Quantity`. It cannot tell a price from a slider value, so money and stock
stay in the Host DB, and a count stays derived (count the skus).

**Two quick clicks do not save over each other.** With Channel, the actions of one component run one after the other for
each visitor, `def` and `async def`. So an action may read a field, change it and write it back.

- Other visitors and other components do not wait. An object that two visitors use in an action, such as a client or a
  dict in your module, can be in use by both at the same time.
- The turn belongs to the component that was clicked. If the buttons of two cards change one cart, let both call the
  action of the cart, `**bind(cart.add, sku=...)`. An action of a card that changes the cart itself is not protected.
- A component with a `shared=True` field, or with a store of the app, has one line for all visitors, who take turns in
  it. Keep its actions short, and give each call to another service a time limit.
- A click waits 10 seconds at most, and the page then sends it once more. If that waits in vain too, the visitor reads
  "Still busy with your last click. Try again.", or in a line for all visitors "Others are using this right now. Try
  again." The action has not started.
- This holds in one server process. Money and stock need their own check in the database: a transaction, or a condition
  in the update.

Why: [ADR 0007](../adr/0007-actions-take-turns.md).

Register and drive from the backend:

```python
from ux_compose import App

app = App.boot("Shop", level=1)
app.add(Toggle, Tabs, ConfirmModal, Cart)
print(app.dispatch("toggle.flip"))
print(app.dispatch("tabs.select", tab="make"))
```

## Several components on one page

A page takes a component like a tag. Every visitor sees it with their own state,
also after a reload (its `MorphState`; a `RefState` starts anew on a page load):

```python
from components.tasks import Tasks

class Desk(Component):
    id = "desk"

    def render(self):
        return div(h1("My desk"), Tasks(), id=self.id)
```

A class in a file under `routes/` belongs to the app by itself. One from
elsewhere needs a line in `main()` of `app.py`, after `build()`. That gives it no
page address:

```python
app.add(Tasks)
```

- **An action of `Tasks`** paints only `Tasks` again. An action of `Desk` paints
  both, each as it is now.
- **Two of the same kind, or one with arguments:** make the object once, in a file of its own, and use that object
  everywhere. Each id has its own state:

  ```python
  # components/work.py
  work = Tasks(id="work")

  # app.py, after build()
  app.add(work)

  # in the page
  div(work, button("Clear", **bind(work.clear)))
  ```

  One object serves all visitors, so give it nothing that belongs to one of them. Take the same name for the
  object and the id: an id with `-` is refused, since the name of an action allows none.
- **A component without state and actions** needs none of this. Use it as often
  as you like, with arguments: `Badge("new")`.
- **Outside a page and an action**, in a script or a test, `Tasks()` shows its
  start values. `app.behavior.get("tasks")` is the one that the app uses.

A page that would get one of these wrong raises, and the error names the line to write.

### Inputs of a component

The inputs of a component are the parameters of its `render`, with a default for each. An action reads them as `self.<name>`.
`Content` is the type of what is shown: a text, a tag or a component.

```python
from collections.abc import Callable

from ux_compose import Component, Content, MorphState, action, bind, button, div

class Choice(Component):
    value = MorphState("one")

    def render(
        self,
        items: tuple[tuple[str, Content], ...] = (("one", "One"), ("two", "Two")),
        on_change: Callable[[str], None] | None = None,
        class_name: str = "",
    ):
        return div(
            *(button(shown, **bind(self.choose, key=key)) for key, shown in items),
            className=class_name or "flex gap-2",
        )

    @action
    def choose(self, key: str = ""):
        if key in dict(self.items):
            if self.on_change:
                self.on_change(key)
            self.value = key

wood = Choice(items=(("oak", "Oak"), ("ash", "Ash")), value="oak", id="wood")
```

- **A state is no parameter of `render`.** `Choice(value="oak")` gives the start value of each visitor. An input with the
  name of a state, an action or another attribute raises when the class is made. If `render` has no parameters, a start value
  stands in the class only.
- **`id=`** works for every component. A wrong name raises, and the error has the nearest right one.
- **An input stays as it was given.** `wood.items = ...` raises, and so does `self.items.append(...)` in an action, as one
  object serves all visitors. What changes is a `MorphState`, or give a function as the input and call it in `render` and in
  the action.
- **An `async` function as an input** needs an `async def` action or `render` that awaits it. Where all of them are plain `def`, as in
  ux-components, it raises. Give a plain function there: such an action runs in a thread of its own, so it may wait.
- **A subclass** takes further inputs, or changes a default, and passes the others on:

  ```python
  class Trees(Choice):
      value = MorphState("oak")

      def render(self, items=(("oak", "Oak"), ("ash", "Ash")), note="", **inputs):
          return div(super().render(items=items, **inputs), note)
  ```

  Another value in `super().render(...)` is for this paint only, such as
  `super().render(class_name=f"p-4 {class_name}", **inputs)`. An action reads what the constructor or the default gave. So
  what an action must see belongs there, like `items` above. A function that the actions do not see raises, as the page
  would follow a check that the action skips.
- **mypy and pyright** check the names and types inside `render`. They accept any argument in `Choice(...)`, and any name in
  `self.<name>`: a mistake there shows when the line runs.

### Colors of a component

Name the color by what it is for, as the examples here do: `bg-surface`, `border-line`, `bg-accent` with `text-on-accent`.
`create-app` sets these names in `assets/css/input.css`, each with a light and a dark value. A page follows the device, so
a fixed `bg-white` would stay white in the dark while the text on it turns light. A color of your own is one more line there:

```css
@theme {
  --color-brand: light-dark(#1d4ed8, #93c5fd);
}
```

Then `bg-brand`, `text-brand` and `border-brand` are classes. An app that uses ux-components has more names, such as
`text-muted`, `bg-soft` and `text-danger`. How they come along: [TAILWIND.md](TAILWIND.md#2-tokens-and-scan-roots).

## A component inside a dialog

Dialog of [ux-components](https://github.com/bitplorer/ux-components) shows its `body`:
a text, tags or a component. Here the [sign-in](SIGN_IN.md) card
opens in a dialog, `components/sign_in.py`:

```python
from components.dialog import Dialog
from components.login import Login

login = Login()  # with after=, on_login= and on_signup= as in the sign-in guide
login_dialog = Dialog(
    id="login_dialog",
    trigger="Sign in",
    title="Sign in",
    body=login,
    confirm_label="",  # the form has its own button
)
```

`app.add(login, login_dialog)` goes into `main()`, after `build()`. The page shows
`login_dialog`: the button that opens the dialog, and the dialog itself.

Sheet, Popover and Card have the same `body`. For HoverCard, write a class with a method
`content()` that returns the component.

- **It is painted with the panel**, for each visitor with their own state.
- **Use a component in one panel only.** For a second panel make another one with an
  id of its own (`Login(id="vote_login", ...)`). Two panels can both be
  open for a visitor, and a page with one id twice raises. `uxcompose doctor` warns
  about it when the source shows it, and stays silent in doubt.
- **The panel keeps only its closing button.** What else can be done belongs to
  the content: no "Delete", no "Done".
- **A refused form** leaves the panel open and shows its messages.
- **To close it after success:** `sign_in()` does it by itself, since the visitor
  starts anew. For a form of your own, write the action in a class made from the panel and
  end it with `self.open = False` and `return update_with(self)`.

---

## Contents

- [Toggle](#toggle)
- [Tabs](#tabs)
- [Confirm modal](#confirm-modal)
- [Counter (live-safe)](#counter-live-safe)
- [Cart](#cart)
- [Form](#form)

Accordion, signup form, toasts, motion box, and Card kit: [SNIPPETS.md](SNIPPETS.md).

---

## Toggle

Boolean MorphState is qualitative — legal on the session plane. No Caps:
flipping a switch is not an authority event.

```python
from ux_compose import (
    Component, MorphState, action, notify, update_with,
    div, h2, p, button, bind,
)

class Toggle(Component):
    id = "toggle"
    on = MorphState(False)

    def render(self):
        on = bool(self.on)
        label = "Turn off" if on else "Turn on"
        return div(
            h2("Quiet hours"),
            p("Notifications hush after dusk." if on else "Notifications reach the table."),
            button(
                label,
                type="button",
                className="rounded-full bg-accent px-4 py-2 text-sm text-on-accent",
                **bind(self.flip),
            ),
            id=self.id,
            className="rounded-2xl border border-line bg-surface p-6",
            data_on="1" if on else "0",
            aria_pressed="true" if on else "false",
        )

    @action(caps=())
    def flip(self):
        self.on = not bool(self.on)
        return update_with(self, extra_ops=[notify("on" if self.on else "off")])
```

---

## Tabs

One MorphState key. Panels keep stable ids (`#tab-cut`) so motion can stagger
later without rewrite. Opening a tab is public.

```python
from ux_compose import (
    Component, MorphState, action, notify, update_with,
    div, h2, p, section, button, bind,
)

TABS = (
    ("cut", "Cut", "Tabs morph one region. They do not remount the page."),
    ("make", "Make", "Actions stay on the same Component. Motion is a Plan."),
    ("keep", "Keep", "Caps stay off this control. Opening a tab is not authority."),
)


class Tabs(Component):
    id = "tabs"
    tab = MorphState("cut")

    def render(self):
        current = str(self.tab or "cut")
        panels = {k: (title, body) for k, title, body in TABS}
        title, body = panels.get(current, panels["cut"])
        segs = [
            button(
                label,
                type="button",
                className=(
                    "rounded-full px-3 py-2 text-sm "
                    + ("bg-accent text-on-accent" if key == current else "bg-page")
                ),
                **bind(self.select, tab=key),
            )
            for key, label, _ in TABS
        ]
        return div(
            h2("Tabs"),
            div(*segs, className="flex gap-2", role="tablist"),
            section(
                h2(title),
                p(body),
                id=f"tab-{current}",
                className="mt-4",
                role="tabpanel",
            ),
            id=self.id,
            className="rounded-2xl border border-line bg-surface p-6",
        )

    @action(caps=())
    def select(self, tab: str = "cut"):
        if tab not in {k for k, _, _ in TABS}:
            tab = "cut"
        self.tab = tab
        return update_with(self, extra_ops=[notify(tab)])
```

---

## Confirm modal

Presence flag is MorphState. Payload is RefState (silent). Opening is public.
The destructive confirm is Cap-protected.

```python
from ux_compose import (
    Component, MorphState, RefState, action, notify, update_with,
    div, h2, p, button, bind,
)


class ConfirmModal(Component):
    id = "demomodal"
    open = MorphState(False)
    title = RefState("Confirm")
    body = RefState("")

    def render(self):
        if not self.open:
            return div(
                h2("Modal"),
                p("Closed. The unit keeps its id in the tree."),
                button(
                    "Open dialog",
                    type="button",
                    className="rounded-full bg-accent px-4 py-2 text-sm text-on-accent",
                    **bind(
                        self.open_modal,
                        title="Delete this piece?",
                        body="This cannot be undone.",
                    ),
                ),
                id=self.id,
                className="rounded-2xl border border-line bg-surface p-6",
                data_open="0",
            )
        return div(
            h2(str(self.title)),
            p(str(self.body)),
            div(
                button("Cancel", type="button", **bind(self.close)),
                button("Confirm", type="button", **bind(self.confirm)),
                className="mt-4 flex gap-2",
            ),
            id=self.id,
            className="rounded-2xl border border-line bg-surface p-6 shadow-md",
            role="dialog",
            data_open="1",
        )

    @action(caps=())
    def open_modal(self, title: str = "Confirm", body: str = ""):
        self.open = True
        self.title = title or "Delete this piece?"
        self.body = body or "This cannot be undone."
        return update_with(self, extra_ops=[notify(f"Opened: {self.title}")])

    @action(caps=())
    def close(self):
        self.open = False
        return update_with(self)

    @action(caps=("orders.confirm",))
    def confirm(self):
        self.open = False
        return update_with(self, extra_ops=[notify("Confirmed")])
```

---

## Counter (live-safe)

The count is per visitor, so it is a `MorphState`: each visitor has their own, and
a reload shows it. Setting it paints the counter again. Reset asks for a
permission of its own.

```python
from ux_compose import (
    Component, MorphState, action, notify, update_with,
    div, h2, p, span, button, bind,
)


class Counter(Component):
    id = "counter"
    n = MorphState(0)

    def render(self):
        return div(
            h2("Counter"),
            p(span(self.n, className="text-2xl font-semibold tabular-nums")),
            div(
                button("−", type="button", aria_label="One less", **bind(self.dec)),
                button("+", type="button", aria_label="One more", **bind(self.inc)),
                button("Reset", type="button", **bind(self.reset)),
                className="flex gap-2",
            ),
            id=self.id,
            className="rounded-2xl border border-line bg-surface p-6",
        )

    @action(caps=())
    def inc(self):
        self.n += 1
        return update_with(self, extra_ops=[notify(f"n={self.n}")])

    @action(caps=())
    def dec(self):
        self.n = max(0, self.n - 1)
        return update_with(self, extra_ops=[notify(f"n={self.n}")])

    @action(caps=("admin.reset",))
    def reset(self):
        self.n = 0
        return update_with(self, extra_ops=[notify("reset")])
```

---

## Cart

The elevated mental model. Public `add`, Cap-protected `checkout`. Motion is
additive attach (`App.use_motion()`) — the same action still morphs without a
Plan. ux-motion is a hard dependency.

```python
from ux_compose import (
    Component, MorphState, RefState, action, notify, update_with,
    bind, div, h1, span, button, scene, rise,
)


class Cart(Component):
    id = "cart"
    # One sku per piece, per visitor. Session holds references, never a
    # quantity: the count is derived from them.
    lines = MorphState(())
    last_sku = RefState("")
    MAX_ITEMS = 99

    def render(self):
        last = self.last_sku or ""
        return div(
            h1(f"Items: {len(self.lines)}"),
            span(last, className="text-sm"),
            button(
                "+ tee",
                type="button",
                className="rounded-full bg-accent px-4 py-2 text-sm text-on-accent",
                **bind(self.add, sku="tee"),
            ),
            id=self.id,
            className="rounded-2xl border border-line bg-surface p-6",
        )

    @action(caps=())
    def add(self, sku: str = ""):
        if len(self.lines) < self.MAX_ITEMS:
            self.lines = (*self.lines, sku)
        self.last_sku = sku
        plan = scene("cart-pop").enter(f"#{self.id}", rise.enter(ms=160))
        return update_with(self, plan, extra_ops=[notify(f"Added {sku}")])

    @action(caps=("orders.place",))
    def checkout(self):
        return [notify("Checkout started")]
```

---

## Form

```python
form(
    label("Title", html_for="todo-title"),
    input_(id="todo-title", name="title", type="text"),
    button("Add", type="submit", **bind(self.add)),
    method="post",
)
```

`add(self, title: str = "")` gets the field under its `name`.

- `type="submit"` on the main button: Enter runs the action.
- `method="post"` on the form: without it, a browser that sends the form itself
  puts every field into the page address, for example while the script is still
  loading.

---

## More

[ux-components](https://github.com/bitplorer/ux-components) has more than 130
ready-made components, with examples and a host that shows them all. Import one, or
copy it with `uxcompose add`.
