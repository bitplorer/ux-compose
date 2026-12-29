# Less to remember: inputs, state and actions

> **Status:** plan, with a prototype on the branch `feat/explicit-inputs` in ux-compose and ux-components.
> Each step says **works** (tested on that branch) or **proposed** (not built).
> Change this file when a finding changes the plan, and add a line to [What changed](#what-changed-while-working).

## Two minutes: the five changes that matter most

**1. A component takes its inputs in one place, each with a plain default.** (works)

```python
# before: a constant under a name that only the source shows, and a demo card to switch off
class Stage(Badge):
    id = "stage"
    shell = False
    ITEMS = (("oak", "Oak"), ("ash", "Ash"))
    value = MorphState("oak")

app.add(Stage)

# after: the editor shows every input
app.add(Badge(items=[("oak", "Oak"), ("ash", "Ash")], value="oak"))
```

**2. A dialog is one line and one function.** (works; the short `bind(Dialog.ask)` is proposed)

```python
# before
class DeleteOrder(Dialog):
    id = "delete_order"
    shell = False
    title = RefState("Delete this order?")
    def on_confirm(self, target):
        orders.delete(target)
        return "Deleted"
button("Delete", **control("delete_order.ask", id=order.id))     # a typing error shows at the click

# after
app.add(Dialog(title="Delete this order?", confirm_label="Delete", on_confirm=delete_order))
button("Delete", **bind(Dialog().ask, id=order.id))              # a typing error shows at the paint
```

**3. A counter without ceremony.** (works on main today, but no page teaches it)

```python
# before, from create-app
def render(self):
    n = int(self.n or 0)
    return div(span(str(n)), button("+1", type="button", **control("hello.inc")), id=self.id)

@action(caps=())
def inc(self):
    self.n = int(self.n or 0) + 1
    return update_with(self, extra_ops=[notify("incremented")])

# after
def render(self):
    return div(self.n, button("+1", **bind(self.inc)), id=self.id)

@action
def inc(self):
    self.n += 1
```

**4. State: two questions, no flag to flip.** (`mark_dirty` is gone in the prototype; `MorphState(shared=True)` is proposed
and was tried out)

| | Whose is it? The visitor's | Whose is it? Everybody's |
|---|---|---|
| **Does the page show it? Yes** | `MorphState(start)` | `MorphState(start, shared=True)` |
| **Does the page show it? No** | `RefState(start)` | `RefState(start, shared=True)` |

A change of a `MorphState` paints. A change of a `RefState` is silent. Both names stay. Today the top right field does not
exist, so shown shared data had to be a `RefState` plus a flag:

```python
# before
lines = RefState([], shared=True)
dirty = MorphState("idle")
...
self.lines = [*self.lines, text]; mark_dirty(self); return update_with(self)

# after
lines = MorphState([], shared=True)
...
self.lines = [*self.lines, text]
```

And a wrong choice is told, in dev: `Chat.lines is shown in render() and changed by Chat.send. A RefState is not painted, and a
reload shows its start value. Write MorphState.`

**5. The two traps that lose or leak data become errors.** (proposed, do this first)

```python
class Cart(Component):
    items = []                          # not declared as state
    @action
    def add(self, sku):
        self.items = [*self.items, sku] # today: works, and EVERY visitor sees this cart
# proposed: TypeError: Cart.items is the same for every visitor. Write items = MorphState([]),
#           or MorphState([], shared=True) if everybody should see it.

class Cart(Component):
    items = MorphState([])
    @action
    def add(self, sku):
        self.items.append(sku)          # today: answer 200, nothing painted, nothing kept
# proposed: TypeError: assign a new list: self.items = [*self.items, sku]
```

## The rules

1. One way. A second way to do the same thing is removed, not kept as an alias.
2. The common case takes one or two lines. The rare case takes an argument, then a subclass, and never a copy.
3. Per visitor is the default. Sharing is said openly, with the same word everywhere: `shared=True`.
4. A mistake fails at the start or at the paint, and the message has the line to write.
5. If a check disappears from the author's code, the framework does it. No default gets weaker.
6. The author can see in the code where a value is kept and who sees it.

## Ten everyday tasks

"Names" are what the author imports and calls. "Rules" are what no error tells.
"Today" was run against `86895a2`, not read from the docs, except where a line says so.

| # | Task | Names / rules today, as taught | Today, shortest correct | Target |
|---|------|------|------|------|
| 1 | Static page | 4 / 2: file name is the class name, `render` gives a fragment | the same | the same |
| 2 | Button and number | 8 / 5: `id`, `int(x or 0)`, `caps=()`, action as text, `return update_with(self)` | 6 / 1: root needs `id=self.id` | 6 / 0 |
| 3 | List with add and remove | 11 / 7: those, `RefState` and `dirty`, a new list and not `append` | 10 / 2 | 10 / 0 |
| 4 | Form with errors | 9 / 3: `post_form`, field name is the argument name, `ValidationError` and not `ValueError` | 9 / 3 | 9 / 0, as errors name the fix |
| 5 | Dialog that confirms a delete | 5 / 5: subclass, `shell`, `title` is a state, action as text, `on_confirm` is a method | 3 / 1 on the branch | 3 / 0 |
| 6 | Table, sorting and pages | 3 / 4: `ROWS`, `COLUMNS`, `shell`, `$` before a column named price; no pages | 1 / 0 on the branch, no pages | 1 / 0 with `page_size=` |
| 7 | Own look | 1 / 2: 5 to 14 `class_*` names found in the source, subclass | inputs on the branch | the same |
| 8 | Per visitor or shared | 3 / 4: what is painted, what a reload keeps, the flag for shared data, the plain attribute | 3 / 3 | 3 / 0 |
| 9 | Sign-in and a private page | 4 / 3: check in the page, check in every action, `return` the `sign_in` | the same | 5 / 1 |
| 10 | Live update to others | not possible with public names of ux-compose | the same | 1 / 1 |

### 1. A static page

```python
from ux_compose import Component, div, h1

class Index(Component):
    def render(self):
        return div(h1("Hello"))
```

Works today and stays. Nothing to add.

### 2. A button that changes a number

```python
from ux_compose import Component, MorphState, action, bind, button, div

class Counter(Component):
    n = MorphState(0)

    def render(self):
        return div(self.n, button("+1", **bind(self.inc)), id=self.id)

    @action
    def inc(self):
        self.n += 1
```

Works today: `id` comes from the class name, a number is a child without `str()`, `@action` without
brackets is the same as `caps=()`, and a changed `MorphState` is painted without a return.
Left to do: `id=self.id` (step 3 below). In the kit the same is `Counter(value=0, step=1)`.

### 3. A list with add and remove

```python
class Todos(Component):
    items = MorphState([])

    def render(self):
        return div(
            ul(*(li(t, button("Remove", **bind(self.remove, text=t))) for t in self.items)),
            post_form(input_(name="text", aria_label="New"), button("Add", **bind(self.add))),
            id=self.id,
        )

    @action
    def add(self, text: str):
        self.items = [*self.items, text]

    @action
    def remove(self, text: str):
        self.items = [t for t in self.items if t != text]
```

Works today. In the kit: `TagsInput(items=[...], on_change=save)`.

### 4. A form with errors

```python
    @action
    def send(self, email: str):
        if "@" not in email:
            raise ValidationError("Not sent", fields={"email": "Not an address"})
```

Works today: the message stands at its field, the typed text stays, and it works without a script.
How ux-valio describes the arguments, so that the `if` goes, is its own plan (values from the browser).

### 5. A dialog that confirms a delete

See the first page. `on_confirm` gets an id that comes from a visitor's request. So the app checks
there that this visitor may delete it, as before. Without `on_confirm` nothing is done and the visitor
is told so. On main the default said "Deleted" and had deleted nothing.

### 6. A table with sorting and pages

```python
app.add(Table(columns=[("name", "Name"), ("total", "Total")], rows=orders_of_this_visitor, on_archive=archive))
```

`rows` may be a function: it is asked at every paint, so it can look at `current_user()` and the data is
never kept in a session. **Proposed:** `page_size=20` in Table itself, off by default. Not a second table
component. For a table that does not fit in memory the app writes the query. Then the function would
need the sort and the page as arguments; wait until an app needs it.

### 7. Own look

```python
Table(class_row="border-b", attrs={"data_testid": "orders"})
```

One keyword for each part, and what you give replaces the default. `attrs` goes on the outer element.
**Proposed:** a theme for all components is CSS (a Tailwind `@theme`), not a Python setting.

### 8. Per visitor or shared

Checked in the source of ux-behavior (`fields.py`, `root.py`, `planes.py`) and by running it:

| Today | Who has it | Change is painted | A reload shows | Kept in |
|---|---|---|---|---|
| `MorphState(start)` | the visitor | yes | the value | the store of the Channel |
| `RefState(start)` | the visitor | no | **the start value** | this process only |
| `RefState(start, shared=True)` | everybody | no | the value | the store of the Channel |
| `MorphState(start, shared=True)` | - | `TypeError`, no such argument | | |
| plain attribute, assigned in an action | **everybody, silently** | yes | the value | this process only |

So `shared=True` exists on `RefState` only, and whoever shows shared data needs `RefState` and a flag. That is why
`mark_dirty` exists.

**What `MorphState(shared=True)` needs.** Little: `Field`, its reading, its writing and the store do not look at the kind.
Tried with `Field(start, plane="session", shared=True)`, which is what the new argument would build:

- *Painting:* the action painted by itself. A second visitor, a reload and a second process had the value.
- *Store:* the record `shared/<id>`, as for `RefState(shared=True)`. One field is written at a time.
- *Lists and dicts* work, with a new value. *Changed in place* is lost, as today, and becomes an error (step 1).
- *An object* that the store cannot keep is refused. The message says `RefState` and must name the kind.
- *Size:* the value itself is not sent, only what `render` makes of it. 20,000 texts of 100 characters added nothing
  to an answer of 4 KB. But they are read from the store again and again: an action took about 300 ms, against 45 ms.
- *Reads:* the check for "changed" reads the record once for each shared field, before and after. Four fields made 9 to 12
  reads for one action. To be fixed with it: read the record once.
- *Which open pages are painted:* only that of the visitor who clicked. Others see it at their next action or reload, as
  today. The live update (task 10) is separate, and `MorphState(shared=True)` is the word that it hangs on.
- *Who may write:* every visitor who can run the action. `shared=True` checks nothing. The guide must say it.
- *Two at once:* `self.votes += 1` reads and then writes, so of two at the same moment one is lost. As today. Stock,
  money and votes that count belong in the app's database.

**Every `RefState` on main, read one by one** (39 of a visitor and 15 shared in the kit):

| What it is | How many | What it becomes |
|---|---|---|
| shown, changed by an action | 24 | `MorphState`. Texts of Dialog, Sheet, ConfirmModal become inputs. `Search.hits` is worked out in `render` |
| never changed | 8 | an input: AlertDialog title and body, `Chart.values`, `CopyClip.text`, `NotifyCenter.items`, `UserMenu` name and email, `ShareSeat.sku` |
| not shown | 7 | stays `RefState`: `Search.req`, `OptimisticList.token`, `SignupForm.attempts`, `Sheet.which`, `PullRefresh._cursor`, `_seq` of Toast and Toasts |
| shared and shown | 14 | `MorphState(shared=True)`: ActivityFeed, Chat, Comments, Feed, Kanban 3, KpiStrip 3, Presence, Shelf, Stats, StockBadge |
| shared and not shown | 1 | stays: `Comments._seq` |

The apps have the same picture: 8 shared, all shown, and `Lab` and `Shop.notice` are shown data of one visitor. `Planes`
shows the difference of the two kinds on purpose and keeps a `RefState` that it paints.

**Where this does not work**

- *Large lists.* The whole value is read and written at each change. Keep the rows in a database, and an id or a page
  number in the state.
- *Secrets.* A password or a code is no state, it is an argument of the action. `RefState` hides nothing by itself:
  what reaches the page is only what `render` writes, for both kinds.
- *Counting failed codes.* It must stay silent, and `RefState` does. But it must not be trusted either: it is gone after a
  restart, and a visitor without the cookie starts again. A limit that protects something belongs in the database or in the
  limits of the Channel. Never in `shared=True`, or one visitor locks out all.
- *Personal data in `shared=True`.* Everybody sees it, and no check can know.
- *A shown value that should be gone after a reload*, such as an error text. Use `notify(...)` or `ValidationError`.
  Neither is kept.

**The dev warning.** Tried on the kit's own tests: `render` notes which `RefState` it reads, an action which one it writes.
10 fields were written. 5 warnings, all right (`Chat.lines`, `MotionBox.hops`, `ProgressMeter.pct`, `Search.hits`,
`Toast.items`), and 5 stayed quiet, all right (`Search.req`, `Sheet.which`, `SignupForm.attempts`, `OptimisticList.token`,
`Toast._seq`). No false alarm.

- It also warns if the action painted by itself, because a reload shows the start value again.
- Cost: one look-up and one entry in a set for each read, in dev only. Nothing in production.
- It can be wrong if `render` reads a value and shows nothing of it, for example for a log line. That is rare, and it
  is a warning, not an error.
- It misses a change in place, which step 1 turns into an error, and in `serve dev` an action in a process that has
  not painted the component yet. Then it has to paint once to know, only if a `RefState` changed.
- It must come after `MorphState(shared=True)`. Before that, it would ask shared data for something that does not exist.

`UiState`, `PrefState` and `KeepState` of ux-behavior are three more names for `MorphState(backend=...)`. ux-compose does not
export them and no component uses them. They go.

### 9. Sign-in, and a page for signed-in people

Today the page and every action each call `current_user()`. A forgotten one in an action is silent.
**Proposed:**

```python
class Desk(Component):
    signed_in = "/login"     # the page goes there; every action of this class refuses
```

The framework then checks before `render` and before every action, also in another tab after a sign-out.
Which rows a user may see stays the app's own check, and the guide has to say so. `sign_in(...)` without
`return` does nothing today, without a word: raise when an action ends and its answer was dropped.

### 10. A live update for others

ux-channel has the parts (push topics, tickets, painting for nobody). ux-compose has no name for them, so
an app would import ux-channel, which its own rule forbids. **Proposed:** no new name. If a
`MorphState(shared=True)` changes, the open pages that show it get it again. Two ways, to be decided with a design of its own:

- send the finished HTML, painted for nobody. Cheap, but a component that also shows a visitor's own
  `MorphState` or `current_user()` must be refused, or everybody loses their own part;
- send only "changed", and each open page fetches its own paint. Nothing of one visitor can reach
  another, by construction. One request for each open page. **Recommended**, with a limit on how often.

## What the author has to remember today

| Thing | Verdict | How |
|---|---|---|
| `mark_dirty`, `dirty` | goes | `update_with(self)` paints everything. None of the 68 calls in the kit was needed |
| `return update_with(self)` | only for motion | a changed `MorphState` is painted already. Also paint when a notice is returned (step 2) |
| `id = "..."` | already optional | the class name is the default. Write it for a second one of a kind |
| `id=self.id` on the root | the framework does it | if the root has none, set it. Today the action runs and the page never shows it (seen in a browser) |
| kinds of state | two names, two questions | table on the first page; a warning for a wrong choice |
| `caps=()` | goes from the text | `@action` is the same. A right is written: `@action(caps=("items.delete",))` |
| `int(self.n or 0)`, `str(...)` | never needed | a `MorphState(0)` gives an `int`, and tags take numbers |
| `type="button"` | keep | a button in a form submits without it. That is HTML |
| `input_`, `label_`? | keep `input_` | only for names that Python has. `input(...)` gives a poor error: see below |
| `html_for`, `data_x`, `aria_x` | keep | one rule: underscore for dash, `className`, `html_for`. A wrong one should fail (step 5) |
| action as text | goes | `bind(method)` only |
| `app.add(X)` for a component of another file | keep | it is the list of what the app accepts from a browser. The error has the line already |

## Mistakes, and what the author sees today

"Silent" is the worst answer, so those come first in the steps.

How they are reported, as discussed with the work on the error screen of `serve dev` (`feat/dev-screen`): what must stop is an
exception, with the fix in the message or in `add_note`. What need not stop is a standard warning at the app's own line, in
dev only. After an action has ended no line of the app is on the stack, so the `RefState` warning takes the line of the action
(`warnings.warn_explicit`). The text has names, never a value.

| Task | Mistake | Today | Should be |
|---|---|---|---|
| 1 | `div(clasName=...)` | silent, attribute in the page | error with "did you mean className" |
| 1 | `render` without `return` | silent, empty page | error: `Index.render() returned nothing` |
| 1 | `render` returns a list | clear error | add "wrap it in div(...)" |
| 1 | `input(...)` for `input_(...)` | `input() takes no keyword arguments` | Python's own; doctor can say it |
| 1 | class name is not the file name | clear error, names the file | fine |
| 2 | value in a plain attribute | **silent, all visitors share it** | error, see page one |
| 2 | no `id=self.id` | silent, the page never changes | set by the framework |
| 2 | `onclick=self.inc` | silent, `<BoundAction ...>` in the page | error: write `**bind(self.inc)` |
| 2 | `bind(self.inc())` | `requires an @action method, got NoneType` | add "without the brackets" |
| 2 | no `@action` | `requires an @action method, got method` | add the name and "put @action above it" |
| 3 | `self.items.append(x)` | **silent, lost** | error, see page one |
| 3 | changed a shown `RefState`, returned nothing | silent, not painted | the dev warning names the field and `MorphState` |
| 3 | returned `notify(...)` after a change | silent, not painted until a reload | paint as well |
| 3 | `bind(self.remove, idd=1)` | clear error | fine |
| 3 | two components with one id | silent, the last one wins | error in `app.add` |
| 4 | `form(...)` for `post_form(...)` | silent, no error messages and no way without a script | error in dev: a submit button with `bind` in a plain `form` |
| 4 | field without `name` | silent, the value never arrives | error in `post_form` |
| 4 | `ValueError` for `ValidationError` | 500, "internal error" | the log says "raise ValidationError(...) to show it" |
| 4 | `fields={"emial": ...}` | silent, only the general message | error in dev |
| 4 | field name is no argument | 422, not in the page | error at the paint: the form knows both |
| 5 | not added to the app | clear error, has the line | fine |
| 5 | `Dialog(title=...)` in the page | clear error, has the line | fine |
| 5 | `bind(Dialog.ask)` | **wrong name `Dialog.ask`, dead click** | works (step 4) |
| 5 | forgot `on_confirm` | was: said "Deleted" | now: says that nothing was done |
| 5 | `on_confirm` trusts the id | silent | only the app can know; the docstring says it |
| 6 | a row with too few cells | `IndexError` | the row's key and the two counts, at the start |
| 6 | rows as dicts | `not enough values to unpack` | the same error |
| 6 | `rows=load()` for `rows=load` | silent, old data for ever | cannot be known. The docstring says it |
| 6 | personal rows given as a list | silent, everybody sees them | cannot be known. The docstring says it |
| 6 | `sort="nmae"` | silent, not sorted | the same error |
| 7 | `className=` for `class_name=` | clear error, "did you mean class_name" | fine |
| 7 | a class of Tailwind that is built from parts | silent, no style | in the Tailwind guide |
| 7 | `title = "x"` in a subclass | silent, the default of the input wins | error (step 2) |
| 7 | expects a class to be added, not replaced | visible at once | fine |
| 7 | `attrs={"id": ...}` | `multiple values for keyword argument 'id'` | fine |
| 8 | a shown value in a `RefState` | silent: painted now, gone after a reload | the dev warning |
| 8 | a set or an object as a state | 500, "internal error" | the log names the field and the kinds that work |
| 8 | expects others to see a change at once | silent | task 10 |
| 8 | `total` kept as a second state | silent, goes stale | in the guide: work it out in `render` |
| 8 | personal text in shared state | silent | cannot be known. The guide says it |
| 9 | no check in an action | **silent, open to everybody** | `signed_in` |
| 9 | `sign_in(...)` without `return` | silent, not signed in | error |
| 9 | the user object for the id | 500, "internal error" | the log says "give the id" |
| 9 | a right in `caps=` taken for a check of the user | silent: **the page gives that right to whoever sees the button** | in the guide; `signed_in` |
| 9 | an id from the browser taken for the user | silent | in the guide |

Task 10 has no list, as there is nothing to use yet.

## In comparison

- **React / Next:** inputs as arguments with defaults is the idea taken from there. A client list is also changed
  by a new list, and `items.push` is lost there too; React says nothing, we can. Not taken: hooks, client and
  server components, memo.
- **Svelte:** `count += 1` paints. We have that already. Not taken: a compiler.
- **Phoenix LiveView:** closest. State per visitor is the only default, and a crash message names the
  line. Its `PubSub` sends "changed" and each view paints for itself, which is the recommendation in task
  10. It pays with one process and one socket for each visitor; we keep the state in a store.
- **htmx:** fewer concepts for one button. But the author writes the route, the target and the check of the
  sender by hand. Here the Cap and the target come from `bind`.
- **Where we are worse:** more names in the import line than all four; and until task 10 no live update.

## Steps, by value against effort

| Step | What | Where | Effort | Value |
|---|---|---|---|---|
| 1 | An action cannot assign an undeclared attribute; a `MorphState` changed in place raises | ux-behavior, ux-compose | small | stops a leak and a loss of data |
| 2 | A notice paints as well; a returned text is a notice; an input shadowed by a subclass raises; two components with one id raise | ux-behavior, ux-compose | small | five silent mistakes |
| 3 | `id` on the root; error for a `render` that gives nothing | ux-compose | small | a button that seems dead |
| 4 | `bind(Dialog.ask)` on a class; `control`, `.ui` and text in `bind` go | ux-behavior, ux-compose | small, then wide | one way |
| 5 | Unknown attribute names fail with the nearest name (`data_*`, `aria_*` and custom elements free) | ux-dom | small | every page |
| 6 | Explicit inputs for all 134 components, no arrange, no demo card | ux-components | large, in batches | what the owner asked for |
| 7 | `create-app`, PATH and UI teach the short form | ux-compose | small | the first ten minutes |
| 8 | `MorphState(shared=True)`, one read of the record; then 14 + 24 + 8 fields as in task 8; then the dev warning | ux-behavior, then the batches of step 6 | small, then with step 6 | the hardest question of a beginner |
| 9 | `signed_in` | ux-compose | medium, needs a security review | a forgotten check |
| 10 | Live update of `MorphState(shared=True)` | ux-compose, ux-channel | large, design first | new ability |

**Advised against**

- Finding the changed `RefState` with a snapshot, to keep it: then `RefState` would no longer mean silent. Warn.
- New names for the kinds (`State`, `SharedState`): next to them `RefState` would be harder to tell, not easier.
- A list type that notices `append`: hides when the store is written, and nested lists still fail. Raise.
- Adding a component to the app when a page shows it: the process that runs the action may never have
  painted that page, so clicks would work or not by chance.
- `Component` functions with hooks next to classes: a second way.
- `**attrs` in a component: a typing error would become an attribute.
- Taking the user check off `on_confirm`: the framework cannot know who owns an order.
- Changing all 134 components in one pull request: nobody could review it.

---

## The design of inputs (works)

- **Inputs are parameters of `__init__`**: typed, default in the signature, kept on `self` under the same name.
  `render(self)` takes nothing. Not parameters of `render`, because an action needs them too: `choose`
  checks the key against `items`, and the paint after a click has nobody who would pass them again.
- **All components are classes.** Only DescriptionList and Separator have no state and no action; two of 134
  do not pay for a second way.
- **Defaults are neutral** ("One", "Two", "Three", "Title") and cannot be changed by a page (tuples). What the app
  gives is used as it is, also an empty list.
- **Content** (`str`, a tag or a component) is the type of every input that is shown. Text is escaped.
- **Different for each visitor:** give a function (`rows=my_rows`) or a component (`body=Login()`).
- **`on_...` functions do the work of the app.** A text that they return is a notice. `None` does nothing and says so.
- **Look:** `class_name` for the outer element, `class_<part>` for the others, `attrs` for the rest of the outer one.
- **Names are the same everywhere:** `items`, `value`, `label`, `title`, `body`, `empty`, `trigger`, `key`, `on_change`.
- **ux-valio** is not used here. It checks fields of a class, and would take the defaults out of the signature. Its
  place is the values that come from a browser.

`tests/unit/test_component_inputs.py` in ux-components holds these rules for every class in its list `DONE`.

## Map

### arrange, `shell`, `_SEAMS`

- **ux-components, `src/ux_components/`:** 81 files import `ux_compose.arrange`; 80 have `_SEAMS`, 13 of them empty; 78 use
  `wrap_in_card`, 29 `build_heading`. Tests: `test_kit_arrange.py`, `security/test_kit_slots.py`,
  `integration/test_panel_content.py`, `test_components_structure.py:74-95`, `unit/test_kit_contract.py`.
  Docs: README (Popover with `TRIGGER`), `__init__.py`.
- **ux-compose, code:** `src/ux_compose/arrange.py`, `component.py` (`_param_init`, the loop over `_SEAMS`),
  `cli/copy_component.py:28`, `doctor.py:378-430` (reads `content()`).
- **ux-compose, apps:** `apps/pulseboard/components/*.py` (11 copies), `widgets.py`, `surround.py:38`.
- **ux-compose, tests:** `test_arrange_slots.py`, `test_component_params.py:72-85`, `test_cli_add.py:30-96`,
  `test_no_deprecations.py:58`, `test_source_locks.py:156,268-298,395-398,644`, `test_pulseboard_board.py:43`, and in
  `security/` `test_constructor_slots.py`, `test_render_slots_per_render.py`, `test_state_backed_slots.py`.
  The three in `security/` keep their question ("does one visitor see another's value") and lose `_SEAMS`;
  `security/test_constructor_inputs.py` asks it for the new way.
- **Docs:** `AGENTS.md:39-41`, `docs/ARCHITECTURE.md:63,103-119,146`, `docs/guides/UI.md` ("A component inside a
  dialog"), `docs/specs/component-params-placeholders.md`.
- **Texts that stay as inputs:** title and body of Dialog, AlertDialog, Sheet, Popover, HoverCard, EmptyState, Hero, CTA,
  Banner, Newsletter, PricingSection, FeatureGrid; Login's four texts; Plans' group name. Kickers and ledes go.

### Wiring by text

- **ux-components:** `act("...")` 139 (one takes its action from a list: `palette.py:39`), `control("...")` 15
  (`autosave:49 checkoutflow:53 comments:88 confirm:49,67 confirmmodal:46,68 coupon:56 inlineedit:34 limitednote:47
  otpgate:53 passwordfield:50 search:53 signupform:45 wizard:43`). All but the palette name a method of the same class, so
  `bind(self.x)` fits. The palette takes bound methods in its list.
- **ux-compose, code:** `component.py` (`Component.control`), `app.py` (`App.control`), `helpers.py` (`control`, text in `bind`),
  `author.py` (`act`, and the message of `post_form`), `scaffold.py:180,201-202,744`. `wire/caps.py` (`control_attrs`) stays, it
  mints.
- **ux-compose, apps:** pulse 14, atelier_shop 5, of which `shop.py:318` names another component (`cart.add`).
- **ux-compose, tests:** `control(` 23, `app.control` 9, text in `bind` 4: `test_control_cap_mint`, `test_control_attr_names`,
  `test_wire_trust`, `test_live_client`, `test_morph_strings_sanitized`, `test_offline_cart`, `test_documented_public_api`,
  `test_architecture_public_api`.
- **Docs:** README, START_HERE, AGENTS, HOST, PATH, SNIPPETS, TAILWIND, TESTING, UI, host.md, and ADR 0004, which
  says that `control()` stays and needs a line that replaces it.
- **Where `bind` does not fit today:** `bind(Class.action)` gives a wrong name without an error, because
  `ActionMethod.__get__` of ux-behavior drops the class. `bind(Class().action)` is right.
- **A loss to know about:** `act` puts each button in a form of its own, so it works without a script. A plain `bind` button
  does not. Only `post_form` does.

### `ux_compose.author`

| Name | Uses in the kit | Uses in ux-compose | What happens |
|---|---|---|---|
| `mark_dirty`, `dirty` | 68 calls, 283 lines | `apps/pulseboard/widgets.py:403,513`, `apps/pulse/routes/shop.py`, UI.md:326-369 | go |
| `act` | 139 | `apps/atelier_shop/routes/shop.py:221-222`, HOST.md, ADR 0004 | goes: `button(..., **bind(...))` |
| `field`, `status` | 9, 5 | `test_pulse_feature_matrix.py:242-244` | go: `input_`, `p(role="status")` |
| `optional_plan`, `_fade`, `_slide` | 6, 1, 2 | HOST.md | go: `scene(name).enter(target, rise.enter())` |
| `post_form` | 26 | atelier_shop 3, `test_form_door.py` | stays, moves to a module of its own, public in `ux_compose` |

`mark_dirty` was never needed to paint, only to paint without a return. 97 of the 112 places return `update_with(self)`, which paints
anyway, and so do the callers of the others. `test_a_changed_ref_state_is_painted_without_a_mark` has the three kinds, a
second visitor and a second process. A form cannot take the method itself (`post_form(self.save, ...)`), because the button
has to carry the Cap.

### Things done in two ways

| What | Ways now | Keep, and why |
|---|---|---|
| Imports | `ux_compose`, `ux_compose.component`, `ux_compose.author`, `ux_compose.arrange` | `ux_compose`: a copied file then names one package |
| Forms | `post_form` 23 files, `act` as a form | `post_form`: works without a script |
| End of an action | `update_with(self)` 271, `None` in 12 files | `None`; `update_with` for motion or a notice, until step 2 |
| Painting again | `dirty` as tick/tock, a/b, idle | none |
| Notices | `notify` in 106 files, mostly the name of the key | only what the app returns |
| Function of the app | 14 names: `on_act on_add on_archive on_choose on_confirm on_finish on_join on_pick ...` | `on_change` for a value, `on_<action>` for a deed |
| One item | `sku`, `key`, `value`, `id` | `key`; `id` only in Dialog, where the app names a thing of its own |
| Typed text | `set_field(field=, value=, <name>=)`, named arguments | the field's own name, one argument |
| Icons | svg 3 files, characters 13 | characters with an `aria-label`, svg where there is none |
| Selected look | two class strings, Tailwind `aria-pressed:` | the variant: look and meaning cannot differ |
| Class names | 140 names, `class_btn_ghost`, `class_x`, `class_sr` | `class_name` and `class_<part>` |
| Old CSS | `btn-*`, `widget`, `kicker` in the 54 examples | Tailwind, as the copied file has no stylesheet |
| Own content | `content()`, a subclass, a render slot | an input of the type `Content` |
| Two components for one thing | Dialog, AlertDialog, Confirm, ConfirmModal; Table, DataTable; Toast, Toasts; Breadcrumb, Breadcrumbs; Otp, OtpGate | one each. A list for the owner, before their batch |

## Pull requests, in order

The kit pins a commit of ux-compose, and ux-compose does not know the kit.

1. **ux-compose, only additions:** `Content`, the fix in `post_form`, this plan. Then steps 1 to 4 (without removals).
   Steps 1 and 2 change ux-behavior first, then the pin.
2. **ux-components:** new pin, then batches of about 12 components that look alike: choosing (Badge, ToggleGroup, Tabs ...),
   panels, lists and tables, fields, pages, then the 54 examples. Each batch: inputs, `DONE`, README, catalog, no
   `control`/`act`/`dirty`. Merge `origin/limit-visitor-text` and `origin/otp-refuses-by-default` first. For
   `dialog.py` take the file of this branch: it keeps the 200 characters and takes only the id.
3. **ux-compose, removals:** `arrange.py`, `_SEAMS`, `control`, text in `bind`, the rest of `author.py`; pulseboard, pulse,
   atelier_shop, create-app, docs; tests that refuse the old forms.
4. **ux-components:** last pin, and the test that nothing of the old is imported.

## What changed while working

- **Parameters of `render` became parameters of the constructor.** The first idea lost the inputs at the first click.
- **Dialog's `target` is a `MorphState`.** As a `RefState` it was gone after a reload, while the dialog was still open.
- **A leak on main, found by a test:** a field that an app makes once and gives to `post_form` kept what one visitor had typed
  and showed it to the next. Fixed on this branch.
- **`mark_dirty` can go now, and its reason goes with `MorphState(shared=True)`.** Until then `return update_with(self)` paints shared
  data. The first note here said that the framework needs no change; for shared data that was wrong.
- **The names of the states stay.** The first plan had `State` and `SharedState`. The owner: no confusion with `RefState`. What was
  missing is not a name but the fourth field of the table, `MorphState(shared=True)`.
- **The counter is short already.** So the first work is on what is taught and on the silent mistakes, not on new syntax.
- **A plain attribute that an action assigns is shared by all visitors.** This went to the first step.
- **TagsInput** no longer changes a name to small letters, and says why it refuses one. It is longer than before (123 to 151
  lines), as eleven texts and looks became inputs.

## Decisions for the owner

1. `MorphState(shared=True)` as described, before the batches?
2. `signed_in = "/login"` on the class: this way, or a function around the page?
3. Live update: each page fetches its own paint (recommended), or one paint for all?
4. Two components for one thing: which of each pair stays?
5. Parameters of `render` for components that an app writes (`Tabs(items=...)` with `render(self, items)`): remove as well, so
   that there is one way? Recommended, but `routes/[title].py` needs them for its address.
6. The rights `items.delete` and `items.archive` keep their names?
