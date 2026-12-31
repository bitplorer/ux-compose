# Sign visitors in and out

> **Diátaxis:** how-to · **Layer:** ux-compose
> Path: [PATH.md](PATH.md) · Map: [../INDEX.md](../INDEX.md)

Four functions from `ux_compose` cover it:

| Function | What it does |
|----------|--------------|
| `return sign_in(user.id)` | In an action, after you checked the password. Loads the page again, or `to="/desk"` |
| `return sign_out()` | In an action |
| `sign_out_everywhere(user.id)` | In an action: ends every sign-in of that user, in every browser. For a [new password](#4-a-new-password) |
| `current_user()` | In a page or an action: the id you gave to `sign_in`, or `None` |

ux-compose keeps who is signed in. You keep the users and their passwords.
Below is a whole login with a SQLite table and the Login card of ux-components.

## 1. The users

`users.py`, next to `app.py`. On your machine it keeps `users.db` there. On a server it uses the
folder in `DATA_DIR`, which `uxcompose deploy` sets for Docker, Fly and vps. The file must not get
into git: the `.gitignore` of `create-app` has `*.db` and `*.db-*`, an older one needs them.

```python
import hashlib
import hmac
import os
import secrets
import sqlite3
import time
from contextlib import closing
from threading import Semaphore

from ux_compose.visitor import current_address

DB = os.path.join(os.environ.get("DATA_DIR", ""), "users.db")
hashing = Semaphore(4)  # each hash needs 64 MB


def run(sql, *values):
    with closing(sqlite3.connect(DB)) as db, db:
        return db.execute(sql, values).fetchall()


run("create table if not exists users(id integer primary key, email text unique, salt blob, hash blob)")
run("create table if not exists tries(what text, address text, at real)")


def _hash(password, salt):
    # Slow on purpose (64 MB, a few tenths of a second on a server): a stolen table is hard to guess.
    with hashing:
        return hashlib.scrypt(password.encode(), salt=salt, n=2**16, r=8, p=2, maxmem=2**27)


def _too_many(what):
    """Count this try. True after 10 for ``what``, or 100 in all, from one address in 15 minutes."""
    address, now = current_address(), time.time()
    run("delete from tries where at < ?", now - 15 * 60)
    run("insert into tries values(?, ?, ?)", what, address, now)
    same, every = run("select sum(what = ?), count(*) from tries where address = ?", what, address)[0]
    return same > 10 or every > 100


def add(email, password):
    """The id of the new user, or None: the email is taken, or too many tries."""
    if _too_many("sign up"):
        return None
    salt = secrets.token_bytes(16)
    try:
        return run(
            "insert into users(email, salt, hash) values(?, ?, ?) returning id",
            email.lower(), salt, _hash(password, salt),
        )[0][0]
    except sqlite3.IntegrityError:
        return None


def check(email, password):
    """The user's id, or None: a wrong password, an unknown email or too many tries."""
    email = email.lower()
    if _too_many(email):  # counted before the slow hash, so many tries at once count too
        return None
    rows = run("select id, salt, hash from users where email = ?", email)
    # The same work and the same answer in every case, so nobody learns which emails exist.
    user_id, salt, known = rows[0] if rows else (None, b"nobody", b"")
    if not hmac.compare_digest(_hash(password, salt), known):
        return None
    run("delete from tries where what = ? and address = ?", email, current_address())
    return user_id
```

Never store or log the password itself. Any other store works the same way.

One network address has ten tries for one account, ten sign-ups, and a hundred tries
in all, within 15 minutes. After that nothing is hashed for it, whether the email
exists or not. The account itself is never locked: then anybody could lock out a user whose email they know.
Behind a proxy all visitors share one address, and one of them can use up the
tries of all, until you
[trust the proxy](../reference/host.md#visitor-address-behind-a-proxy).

## 2. The login page

Install [ux-components](https://github.com/bitplorer/ux-components) and copy the card with
`uxcompose add login`. Then `routes/login.py`:

```python
import users
from components.login import Login


def join(name, email, password):
    return users.add(email, password)


login = Login(after="/desk", on_login=users.check, on_signup=join)
```

A page file holds a class or, as here, a component with its inputs. Its name is that of the file.

`on_login` and `on_signup` return the user's id, or `None` to refuse. To say why, raise a
`ValidationError`. The card has checked the fields before that, with a [form](FORMS.md). Without
`on_login` it refuses everyone, and without `on_signup` nobody can sign up. When somebody is
signed in it shows a "Sign out" button.

Signing up with an email that has an account is refused, so a visitor can find out
that it exists. To hide that, and to know that the email is theirs, send a link to
it before you create the account.

## 3. A page for signed-in users only

`routes/desk.py`:

```python
from ux_compose import Component, MorphState, action, bind, button, current_user, div, p, sign_out


class Desk(Component, signed_in="/login"):
    notes = MorphState(0)

    def render(self):
        return div(
            p(f"User {current_user()} wrote {self.notes} notes"),
            button("Write one", type="button", **bind(self.write)),
            button("Sign out", type="button", **bind(self.leave)),
        )

    @action
    def write(self):
        self.notes += 1

    @action
    def leave(self):
        return sign_out(to="/login")
```

`signed_in="/login"` holds for a visitor who is not signed in:

- **The page** goes to `/login`.
- **Every action** of the component goes there too and does not run, also one that another component calls.
- **Inside another page or component**, and in an update from one, they get an empty tag in its place. The first time,
  the log says so.

A class made from `Desk` has it as well. It guards the component and what it paints; a component in it that is
painted elsewhere too needs its own `signed_in=`. When a visitor who is not signed in gets such a one, the log names
it. If that is meant, such as a search field, say so: `class Search(Component, signed_in=False)`.

It does not hold for a method that you call yourself: what
`Desk().total()` returns, your page shows.

What one user may see or change is your rule: look it up by `current_user()`, never by an id from the browser. For a
component that only some of the users may have, check in `render()` and in each action.

## 4. A new password

Whoever knew the old password may still be signed in somewhere. In the action that changes it:

```text
save_password(user.id, new)          # yours, and first
sign_out_everywhere(user.id)
return sign_in(user.id)              # this browser stays signed in
```

Without the last line, `return sign_out_everywhere(user.id)` signs this browser out too.
Save first, and commit: a login that is under way with the old password is refused with "Please wait a
few seconds, then sign in again", and one that begins after the call must meet the new password. That holds for a login that checks the password and calls `sign_in`
in one action. If yours asks for a code in a second step, forget the unfinished
logins of that user when you save the new password. An admin can call it
for somebody else and stays signed in. A stolen password needs a new password as
well, or the thief signs in again.

## What happens

- **At a sign-in and a sign-out** the visitor gets a new id. Its `MorphState`
  and `RefState` start empty, so nothing passes from one user to the next. Keep
  what belongs to a user in your database.
- **After a sign-out** its open connections close, and its buttons and tickets
  stop working. A ticket that you sign yourself ends too if it names the visitor:
  `ch.sign_push("room", sub=current_subject())`, from `ux_compose.visitor`. One
  without `sub`, or with the user's id there, works until it runs out. Another tab notices at its next click, which is refused; loading
  the page again helps.
- **A sign-in ends** 30 days after it began (`sign_in(user.id, days=1)` changes
  that), and earlier after a week without a visit (`session_ttl_s` in
  `channel_settings=`, in seconds; `0` turns this off).
- **The browser** gets a cookie of its own for the sign-in, which scripts cannot read. Over https it is
  `Secure` and for this host only, so use https in production.
- **After `sign_out_everywhere`** no request of those sign-ins gets in any more, from one
  moment to the next. One that is still being sent does not run its action either; one that runs already goes on.
  In a POST route of your own ask `current_user()` after you have read the body: it is `None` then. Their open connections close, on another worker within 20 seconds.
  If only the closing fails, the action still succeeds and the log has an error: the next sign-in
  or sign-out of that user tries again. Until then an open page can go on receiving
  what it had subscribed to. No clock ends that: only the page, the network or a
  restart of the worker does. A ticket it holds opens a new connection for at most
  5 minutes (`push_ticket_max_age`).
- **One user** has 50 sign-ins at most. One more ends the one that was not used for the longest time.
- **If the store cannot be reached**, a signed-in visitor gets "Please try again
  in a moment" (503) and stays signed in.
- **With more than one worker** set `REDIS_URL`. Without it each worker keeps its
  own sign-ins, and the start says "kept in this process only: … state".
  Keep the clocks of your servers within 5 seconds of each other. So that a login that
  began before a `sign_out_everywhere` on another worker never gets in, one that begins in
  the 5 seconds after it is refused as well, with "Please wait a few seconds, then sign in again".
  What the two clocks differ adds to these 5 seconds, or takes from them.
  The worker that ran it knows the order and refuses only what began before. The
  `sign_in` after it in the same action works at once.

`sign_in` and the two `sign_out` functions need the request of an action that a page runs. In a
script, a test without a request or a WebSocket they raise.

## Your own sign-in instead

If the host already signs users in with Starlette's `AuthenticationMiddleware`,
`current_user()` gives its `scope["user"].identity`. The three others then
always raise, because only one place can decide. See
[Visitor identity](../reference/host.md#visitor-identity).
