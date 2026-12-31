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

## Files

An action takes files only if it says which. As `routes/album.py` this is a page:

```python
from ux_compose import (
    Component, MorphState, UploadFile, Uploads, action, bind, button, div, input_, p, post_form, progress,
)


class Album(Component):
    sent = MorphState(())

    def render(self, max_files: int = 5):
        return div(
            post_form(
                input_(type="file", name="files", aria_label="Pictures"),
                p(data_channel_error="files", role="alert", hidden=True),
                progress(data_channel_upload_progress=True, aria_label="Upload", hidden=True),
                button("Cancel", type="button", data_channel_upload_cancel=True, hidden=True),
                button("Send", type="submit", **bind(self.add)),
            ),
            ", ".join(self.sent),
        )

    @action(uploads=lambda self: Uploads(max_bytes=5_000_000, max_files=self.max_files, types=(".jpg", ".png")))
    def add(self, files: list[UploadFile]):
        for file in files:
            data = file.file.read()  # keep it under a name of your own, never file.filename
        self.sent = tuple(file.filename for file in files)
```

- **One rule for both sides.** `bind` writes it on the button, so the browser refuses a wrong file before it
  sends it. The server checks its own rule, whatever the page says.
- The input has the name of the parameter with the type `list[UploadFile]`. `post_form` gives it `accept` and `multiple`
  from the rule. `max_bytes` is for each file.
- Without an input of the component in it, no function is needed: `@action(uploads=Uploads(max_bytes=5_000_000))`.
  A function runs one time, when the app starts, not for each visitor. A state in it is an error; a limit that
  differs for each visitor is checked in the action.
- **Copy what you keep.** The files are closed when the action has ended. A task that you start needs its own copy.
- **The ending is only what the visitor says.** A `.png` can hold HTML. ux-channel's
  [Files](https://github.com/bitplorer/ux-channel/blob/main/python/docs/asgi/FASTAPI.md#files) says how to serve such a file.
- While the files come the visitor can click other things, and the action then sees what those changed. The rules of the
  form's other fields and `once=True` are checked when all files are there.
- **A sign-in that ends while the files come** (`sign_out`, `sign_out_everywhere`, its time is over) refuses the upload:
  the action does not run. `current_user()` and what you look up in the action, such as a role, are of the moment when all
  files are there. With [your own sign-in](SIGN_IN.md#your-own-sign-in-instead) only the start of the request is known, so there ask your store in the action.
- The progress bar and the Cancel button need `ux-channel.js`. Without the script the browser sends the form
  itself, and all of it has to fit 256 KB (`channel_settings={"max_request_bytes": ...}`).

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
