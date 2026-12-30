# Forms checked with ux-valio

Status: built, in review as ux-compose #306. This file changes with every finding; see "Changes on the way".

## Goal

An app author writes the rules of a form one time, in the type. The action gets
checked values with honest static types. A refused value shows a sentence at its field.

## How ux-valio is meant to be used

Paths are in ux-valio at `6c4987b`. Each line was run as a small example.

| Statement | Where | Seen |
|---|---|---|
| The validator is the default of a dataclass field. It runs on construct and on every assignment. | `README.md:3-7`, `docs/explanation/choices.md:7-26` | yes |
| A form is a dataclass; a dict from outside is a `TypedDict`. `Annotated[str, EmailValidator()]` works on a TypedDict key only. | `docs/how-to/workflows.md:3-7`, `docs/how-to/typed-dict.md:50-55` | on a dataclass field or a parameter it does nothing |
| Order: `pre_validate`, `validate`, `post_validate`, store, `post_set`. | `docs/how-to/hang.md:39-46` | yes |
| A rule over two fields is a `post_validate` hook on the later one, which reads `self.<earlier>`. | `examples/signup.py:173-177` | yes |
| One failure is raised as itself (`ValueError`, `TypeError`), several of one field as `ValidationErrors`. The first refused field ends the construct. | `docs/explanation/honesty.md:32-46` | yes |
| Dates, UUID, Decimal and Path take text; int, float and bool do not. E-mail is stripped and lower-cased. | `docs/reference/typed.md` | yes |
| Only `None` takes the default. `required=True` refuses `None`; blank text needs `min_length=1`. | `docs/tutorial.md:64-74` | yes |
| Not with `from __future__ import annotations`, not with `slots=True`. | `docs/how-to/typing.md`, `choices.md:138` | TypeError at bind |

## What was missing in ux-valio

1. All refused fields at once: a form with three wrong fields told about one.
2. A text for a visitor. The errors are for a programmer and hold the refused value.
3. `email: str | None = EmailValidator()` was refused at bind, so an optional field had no honest type.
4. An omitted field without a default was `None` under the type `int`.

These are features of ux-valio with their own tests: `fill`, `message=`, `T | None` owners.

## Where input is checked today

| Place | What it checks | Afterwards |
|---|---|---|
| ux-channel `host/arguments.py:57 fit` | text of a form to the type of the parameter; `json_schema` for agents | stays: transport |
| ux-channel `host/registry.py:1489-1556` | missing and unfit arguments, then `_precheck` | stays |
| ux-channel `devtools/pydantic_actions.py` | the same idea for pydantic | stays, optional |
| ux-behavior `validate.py bind_action_args` | unknown, missing, wrong type | the one place that also fills a form |
| ux-behavior `fields.py` `validate=` | size of what a visitor's state holds | stays: it is about memory, not about a form |
| ux-compose `wire/caps.py:407-424` | calls the above two times; paints | paints a refusal of the first call too |
| ux-components `login.py:63-72,390`, `newsletter.py:109` | own e-mail and password rules | form classes, with the new component style |
| ux-components `spinbutton.py:69-148`, `slider.py:55,97` | cut a number to its range | stay: a stepper corrects, it does not refuse |
| ux-components `otp.py:89,150`, `coupon.py:76`, `formlayout.py:130-150`, `tagsinput.py:111` | own rules and cuts | case by case |
| CLI and config names (`cli/deploy.py:182`, `cli/package.py:626`, ux-channel `_ACTION_RE`, `_TOPIC_RE`) | input of a developer | stay: no form |
| ux-dom `elements/*` | attributes, with ux-valio already | stays |

## The two shapes

| Case | Rule on the parameter (`Annotated`) | Form class (dataclass) |
|---|---|---|
| Login | the parameter list holds all rules | the class is the form, used again by sign-up |
| Newsletter | shortest | three lines more |
| Number stepper | shortest; plain `int` is often enough | no gain |
| Nested object | no place for it | a TypedDict field |
| Optional field | `Annotated[str, ...] \| None` | `str \| None = ...` |
| Two fields that depend | impossible, needs code in the action | `@again.post_validate` |
| ux-valio | does nothing there today; would be a second way to use it | its intended use |

