# Less to remember: inputs, state and actions

> **Status:** the owner said yes to this for all components on 2026-12-30. The prototype is on the branch
> `feat/explicit-inputs` in ux-compose and ux-components. [Work in progress](#work-in-progress) has the branches.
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

**2. A dialog is one object and one function.** (works, tested with two dialogs and two visitors)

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
ask_delete = Dialog(id="ask_delete", title="Delete this order?", confirm_label="Delete", on_confirm=delete_order)
app.add(ask_delete)
button("Delete", **bind(ask_delete.ask, id=order.id))            # a typing error shows at the paint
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
| 5 | `bind(Dialog.ask)` | **wrong name `Dialog.ask`, dead click** | error: bind the object that was added |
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
| 4 | Bind by the object that was added, `id=` for every component; `control`, `.ui` and text in `bind` go | ux-behavior, ux-compose | small, then wide | one way |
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

> **Changed by the owner on 2026-12-31:** a component has no `__init__`. Its inputs are the typed parameters of `render(self, ...)`, with
> defaults. CSS classes stand directly at their tags, and only `class_name` comes from outside. `classes={...}`, `class_<part>` and
> `known_parts` go away. The prototype is Badge, Switch and Table. What this section says about `__init__` and `classes` is
> how it is on main until then.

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
- **Look:** `class_name` for the outer element, `attrs` for the rest of it. The default classes of the others stand in `render` at
  their tag, and `classes={"panel": "..."}` replaces them by name (the owner, 2026-12-30; before it was `class_<part>`).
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
| Class names | 140 names, `class_btn_ghost`, `class_x`, `class_sr` | `class_name` and `classes` |
| Old CSS | `btn-*`, `widget`, `kicker` in the 54 examples | Tailwind, as the copied file has no stylesheet |
| Own content | `content()`, a subclass, a render slot | an input of the type `Content` |
| Two components for one thing | Dialog, AlertDialog, Confirm, ConfirmModal; Table, DataTable; Toast, Toasts; Breadcrumb, Breadcrumbs; Otp, OtpGate | one each. [The list](#components-that-do-the-same-for-the-owner) |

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

### Step C: what the new ux-components change in this repository

Searched on main 47f4fb03 for `ux_components`, the renamed actions, the old constants, `shell`, `content()` and `on_act`. The commit of ux-components is
in one place, `.github/workflows/ci.yml:13`. No template of create-app and no example uses a component of the package.

**Together with that commit, or the CI is red**

| Where | What |
|---|---|
| `.github/workflows/ci.yml:82` (used in 89, 93, 100) | It looks for `grid-area:card` as "a class of Badge". Badge has no card any more. `.min-h-8` fits: Badge has it, the templates of create-app have not |

**Teaches what no longer works**

| Where | What |
|---|---|
| `docs/guides/UI.md`, `SignIn(Dialog)` (about 109-145) | `SignIn(Dialog)` with `shell`, `title = RefState(...)` and `content()`. The `title` raises and names the fix. `shell` and `content()` are ignored without a word: the dialog would show "Body" and a confirm button. Now `Dialog(title="Sign in", body=Login(), trigger="", confirm_label="", id="sign_in")`; line 110 is `**bind(sign_in.ask)` |
| `src/ux_compose/doctor.py:347`, `:378-440` | The warning about one component in two panels reads only `content()`. With `body=` it finds nothing. Read `body=` as well, or drop it: the page itself raises and names both |
| `tests/unit/test_two_panels.py:21-40`, `:142-190` | Tests of that warning, with panels made by hand. They stay green and test the old form |
| `docs/ARCHITECTURE.md:207` | "in the `content()` of two panels" |
| `src/ux_compose/cli/copy_component.py:157-164` | The note for `add toast --page` names `toast.push` and its `message`. Both are still there in batch 2; read it again then |
| `src/ux_compose/cli/copy_component.py:28`, `docs/ARCHITECTURE.md:63` | "Copies keep the import of `arrange`": true until the last batch |

**Looked at, works:** `tests/integration/test_one_page_with_every_library.py:51` (`class Ask(Dialog): id = "ask"`; the three ids that it clicks are there, tried without a browser),
`copy_component.py:165-174` (`--page` writes a subclass with an `id` only), `apps/nook/README.md:58-59`.

**Later, with the Login of batch 8:** `docs/guides/SIGN_IN.md:101-150`, `tests/feature/test_sign_in_guide.py:20-50` (a card made by hand after the old one),
`tests/integration/test_one_page_with_every_library.py:41-48`.

**With the removal of `arrange.py`, not with the commit above:** the copies in `apps/pulseboard/components/` (avatar badge emptystate feed progress rating skeleton
slider stats themeswitch timeline), their subclasses in `apps/pulseboard/widgets.py`, `apps/pulseboard/surround.py`, `src/ux_compose/component.py`, `docs/specs/component-params-placeholders.md`, and the tests
`security/test_constructor_slots.py`, `security/test_render_slots_per_render.py`, `security/test_state_backed_slots.py`, `test_arrange_slots.py`, `unit/test_component_params.py`,
`unit/test_cli_add.py`, `unit/test_pulseboard_board.py`, `unit/test_source_locks.py`. The copies keep working until then: they do not import the package.

**The one silent case is an old subclass.** A constant (`TITLE = ...`), `shell` or a method `content()` on a subclass of a new component does nothing and says nothing;
a name that is an input raises. No user has such a class yet.

## What changed while working

- **Parameters of `render` became parameters of the constructor.** The first idea lost the inputs at the first click.
- **Dialog's `target` is a `MorphState`.** As a `RefState` it was gone after a reload, while the dialog was still open.
- **`post_form` changed a field that the app keeps.** It has a fix of its own, `fix/form-keeps-typed-text`.
- **`mark_dirty` can go now, and its reason goes with `MorphState(shared=True)`.** Until then `return update_with(self)` paints shared
  data. The first note here said that the framework needs no change; for shared data that was wrong.
- **The names of the states stay.** The first plan had `State` and `SharedState`. The owner: no confusion with `RefState`. What was
  missing is not a name but the fourth field of the table, `MorphState(shared=True)`.
- **The counter is short already.** So the first work is on what is taught and on the silent mistakes, not on new syntax.
- **A plain attribute that an action assigns is shared by all visitors.** This went to the first step.
- **An action that returned only a notice did not paint.** So `return notify("Saved")` left the old number on the page, also in the
  first example of the README of ux-behavior. With `fix/notice-paints` an action needs `update_with` only for motion.
- **`id` is given by name.** As the first argument, `Tasks("milk")` would have made a component with the id "milk", without a word.
- **Forms with rules:** a rule that depends on an input (`max_items`) stands in the action, as the form class is fixed before the
  component exists. Open: the texts of a form class are no inputs of the component; the app gives them with `message=`.
- **TagsInput** no longer changes a name to small letters, and says why it refuses one. It is longer than before (123 to 151
  lines), as eleven texts and looks became inputs.

## A component is bound by the object that was added

The question was whether this can be the one way, with `id` as an ordinary input. **Yes.** It ran with two dialogs on one page
over HTTP: the button of one opened only that one, with its own `id=`, and a second visitor saw neither open.

```python
# components/ask_delete.py
ask_delete = Dialog(id="ask_delete", title="Delete this order?", on_confirm=delete_order)
# the app file
app.add(ask_delete)
# the page: the same object is shown, and its action is bound
div(button("Delete", **bind(ask_delete.ask, id=order.id)), ask_delete, id=self.id)
```

| Point | Finding |
|---|---|
| Caps | Nothing changes. A Cap is made at the paint for the name `ask_delete.ask`, and the name comes from the object |
| Two processes of `serve dev` | Each imports the file and has its own object. They meet in the id and in the store, never in the object |
| A component made per request | Refused. It is not in the app, so its button would be dead. `bind` now says so at the paint |
| Second one without an `id` | Refused by `app.add`: two components have one id |
| A dash in the id | Refused by `app.add` with "my_box, not my-box", since an action name takes letters, digits and `_`. So `ask_delete` |
| `ask(id=...)` next to `Dialog(id=...)` | Two meanings of one word, in two places. It works. If it confuses, rename the argument of `ask` to `key` in the batch |
| Where the object lives | In a module of its own. If it is made in the app file, the page has to import the app, which imports the page |
| Module variable | One object for all visitors, as `app.add(Dialog)` always was. So `on_confirm` and the inputs must not hold data of one visitor. The state does not live on it |

`Counter()` without arguments keeps its meaning in a page and in `bind`: the one that the app has. It is for a component that
exists once, such as a routed page. `bind(Dialog.ask)`, on the class, raises.

## A tag has one parent

Found while looking for other places like the leak in `post_form`. In ux-dom a tag moves: put into a second tree, it leaves the
first. So a tag that an app makes once (`title=h2("Hello")` as an input, or a class attribute) belongs to the page painted last. If
two paints overlap, the first page can lose that piece. Nothing of a visitor is shown to another; something is missing.
Shown with two trees in one thread, not yet under load. ux-dom cannot copy in general, since `with` blocks rely on the move.
**Fixed for inputs** in `feat/component-inputs`: `render` runs on a copy of the component, and that copy now gets its own copy
of each tag it was given, also of one in a list or dict. Not covered: a tag in a module variable or class attribute that
`render` uses itself. So make such a tag in `render`, or give it as an input.

## Components that do the same (for the owner)

Of 134 components, 24 repeat another one. Mostly it is one of the 54 example modules next to a styled one. The batches
convert the one in the first column and do not touch the others. Nothing is removed without the owner's yes.
What the others can do and the first one could not goes into the first one: see [Better components](#better-components).

| Stays | Repeats it | What the other one has that is really different |
|---|---|---|
| Dialog | AlertDialog | `role="alertdialog"`, and a click beside it does not close it. Needs an input of Dialog, or it stays |
| | Confirm | a click beside it does not close it. Otherwise fixed texts |
| | ConfirmModal | title and body come from the button, so from the browser. Other right: `orders.confirm` |
| Table | DataTable | several rows can be selected and archived together. Table would need that |
| Toast | Toasts | motion when one comes in. No button to dismiss one |
| Breadcrumb | Breadcrumbs | the path is state and can grow. In Breadcrumb it is fixed and only the end moves |
| Otp | OtpGate | a demo with a code that stands in the source. No limit on tries |
| Switch | Toggle | nothing |
| ThemeSwitch | Theme | chooses a language, in spite of its name |
| Slider | SliderField | a name for the range next to the number |
| Progress | ProgressMeter | phases: idle, running, done |
| DatePicker | DateField | names such as "this week" for a date |
| FileUpload | FileDrop, Attachment | "clear all" in FileDrop. Attachment: nothing |
| Command | Palette | nothing. Shortcuts is alike but shows keys, so it stays for now |
| SearchBar | Search | drops an answer that comes too late |
| Dropdown | OverflowMenu | the button is a "..." |
| ToggleGroup | ChoiceGroup | has checkboxes as well |
| MultiSelect | Chips | shows the chosen ones as chips |
| Feed | ActivityFeed | loads more |
| Banner | OfflineBanner | two texts for on and off. It does not notice a lost connection by itself |
| Stats | KpiStrip | three fixed numbers |
| EmptyState | EmptyRetry | phases: loading, error, ready |
| FormLayout | SignupForm | counts tries, and has the right `account.create` |

Not doubles, though they look alike: Pagination and Pages (pages against "load more"), Combobox and Typeahead and Select, Comments and
Chat, Calendar and DatePicker, Alert and Banner, Badge and ToggleGroup, Login and SignupForm.

## Batches

105 components, and no component is in two batches. Every batch: inputs, `id`, `MorphState(shared=True)` where data is shared
and shown, no `control`/`act`/`dirty`/arrange, docstring, tests, a look.

| Batch | Components |
|---|---|
| 1 choosing (11) | togglegroup select tabs switch rating themeswitch stepper accordion pagination breadcrumb multiselect |
| 2 floating (12) | sheet actionsheet popover hovercard tooltip dropdown contextmenu menubar navmenu usermenu fab toast |
| 3 page sections (12) | hero cta featuregrid footer testimonials logocloud plans pricingsection banner alert emptystate card |
| 4 layout (12) | navbar sidebar bottomnav appshell toolbar resizable scrollarea masterdetail carousel fieldset separator descriptionlist |
| 5 data (13) | avatar stats chart progress skeleton timeline feed tree diff mockup countdown calendar datepicker |
| 6 shop and lists (12) | kanban reorderlist optimisticlist wishlist comparetray stockbadge liveorder shopview shelf shareseat undosnack questionnaire |
| 7 rest (11) | settings motionbox planes presence copyclip lightbox consent shortcuts notifycenter pages pullrefresh |
| 8 forms (10) | login newsletter otp formlayout searchbar filterbar fileupload colorpicker spinbutton slider |
| 9 forms (12) | combobox typeahead command chat comments coupon inlineedit limitednote passwordfield autosave wizard checkoutflow |

Done in the prototype: badge counter dialog table tagsinput. 8 and 9 wait for the form class of ux-valio.

**What two batches would both touch, and how it is avoided** (in the pull request with the recipe, before batch 1):

- `catalog.py`, `_ports.py`, `__init__.py`, README: a batch does not touch them. Checked for the five of the prototype.
- `examples/catalog.py`: each component's example moves to the test of that component.
- 27 test files name components, and 11 of them name components of several batches (`test_kit_user_data_morphstate.py` has 43).
  A batch writes `tests/components/test_<name>.py`. The common tests leave out a file that is converted, and the last
  batch deletes what is empty.
- The list of files still to do has a heading for each batch, with the names of a batch together. So two
  batches never change lines next to each other, and git merges them.

## Seeing the look

The laptop has no Tailwind CLI, and it is not to be downloaded. ux-components #7 adds a CI job for it: an app with a page for each
component that the pull request changes, `uxcompose build` with the pinned Tailwind, and three pictures of each (narrow, wide, after a
click on its first button) as an artifact. The log names each class without CSS. Whoever reviews the batch looks at them.
It lands after ux-components #2, as the ux-compose pinned before does not compile the classes of an imported component.
Of two doubles with one id (Table and DataTable, Progress and ProgressMeter, Slider and SliderField) it shows one.

## Arrow keys

Decided: radio groups become native `<input type="radio">`. One helper in the client of ux-channel serves tabs, lists, menus, the row of menus and the toolbar.
Moving never sends a request.

- **Radio groups:** ux-components #14, on top of #11: Rating, ThemeSwitch, ToggleGroup, and `radios()` for all. Plans follows when #13 and #14 are together, and
  the radio groups of batches 5, 6 and 8 use it from the start. Two things a real browser showed: a radio needs `data-channel-on="change"`, as Channel takes a
  click for itself, and an id, or the focus goes to the first one after a paint.
- **The rest:** ux-channel #466, in review. When it is pinned, one small PR for all: each element with the role `menu`, `menubar`, `listbox`, `tablist` or
  `toolbar` gets `data-channel-keys`, also a menu inside a menubar. Each item gets the id `<id>-item-<key>` and no `name`. Without an id Channel takes all items for one control and drops a
  second click within 280 ms, so two quick ticks in MultiSelect can lose one. That is read in its code; test it there with two quick ticks.
- **Dropdown** is a `listbox` that opens like a menu. It keeps a value, so it stays one. If its items are commands, it is a Fab or a ContextMenu.

After the patterns of the APG (from memory, to check against its pages before writing). Today nothing here handles an arrow key, and Tab
reaches each option, so everything works from the keyboard, but with more presses.

| Pattern | Components | Moves the focus | Chooses |
|---|---|---|---|
| Radio group: `radiogroup`, `radio` | togglegroup rating themeswitch plans; to convert: timeline resizable filterbar colorpicker questionnaire | All four arrows, round at the ends | The move itself. Space, if none is chosen |
| Tabs: `tablist`, `tab` | tabs; to convert: login | Left and right, round. Home, End | Enter or Space |
| List that opens: `listbox`, `option` | select multiselect | Opening goes to the chosen option, or the first. Up and down, no round. Home, End, a letter | Enter or Space. In multiselect the list stays open |
| Field with a list: `combobox`, `listbox` | combobox command typeahead | The focus stays in the field. Up and down move `aria-activedescendant` | Enter. Escape closes |
| Menu of actions: `menu`, `menuitem` | dropdown fab contextmenu | Opening goes to the first. Up and down, round. Home, End, a letter | Enter or Space. Escape closes and goes back to the button |
| Row of menus: `menubar` | menubar | Left and right between the menus, down into one, then as above | As above |
| Toolbar: `toolbar` | toolbar | Left and right. Home, End | Nothing: each button has its own Enter and Space |
| Tree: `tree`, `treeitem` | tree | Up and down over what is visible. Right opens or goes in, left closes or goes out. Home, End, a letter | Enter |
| Grid of days: `grid`, `gridcell` | calendar datepicker | Left and right a day, up and down a week, Home and End in the week, Page Up and Page Down a month | Enter or Space |

**Nothing to do:** accordion, pagination, stepper, table, breadcrumb and testimonials are plain buttons and links. Navmenu, usermenu and navbar are menus of
links: plain links, reached with Tab, without `role="menu"`. Searchbar shows results that nobody can choose: a plain list, no `listbox`.
Slider is an `<input type="range">` and has its keys from the browser.

**One helper can do six rows:** radio group, tabs, list, menu, row of menus and toolbar are the same thing with four answers: which role
holds, which role is inside, which arrows, and whether the move chooses. The first three can be read from the roles in the page, so a component would
write nothing. The combobox (no focus move), the tree (opens and closes) and the grid (weeks, months) are something else.

**What to decide or to watch**

1. A move that chooses is a click, and each click is a request and an `on_change`. Four arrows over a rating would be four. Two ways: choose when the
   visitor stops for a moment, or a native `<input type="radio">`, which has all its keys from the browser and works
   without a script. The second needs no helper for the largest row. The look of the five components then hangs on `:checked` instead of `aria-checked`.
2. One Tab stop for a group (`tabindex="-1"` on the others) may come only from the helper. From the server it would lock out those without the script.
   A paint takes it away again, so the helper has to set it again after each one.
3. The focus has to survive the paint after a choice. The items have no `id` today; whether Channel keeps the focus without one is not tried.
4. Up and down scroll the page, so the helper stops that, but only for a key that it handles. Never with Ctrl, Alt or Meta, and never in a text field.
5. In a page that reads from right to left, left and right change places.

## More panels without server state (proposal, not decided)

Popover, HoverCard and Tooltip show only what the app gave. They could open with the browser's popover (`popover="auto"`, `popovertarget`) as NavMenu, UserMenu
and Navbar do: no request, no state, no old page, closed on the next page. It costs: a body made by a function would be painted while closed,
and the place needs CSS anchors (Chrome and Edge 129, Safari 26, Firefox 147; before that the middle of the window, as the author of
batch 2 found). Not for Dialog and Sheet, whose content depends on the visitor's choice. Menus with actions (Fab, ContextMenu, Menubar, Dropdown)
wait for the arrow keys.

## Work in progress

| What | Branch | State |
|---|---|---|
| A refused form keeps nothing in the app's node | ux-compose `fix/form-keeps-typed-text` | #293, reviewed |
| An action writes state fields, by assignment | ux-behavior `fix/undeclared-state` | #52, on main |
| `MorphState(shared=True)`, one read of the record | ux-behavior `feat/shared-morph-state`, on top of the one above | #53, on main |
| Two components with one id raise; `bind` on a class raises | ux-behavior `fix/one-id-one-component` | #54, on main |
| A notice paints as well | ux-behavior `fix/notice-paints` | #55, on main |
| The outer tag gets the id | ux-compose `fix/root-id` | #294, reviewed |
| `id=`, `Content`, a shadowed input raises, `bind` of an object that was not added raises | ux-compose `feat/component-inputs` | #295, reviewed |

The recipe, the test that holds it and the list by batch are in ux-components #8 (draft, waits for the pin): `CONTRIBUTING.md`,
`tests/unit/test_component_style.py`, `tests/to_convert.txt`. That branch needs all seven above, pinned.

**Batches**, all drafts on top of #8: 1 (choosing) #11, 2 (floating) #10, 3 (page sections) #13, 4 (layout) #12. Radio groups #14.
  5 (data) #15, on top of #14.
- **Order on main:** #8 with the pin, then #11, #14, #15, and #10, #12, #13 in any order. Each takes the pin by merging main.
- **Ask the app first, then remember** (rule since the review of #15): a value that `on_change` refused with an error was kept, also after a reload.
  Fixed in #8, #11, #13, #14 and #15, with a shared test. Still to do on their branches: Dropdown (#10), AppShell, Carousel, Fieldset, MasterDetail
  and Resizable (#12), batch 6.
- **Batch 6** (shop and lists) is #16 on top of #8, Questionnaire is #17 on top of #14.
- **#8 and #10 are on main** (5797c193) with the pin to ux-compose e0ff9373. **#18 carries all the rest**: #11 to #17 and batch 7. The old test files conflicted in almost
  every pair, so one PR with a merge commit for each branch replaced seven rounds. The seven PRs stay open until the owner closes them.
- **#18 is on main** (0b8a2ec), so all batches but the forms are done. #7 (pictures) and #11 to #17 stay open until the owner decides.
- **After #18**, two small PRs on main: #19 tests that what is open in ShopView is of one visitor. #20 gives Fieldset and
  Resizable `radios()`, with a test that no converted component writes a role by hand whose arrow keys nobody handles.
- **Main is at #23** (5246342e): #19, #20, the forms of batch 8 (#21) and 9 (#22), and the pin with `focus`, the arrow keys and copying.
- **#24 (`feat/keys-focus-copy`)** is open on it: `data-channel-keys` in every menu, list, tab list and toolbar (with a test for all
  components), `focus` in Combobox and Consent, and CopyClip. An item has the id `<id>-item-<key>`: right after `<id>-` a key
  can be the same as a fixed part, such as `label`.
- **A second quick press and `focus`:** Channel drops a second press of the same action within 280 ms, but not one that lands on another
  action. So `focus` goes where a second Enter does no harm: in Consent to the answer that is kept, not to "Allow all".
- **CopyClip** copies in the browser with `data-channel-copy`, no request. Tried in real Chrome: "Copied." comes with the
  clipboard allowed, "Not copied." with it refused. It needs HTTPS (localhost is fine).
- **#25 and #26 are on main**: checkoutflow, formlayout, login and newsletter are converted, wizard is removed.
- **33 components had the old imports** before #25, all in `tests/to_convert.txt`:
  - 5 forms: done with #25.
  - 25 doubles, which stay as they are until the owner answers: activityfeed alertdialog attachment breadcrumbs chips choicegroup
    confirm confirmmodal datatable datefield emptyretry filedrop hovercard kpistrip offlinebanner otpgate overflowmenu palette
    progressmeter search signupform sliderfield theme toasts toggle.
  - 3 open questions for the owner: motionbox pages planes.
- **Batch 7** (rest) is #18, a draft on top of #15: Consent, Lightbox, NotifyCenter, Presence, PullRefresh, Settings, Shortcuts. Four stay as they are until
  more is known: CopyClip waited for ux-channel (see above). For the owner: Pages does what Feed and
  Pagination do; MotionBox and Planes only explain how ux-compose works.
- **ux-dom replaces a `data:image/svg+xml` address**, so a default picture is a GIF or PNG.
- **Two new rules** (recipe in #18): a deed on what the visitor has just chosen in a field takes the state and carries no `shown`
  (a choice made with a button can be overtaken by the deed); a button with nothing to do
  after its own press stays, with `aria-disabled` and without `bind`, so the focus is not lost.
- **`focus`** (ux-compose #299) is for a button that is gone after its own press. Consent uses it in #24.
- **Roles that promise keys:** `grid`, `tree` and `feed` are gone with batch 5, since nothing handled their keys. A table, nested lists and a list of
  articles need Tab only. So the helper of ux-channel does not need to know them.
- **Countdown** shows the time of its last paint. Live comes with the live update.

### Better components

The owner on 2026-12-30: components with better functionality, and no old imports. Each component that stays gets what its double can
do and what most apps need. The doubles stay untouched. Removing them is one last PR, and it waits for the owner's explicit yes.

| PR in ux-components | What comes in |
|---|---|
| #27 `classes` (on main) | the recipe, Dialog, Badge |
| #28 (on main) | Dialog, Toast, Otp, Slider: the other half of the work |
| #29 (reviewed) | Table: both orders, amounts and dates by value, a table to read. Feed: a line at the end, and the focus on the first new title. Pagination: keeps the focus. Stats: a line under the number |
| #30 (reviewed) | Command: `items` for each visitor, Enter runs the first hit (names before hints), arrow keys. Popover: `hover`. Switch: a hint, `disabled`. Breadcrumb: `items` as a function |
| after the new form is on main, and written in it | Dropdown, ContextMenu (from OverflowMenu), MultiSelect (from Chips), ToggleGroup: choices that are disabled, and all choices in view. Combobox and Typeahead: Enter takes the first hit. Table: `None` in a cell shows nothing, the error for a row with too few cells names its key, the cells of a column are of one kind. Breadcrumb: `ol` |

- **`disabled` is checked in the action too**, and so are `items` from a function: an old page cannot run what its visitor no longer sees.
- **Enter takes the first hit for the text that was sent**, not for the list that the page shows, which can be older. An empty text takes nothing.
  `post_form` allows one submit button, so the button for a browser without the script is the same one.
- **Waits for ux-channel:** arrow down from the field into its list, and a key such as Ctrl+K. **Waits for ux-compose:** a public way to
  set `data-theme`, for ThemeSwitch.
- **#24 is in review** (904656cc). A quick second Enter on what has just opened does nothing since the seventh pin (#33), and a Chrome test holds that.
- **Popover with `hover`:** its button only opens (`popovertargetaction="show"`). With the default, a click closed what the pointer had just opened.

**What the first batch and its reviews changed in the recipe**

- One visitor can have two pages open, and the state is one. So a deed carries what its button showed, and does nothing if that has
  changed. What the main branch had of this is ux-components #9.
- A click says what the visitor wants, not "the other one": `on: bool`. Twice has the same result as once, and `on_...` runs once. An action with nothing
  to do returns `update_with(self)`, as `None` and `notify()` do not paint if no state changed. One shared test presses each button twice.
  "Each press counts." in the docstring marks a "+1".
- What `bind` sends keeps its type: `on: bool`, `page: int`. An earlier note here said that it is text, which was wrong.
- A tuple in a state comes back as a list in the next request, so compare `tuple(self.value)`.
- Neither Channel nor the components handle the arrow keys. So no `tabindex="-1"`: Tab reaches each option. See "Arrow keys" above.
- A button that only says that something was done is no component. Card, Hero, Cta and EmptyState have a link or a button of the app.
- What leads to another page is a link, not an action.
- HoverCard and Popover are doubles too (coordinator: leave HoverCard).

**The pin needs two more changes in ux-compose.** They are on `chore/fifth-pin`. `build.py` and two tests of `test_package_import_isolation.py` name
`COMPONENT_REPLACE`, which is gone. And `tests/integration/test_bridge_arguments.py` has two cases that fail with the main
of ux-behavior already, so without any of these branches.

Later, noted from other work: an `async def` action that runs without the Channel says so only at the click.

## Light, dark and motion

State: prototype, nothing merged. ux-components `proto/light-dark-motion` (six components, `theme.css`, a page and
pictures in `wip/light-dark`), ux-compose `proto/theme-and-inputs` (#314 and #315 together, and one line in `css_entry`).

### Colours

A name says what a colour is for, and has its light and its dark value in one line:
`--color-surface: light-dark(#ffffff, #1c1917)`. The tag has one class, `bg-surface`, and no `dark:` twin.

| Name | For |
|---|---|
| `surface`, `soft` | a panel, a card; on it a field, a track, what the pointer is on |
| `ink`, `muted` | text; text that says less. `ink` is the ring of the focus too (`text-text` would read badly) |
| `line`, `edge` | parts two things; the border of a control, which needs 3:1 |
| `accent`, `on-accent` | the main button and what is chosen; the text on it |
| `danger`, `on-danger` | deletes, or went wrong. Also as text |
| `success`, `warning`, `info` | what a message or a state means |

- `light-dark()` follows `color-scheme`, which the lines of `THEME.md` already set from `data-theme` or the device. So
  form controls and scrollbars change with it, and one part of a page can be dark (`scheme-dark`).
- `ux_components/theme.css` has the defaults in `@theme default`. The app's own `@theme` in `input.css` wins, in any
  order of the imports (checked with 4.1.12). Two lines there change the brand.
- An app that sets no `color-scheme` stays light also on a dark device (checked): a component never turns dark alone.
- WCAG AA, computed for each pair in both themes: text 4.5:1 or more (lowest 4.76, `success` on its own tint), borders
  of controls, accent and focus ring 3:1 or more (lowest 4.13). `wip/light-dark/contrast.py`, to become a test.
- ux-compose has to do three things first: `css_entry` imports `theme.css`; `uxcompose add` copies it to
  `assets/css/theme.css` and adds its `@import` to `input.css`; `create-app` writes the `color-scheme` lines and uses the
  names in place of `--bg`, `--fg`.

### Motion

Three times: 120 ms (a colour, by CSS), 180 ms (something small comes or moves), 240 ms (a panel), with the enter curve
of ux-motion. It plays only for what a person did, and never when a panel is painted again. `reduced("skip")`: with
reduced motion nothing moves. The focus is in the panel from the first frame, and Close works while it still comes in.

**An answer replaces the element** (`ux-channel.js`, `morphInto`: `target.replaceWith(next)`, as no Idiomorph is
shipped). So in what the server paints:

- a CSS transition between two states never plays. The knob of Switch comes from its old place by ux-motion;
- `@starting-style` plays again at each paint. The backdrop of Command went dark anew with each letter typed. So it is
  only for panels that the browser opens (`popovertarget`).

Missing in the libraries, by worth:

1. **ux-motion, `move`**: an element with the same id glides from its old place to the new one. For Table (sort),
   ReorderList, Kanban, FilterBar, Shelf, and the toasts that close a hole. Needs the places from before the paint;
   `channel:beforeApply` is there for it.
2. **ux-motion, `leave`**: an element that the paint takes away fades out (a copy that no reader and no pointer
   finds). For the close of each panel, Toast, removed rows.
3. **ux-channel, update in place** of the replace. Then CSS transitions work after an answer. Larger, a plan of its own;
   1 and 2 do not need it.
4. **ux-motion, small**: after an enter it leaves `transform` and `filter: blur(0px)` on the element, and a
   `position: fixed` child is then placed in it, not in the window; `simplify`, the default for reduced motion, still
   moves for 80 ms; no way to name `::backdrop`.

### Decided and under way (2026-12-31)

- The names stay as in the table, `ink` too. One `danger`, provisional until the owner has spoken about the look.
  The change of all components waits for that yes.
- Toast has no starting messages. The three small things of point 4 are wanted.
- `move` and `leave`: ux-motion #32 (1.4.0). `simplify` is no longer the default there, and an enter leaves no style.
- `css_entry` and `add`: ux-compose #318. `create-app` waits for the PR that changes its page to `**bind`, because the
  classes of the page and `color-scheme` must change together: else white text on a white card on a dark device.
- From the pictures: Table's button is dark, red only with `danger=True`; a column of numbers stands at the right with
  its heading; the checkbox for all shows a dash and `aria-checked="mixed"`; the table is a named region that the arrow
  keys scroll; Dialog has 16 px between its buttons.

### Update in place in ux-channel (a note, nothing started)

The way exists: `morphInto` uses `Idiomorph` if the page has it. No page does, so all of it is untested in real use.

Gains: CSS transitions between two states play; `@starting-style` plays once; hover, a press, a selection of text and
the scroll place of inner boxes stay (today only the painted element itself and the window get theirs back, so a sort on
a phone puts the table back to its left edge); images, video and frames are not loaded again; less work for a list with one change.

Breaks, or has to be thought through:

- What the visitor typed. Today the new element starts as the server painted it, then edits come back
  (`restoreKeepValues`, `restoreEdits`). In place, the old field keeps its live value even when the server wants
  another one: "clear the field after sending" and `checked` need rules of their own.
- What only the browser knows stays, wanted or not: `open` of `<details>` and `<dialog>`, `showModal`, `autofocus` (it
  runs only for a new element), inline styles and `data-uxm-*` of ux-motion, listeners that a script added.
- Widgets (`uxBridge.keep`), `data-channel-on` and enhancers count on a new element. Each has to run for a changed one.
- Matching without ids goes by place, so the state of one row can end up at another. Every list needs ids, which our
  components give and an app may not.
- `move` and `leave` work with both, since they go by id. `leave` needs the element to be gone, not used for another.

Advice: not now. `move`, `leave` and the knob by ux-motion cover what the components need. If it comes: a switch for one
component, not for all pages, and first for a list without fields.

### Each component

Done in the prototype: Dialog, Command (panel), Toast (new message), Switch (knob), Table (colour of a row by CSS; sort
waits for `move`), FormLayout (none: a message at a field has to be read at once).

| Motion | Components |
|---|---|
| Panel, 240 ms, at the press that opens it | ActionSheet, Sheet (from their edge), Lightbox (not from picture to picture) |
| List at its button, 180 ms, ux-motion, only when it opens, not at each letter or choice | Combobox, ContextMenu, DatePicker, Dropdown, Fab, HoverCard, Menubar, MultiSelect, NotifyCenter, Select; Tooltip (fade, 120 ms) |
| The same by CSS, in and out, as the browser opens it | Navbar (phone), NavMenu, Popover, Shortcuts, UserMenu |
| The mark glides from the old choice (`share`), 180 ms | Tabs, ToggleGroup |
| The caret turns, the opened part fades in, 180 ms | Accordion, Tree |
| From the side it comes from, 180 ms | Carousel, ShopView (has one: gets these times) |
| The new entry comes in, 180 ms | Chat (own message), Comments, CompareTray, FileUpload, OptimisticList, TagsInput |
| Has one, stays | ShareSeat (`share`), Skeleton and Progress without a value (pulse, still with reduced motion), ScrollArea |
| Waits for `move` or `leave`, none until then | FilterBar, Kanban, ReorderList, Shelf, UndoSnack; AppShell, Sidebar, Resizable (fold); Progress (bar), Alert, Banner, Consent (close) |

None, only the colour under the pointer (120 ms, CSS):

| Reason | Components |
|---|---|
| Only text, pictures or links | Avatar, BottomNav, Breadcrumb, Card, CopyClip, Cta, DescriptionList, EmptyState, FeatureGrid, Footer, Hero, LogoCloud, Mockup, PricingSection, Separator, Stats, Timeline, Diff |
| Text that a person reads where they are | Feed, MasterDetail, Pagination, SearchBar, Testimonials, Typeahead, Questionnaire, Stepper, CheckoutFlow, LiveOrder |
| A field, and motion would only delay what was typed | AutoSave, ColorPicker, Counter, Coupon, Fieldset, InlineEdit, LimitedNote, Login, Newsletter, Otp, PasswordField, Rating, Settings, Slider, SpinButton |
| A number or a state that changes; a jump is the message | Badge, Calendar, Chart, Countdown, Plans, Presence, PullRefresh, StockBadge, ThemeSwitch, Toolbar, Wishlist |

Not touched, as a better one replaces them: ActivityFeed, AlertDialog, Attachment, Breadcrumbs, Chips, ChoiceGroup,
Confirm, ConfirmModal, DataTable, DateField, EmptyRetry, FileDrop, KpiStrip, MotionBox, OfflineBanner, OtpGate, OverflowMenu,
Pages, Palette, Planes, ProgressMeter, Search, SignupForm, SliderField, Theme, Toasts, Toggle.

### Order

1. ux-compose: #314, #315, then the three things under Colours. 2. ux-components: the mechanical change to `render`.
3. `theme.css`, its contrast test, the six of the prototype, `ci/look.py` in light and dark. 4. PR C in the new form.
5. The rest in PRs of about 12, by the rows above. 6. `move` and `leave` in ux-motion, then the row that waits for them.

## Decisions of the owner

1. `MorphState(shared=True)`: yes, before the batches.
2. `signed_in`: yes, with a design and a security review of its own, after the batches have started.
3. Live update: each open page fetches its own paint. Design first, later.
4. Doubles: see the table above. Which ones go is still open.
5. No parameters of `render`, but for the routes `[title].py`.
6. The names of the rights stay.
