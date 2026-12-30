# Forms with rules — ux-compose

> **Diátaxis:** how-to · **Layer:** ux-compose
> Map: [../INDEX.md](../INDEX.md). How a form reaches an action: [HOST.md](HOST.md#forms).

Write the rules of a form one time, as a dataclass with
[ux-valio](https://github.com/bitplorer/ux-valio) fields, and give the action that type.
ux-valio is there already: ux-dom brings it. As `routes/newsletter.py` this is a page:

```python
from dataclasses import dataclass

from ux_compose import Component, MorphState, action, bind, button, div, input_, label, post_form
from ux_valio import EmailValidator, IntegerValidator, StringValidator


@dataclass
class Joining:
    email: str = EmailValidator()
    age: int = IntegerValidator(min_value=18, message="You have to be 18 or older.")
    nick: str | None = StringValidator(max_length=20)


class Newsletter(Component):
    joined = MorphState("")

    def render(self):
        if self.joined:
            return div(f"{self.joined} is on the list.", id=self.id)
        return div(
            post_form(
                label("E-mail", input_(type="email", name="email", autocomplete="email")),
                label("Age", input_(type="number", name="age")),
                label("Nickname", input_(name="nick")),
                button("Join", type="submit", **bind(self.join)),
            ),
            id=self.id,
        )

    @action
    def join(self, form: Joining):
        self.joined = form.email
```

- The inputs have the names of the fields. The action has checked values, and `form.age` is an
  `int` for your editor too.
- If a value is refused, the action does not run. The form is painted again with a sentence at
  each refused field, and the typed text stays (never a password). This is the same with and
  without `ux-channel.js`.
- The sentence is `message=`, or it follows from the rule: "Enter a whole number, 18 or more."
  It never holds the refused value. For a translation give a callable:
  `message=lambda: _("You have to be 18 or older.")`.
- A field needs a value unless its type has `None` or it has a default.
- A checkbox is `news: bool = BooleanValidator()`. A box that is not checked is `False`. For one
  that must be checked: `BooleanValidator(in_choice=(True,), message="Accept the terms.")`.
- A `pattern=` needs a `max_length=` beside it.

## Two fields that depend on each other

A hook on the later field reads the earlier one. The visitor reads the text of its `FieldError`:

```python
from ux_valio import FieldError


@dataclass
class NewPassword:
    password: str = StringValidator(min_length=8, max_length=64)
    again: str = StringValidator()

    @again.post_validate
    def same(self, value: str) -> str:
        if value != self.password:
            raise FieldError("The two passwords differ.")
        return value
```

The visitor never reads the text of another error, because `int(value)` or a library may put the
value in it. The field is refused with a neutral sentence, and the log says which hook raised what.

## What the form does not do

- **It only checks.** The check may run two times for one click, so a form with a `post_set` or
  `task_*` hook is a `TypeError` at `@action`. Save in the action.
- **What only the app knows** is for the action: a taken address, a wrong code. There raise
  `ValidationError("Check the form", fields={"email": "This address has an account."})`.
- **A single value** needs no class: `def set_count(self, count: int)`. But with `ux-channel.js` a text that
  is no number is only told in a toast there. For a sentence at the field write a class.
- `from __future__ import annotations` does not work in the module of the form: ux-valio reads
  the types when the class is made, and raises a `TypeError`.
- The rules are for what a browser sends. What your own code gives to a component has type hints.