Decision: the form class. A plain parameter (`qty: int = 1`) stays as it is for a single value.

## Design

```python
@dataclass
class Joining:
    email: str = EmailValidator()
    age: int = IntegerValidator(min_value=18, message="You have to be 18.")

class Newsletter(Component):
    @action(caps=())
    def join(self, form: Joining):
        self.sent_to = form.email     # str, checked
```

- The browser sends `email` and `age`, not `form`. ux-behavior puts the fields of the form into
  the signature of the action (`action_signature`), as `int | Any` for an `int`. Channel converts the
  text that fits; what does not fit goes on to ux-valio as it was sent.
- ux-valio `fill(Joining, values)` checks every field and raises `FormErrors` with
  `fields: {name: sentence}`. ux-behavior turns it into its `ValidationError`.
- A form only checks. A `post_set` or `task_*` hook on it is a `TypeError` at `@action`: the
  check can run two times (before a once-Cap is spent, and in the action), and saving is work of the action.
- A sentence never holds the value. An app sets its own with `message=`: a text, or a callable for a translation.
- A hook refuses with `FieldError("...")`. Not `ValidationError`: a page needs that name of
  ux-compose too, for what only the action knows. Any other error is a neutral sentence for the
  visitor and a line in the log without the value.
- A `bool` that is not sent is `False`. ux-behavior does this, not ux-valio: only a call from a page
  has boxes. A default of the field does not count there, or a box could never be switched off.
- Limits before a check runs: 256 KB for a request (`max_request_bytes`) and 1000 fields, both of
  ux-channel. A `pattern` needs a longest length, and a longer text never meets it.

## Dependencies

ux-valio knows none of the others. ux-behavior looks for it in `sys.modules`: a class can hold
ux-valio fields only if ux-valio is loaded. So there is no import, no cost and no required
dependency for an app without forms. ux-compose has ux-valio already, through ux-dom, at the
commit that ux-dom pins; ux-dom has to raise that pin first.

ux-channel keeps the checks of the transport. Inputs that an app gives to a component in
Python get type hints and no check at run time.

## Order of the PRs

1. ux-valio: `fill`, `message=`, `FieldError`, `T | None` (#145, merged).
2. ux-dom: pin of ux-valio (merged). Then the common pin (#305, merged).
3. ux-behavior: a form as a parameter (#56, merged).
4. ux-compose: paint of an early refusal, guide (#306).
5. ux-components: the form components in the new style.

## Left out, on purpose

- HTML attributes (`min`, `maxlength`, `required`) from the rules: a good next step, same source.
- The place of an error inside a nested object. ux-valio gives the text of the whole field.
- A list of forms.

## Changes on the way

- The first idea was `Annotated` on a parameter. ux-valio does nothing with that, and two
  fields cannot depend on each other there.
- Channel's own conversion ran first and answered "many" for an `int` with its own text, and
  then no other field was checked. A change of ux-channel was the first idea. `| Any` in the
  signature that Channel reads does it without one.
- The first call of the check (before a once-Cap is spent) painted nothing: with the script a
  visitor saw a toast only. `_refused` in `wire/caps.py` now paints for both calls.
- ux-behavior read the types of an action at every call, about 0.5 ms. It reads them one time now.
- ux-behavior #48 takes only plain values for a parameter without a type. An action that asks
  for the caller has to write `principal: Principal | None = None`; one test here did not.
- The text of every `ValueError` of a hook was shown. `int(value)` raises one with the value in it.
- An unchecked box needed `default=False`. An author would forget that.
- The actions of one component now run one after the other for a visitor (#303). The early check
  is before that line, as Channel asks it, so its paint is a page read like any other GET.
- `post_set` was to run after all fields are fine. The check runs two times, so a form refuses it.
