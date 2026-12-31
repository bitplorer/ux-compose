# A list from a database

> **Diátaxis:** how-to · **Layer:** ux-compose
> Path: [PATH.md](PATH.md) · Map: [../INDEX.md](../INDEX.md)

`render()` reads the rows, an action writes one. ux-compose has no database layer: take the one you know.
Below it is SQLite, which Python has. `notes.py`, next to `app.py`:

```python
import os
import sqlite3
from contextlib import closing

DB = os.path.join(os.environ.get("DATA_DIR", ""), "notes.db")


def run(sql, *values):
    with closing(sqlite3.connect(DB)) as db, db:
        return db.execute(sql, values).fetchall()


run("create table if not exists notes(id integer primary key, text text)")


def newest():
    return run("select id, text from notes order by id desc limit 50")


def add(text):
    run("insert into notes(text) values(?)", text)


def remove(note_id):
    run("delete from notes where id = ?", note_id)
```

The page, `routes/board.py`:

```python
from dataclasses import dataclass

import notes
from ux_compose import Component, action, bind, button, div, input_, label, li, post_form, ul, update_with
from ux_valio import StringValidator


@dataclass
class Note:
    text: str = StringValidator(min_length=1, max_length=200, message="Write 1 to 200 characters.")


class Board(Component):
    def render(self):
        return div(
            post_form(
                label("Note", input_(name="text")),
                button("Add", type="submit", **bind(self.add)),
            ),
            ul(*(
                li(text, button("Remove", type="button", **bind(self.remove, note_id=note_id)))
                for note_id, text in notes.newest()
            )),
        )

    @action
    def add(self, form: Note):
        notes.add(form.text)
        return update_with(self)

    @action
    def remove(self, note_id: int):
        notes.remove(note_id)
        return update_with(self)
```

- **`return update_with(self)`** paints the list again. ux-compose sees a changed `MorphState` by itself, but not a new
  row in your database.
- **Rows are not a state.** Read them where they are shown, and only as many as the page shows. A state keeps what
  belongs to one visitor, such as the text of a search or the number of the page.
- **`?` for every value**, never an f-string: what a visitor types must not become SQL.
- **`note_id` is signed** by `bind`, so nobody can send a number that no button of their page has. If the rows
  belong to users, ask for the owner in the query too, `where id = ? and owner = ?`, with
  [`current_user()`](SIGN_IN.md#3-a-page-for-signed-in-users-only).
- **Everybody else** sees the new row when their page is painted again.
- **On a server** the file is in the folder of `DATA_DIR`, which `uxcompose deploy` sets for Docker, Fly and vps.
