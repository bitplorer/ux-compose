# Sign visitors in and out

> **Diátaxis:** how-to · **Layer:** ux-compose
> Path: [PATH.md](PATH.md) · Map: [../INDEX.md](../INDEX.md)

Three functions from `ux_compose` cover it:

| Function | What it does |
|----------|--------------|
| `return sign_in(user.id)` | In an action, after you checked the password. Loads the page again, or `to="/desk"` |
| `return sign_out()` | In an action |
| `current_user()` | In a page or an action: the id you gave to `sign_in`, or `None` |

ux-compose keeps who is signed in. You keep the users and their passwords.
Below is a whole login with a SQLite table and the kit's Login card.

## 1. The users

`users.py`, next to `app.py`:

```python
import hashlib
import hmac
import secrets
import sqlite3
import time
from contextlib import closing

DB = "users.db"


def run(sql, *values):
    with closing(sqlite3.connect(DB)) as db, db:
        return db.execute(sql, values).fetchall()


run("create table if not exists users(id integer primary key, email text unique, salt blob, hash blob)")
run("create table if not exists failed(email text, at real)")


def _hash(password, salt):
    # Slow on purpose (64 MB, a few tenths of a second on a server): a stolen table is hard to guess.
    return hashlib.scrypt(password.encode(), salt=salt, n=2**16, r=8, p=2, maxmem=2**27)


def add(email, password):
    """The id of the new user, or None if the address is taken."""
    salt = secrets.token_bytes(16)
    try:
        return run(
            "insert into users(email, salt, hash) values(?, ?, ?) returning id",
            email.lower(), salt, _hash(password, salt),
        )[0][0]
    except sqlite3.IntegrityError:
        return None


def check(email, password):
    """The user's id, or None. Ten wrong passwords in 15 minutes lock the address for that time."""
    email = email.lower()
    run("delete from failed where at < ?", time.time() - 15 * 60)
    if run("select count(*) from failed where email = ?", email)[0][0] >= 10:
        return None
    rows = run("select id, salt, hash from users where email = ?", email)
    # An unknown address takes as long as a wrong password, so nobody can tell which it was.
    user_id, salt, known = rows[0] if rows else (None, b"nobody", b"")
    if hmac.compare_digest(_hash(password, salt), known):
        return user_id
    run("insert into failed values(?, ?)", email, time.time())
    return None
```

Never store or log the password itself. Any other store works the same way.

## 2. The login page

Copy the card with `uxcompose add login`. Then `routes/login.py`:

```python
import users
from components.login import Login as LoginCard


class Login(LoginCard):
    id = "login"
    after = "/desk"

    def authenticate(self, *, email, password, name, signup):
        user_id = users.add(email, password) if signup else users.check(email, password)
        if user_id is None:
            return self.Reject("That did not work. Check the address and the password.")
        return self.Accept(user_id)
```

Until you write `authenticate`, the card refuses everyone. When somebody is
signed in it shows a "Sign out" button.

This lets anybody create an account with any address. If the address matters,
send a link to it first.

## 3. A page for signed-in users only

`routes/desk.py`:

```python
from starlette.responses import RedirectResponse

from ux_compose import Component, MorphState, action, bind, button, current_user, div, notify, p, sign_out, update_with


class Desk(Component):
    id = "desk"
    notes = MorphState(0)

    def render(self):
        user = current_user()
        if user is None:
            return RedirectResponse("/login", 303)
        return div(
            p(f"User {user} wrote {self.notes} notes"),
            button("Write one", type="button", **bind(self.write)),
            button("Sign out", type="button", **bind(self.leave)),
            id=self.id,
        )

    @action(caps=())
    def write(self):
        if current_user() is None:
            return notify("Please sign in")
        self.notes += 1
        return update_with(self)

    @action(caps=())
    def leave(self):
        return sign_out(to="/login")
```

Check `current_user()` in the page and in every action that needs a user. What
one user may see or change is your rule: look it up by that id, never by an id
from the browser.

## What happens

- **At a sign-in and a sign-out** the visitor gets a new id. Its `MorphState`
  and `RefState` start empty, so nothing passes from one user to the next. Keep
  what belongs to a user in your database.
- **After a sign-out** its open connections close, and its buttons and tickets
  stop working. Another tab notices at its next click, which is refused; loading
  the page again helps.
- **A sign-in ends** 30 days after it began (`sign_in(user.id, days=1)` changes
  that), and earlier after a week without a visit (`session_ttl_s` in
  `channel_settings=`, in seconds; `0` turns this off).
- **The browser** gets a cookie that scripts cannot read. Over https it is
  `Secure` and for this host only, so use https in production.
- **If the store cannot be reached**, a signed-in visitor gets "Please try again
  in a moment" (503) and stays signed in.
- **With more than one worker** set `REDIS_URL`. Without it each worker keeps its
  own sign-ins, and the start says "kept in this process only: … state".

`sign_in` and `sign_out` need the request of an action that a page runs. In a
script, a test without a request or a WebSocket they raise.

## Your own sign-in instead

If the host already signs users in with Starlette's `AuthenticationMiddleware`,
`current_user()` gives its `scope["user"].identity`. `sign_in` and `sign_out` then
raise, because only one place can decide. See
[Visitor identity](../reference/host.md#visitor-identity).
