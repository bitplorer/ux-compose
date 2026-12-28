"""One process, two clients. A's posted field must not reach B.

Each visitor is a separate ASGI client. RefState is per visitor (the
verified Cap subject), so A's posted value is on neither B's page nor B's
own action response. ``_SHARED`` lists the posted fields that land in a
``RefState(shared=True)`` field on purpose (the chat room is one room).
Secrets (Login password, OTP code, PasswordField secret) are never stored.
"""
from __future__ import annotations

import json
import re

import pytest

from tests import visitor_flow
from tests.asgi_http import asgi_get, asgi_post_json
from tests.security.test_kit_wire_fields import _KITS, _Tree, _controls
from tests.security.test_kit_wire_fields import _boot as _visited
from ux_compose.components.login import Login
from ux_compose.components.otp import Otp
from ux_compose.components.otpgate import OtpGate
from ux_compose.components.passwordfield import PasswordField
from ux_compose.components.slider import Slider
from ux_compose.components.sliderfield import SliderField
from ux_compose.components.spinbutton import SpinButton

_CHANNEL = "application/ux-channel+json"
_CLIENT_A = ("10.1.0.1", 4101)
_CLIENT_B = ("10.2.0.2", 4102)
# Posted into app-wide state by design. Do not add a visitor's own input here.
_SHARED = {("chat.send", "text")}


def _visitor_bags(app) -> list:
    """Every visitor's RefState bag.

    shortcut: ux-behavior has no public read of the per-visitor bags, so this
    reads the private ``Behavior._refs._bags``. A rename there fails loudly
    here (AttributeError). Switch to the public read when ux-behavior adds one.
    """
    return list(app.behavior._refs._bags.values())


def _stored(app, inst) -> str:
    """Everything the process keeps for *inst*: its ``__dict__`` and every visitor's RefState bag."""
    return visitor_flow.readable(repr(vars(inst)) + repr(_visitor_bags(app)))


# In-range numbers (SpinButton is 1..9) that differ from every kit seed.
_NUMBER_A, _NUMBER_B = "7", "3"


def _number_needles(m):
    """Where a kit paints a number. A bare digit would match unrelated markup."""
    return (f'aria-valuenow="{m}"', f'data-value="{m}"', f'value="{m}"', f">{m}%<", f">{m} of ")


def _html(response) -> str:
    """The HTML a response paints: the page, or every op's ``html`` of an action."""
    if "json" not in response.headers.get("content-type", ""):
        return response.text
    return "\n".join(str(op.get("html", "")) for op in response.json().get("ops", []))


def _marker(name, typ, kit, nth, number=_NUMBER_A):
    key = (name or "").lower()
    kind = (typ or "").lower()
    if key == "email" or kind == "email":
        return f"zzvis.{kit}.{nth}@x.test"
    if key in {"code", "otp"}:
        return f"{310000 + (nth % 100000):06d}"
    if key in {"hex", "color"} or kind == "color":
        return f"#b{nth % 100000:05d}"
    if kind in {"number", "range"} or key in {"value", "n"}:
        return number
    if key == "password" or key == "secret":
        return f"zzvis-secret-{kit}-{nth}"
    return f"zzvis-{kit}-{nth}-{key}"


# Each client keeps the visitor cookie its first page set, as a browser does.
_COOKIES: dict[tuple, str] = {}


def _boot(component, prelude):
    """A fresh app. Client A has visited (and clicked *prelude*); B has not yet."""
    _COOKIES.clear()
    app, asgi, inst, cookie, _html = _visited(component, prelude)
    _COOKIES[_CLIENT_A] = cookie
    return app, asgi, inst


def _as(app, client):
    """Read per-visitor state (MorphState) as *client*."""
    return visitor_flow.reading(app, _COOKIES[client])


def _session(client):
    headers = {"x-channel-session": f"visitor-{client[0]}"}
    if client in _COOKIES:
        headers["cookie"] = _COOKIES[client]
    return headers


def _post(asgi, ctrl, form, client):
    headers = {"content-type": _CHANNEL, "accept": _CHANNEL, **_session(client)}
    return asgi_post_json(
        asgi,
        "/ux-channel/action",
        {
            "v": "1",
            "action": ctrl["action"],
            "args": ctrl["sealed"],
            "cap": ctrl["cap"],
            "form": form,
        },
        headers=headers,
        client=client,
    )


def _get(asgi, client):
    response = asgi_get(asgi, "/", client=client, headers=_session(client))
    if "set-cookie" in response.headers:
        _COOKIES[client] = response.headers["set-cookie"].split(";", 1)[0]
    return response


def test_other_visitor_does_not_see_posted_kit_fields():
    leaks = []
    kits = (
        *_KITS,
        ("passwordfield", PasswordField, None),
        ("slider", Slider, None),
        ("sliderfield", SliderField, None),
    )
    for kit, component, prelude in kits:
        *_listing, listed_html = _visited(component, prelude)
        controls = _controls(listed_html)
        for nth, _listed in enumerate(controls):
            _app, asgi, _inst = _boot(component, prelude)
            ctrl = _controls(_get(asgi, _CLIENT_A).text)[nth]
            if not ctrl["form"]:
                continue
            markers = {
                name: _marker(name, ctrl["types"].get(name, ""), kit, nth)
                for name in ctrl["form"]
            }
            response = _post(asgi, ctrl, markers, _CLIENT_A)
            if response.status_code != 200:
                leaks.append(f"{ctrl['action']} status={response.status_code}")
                continue
            if ctrl["action"] == "password.set":
                revealed = _controls(_get(asgi, _CLIENT_A).text)
                toggle = next(item for item in revealed if item["action"] == "password.toggle")
                toggled = _post(asgi, toggle, {}, _CLIENT_A)
                if toggled.status_code != 200:
                    leaks.append(f"password.toggle status={toggled.status_code}")
            seen_by_b = {"page": _get(asgi, _CLIENT_B).text}
            if prelude:
                opener = next(c for c in _controls(seen_by_b["page"]) if c["action"] == prelude)
                assert _post(asgi, opener, {}, _CLIENT_B).status_code == 200
            # B clicks the same control with B's own values: B's repaint is rendered as B.
            b_ctrl = _controls(_get(asgi, _CLIENT_B).text)[nth]
            b_form = {
                name: _marker(name, b_ctrl["types"].get(name, ""), f"{kit}b", nth + 500, _NUMBER_B)
                for name in b_ctrl["form"]
            }
            seen_by_b["action"] = _html(_post(asgi, b_ctrl, b_form, _CLIENT_B))
            for name, marker in markers.items():
                if (ctrl["action"], name) in _SHARED:
                    continue
                needles = _number_needles(marker) if marker == _NUMBER_A else (marker,)
                for where, html in seen_by_b.items():
                    for seen in (s for needle in needles for s in visitor_flow.sightings(html, needle)):
                        leaks.append(f"{kit}: {ctrl['action']} {name}={marker} in B's {where}, {seen}")
    assert leaks == [], "\n".join(leaks)


def _into_cap(page, code):
    """*page* with *code* inside the first Cap's payload, where the page shows only hex."""
    payload = re.search(r'data-channel-cap="([0-9a-f]+)\.', page)[1]
    fields = json.loads(bytes.fromhex(payload)) | {"subject": f"anon:{code}"}
    return page.replace(payload, json.dumps(fields).encode().hex(), 1)


@pytest.mark.parametrize(
    "plant, where",
    [
        (lambda page, code: page.replace("Enter the code", f"Enter the code {code}", 1), "<h2 text: "),
        (lambda page, code: page.replace('name="code"', f'name="code" title="{code}"', 1), "<input title: "),
        (lambda page, code: page.replace('data-channel-args="{', f'data-channel-args="{{&quot;x&quot;:&quot;{code}&quot;,', 1),
         "<input data-channel-args: "),
        (_into_cap, "<input data-channel-cap: "),
    ],
    ids=["text", "attribute", "sealed argument", "inside the Cap"],
)  # fmt: skip
def test_the_search_finds_a_code_wherever_the_page_carries_it(plant, where):
    _app, asgi, _inst = _boot(Otp, None)
    page = _get(asgi, _CLIENT_B).text
    assert visitor_flow.sightings(page, "310001") == []
    (seen,) = visitor_flow.sightings(plant(page, "310001"), "310001")
    assert seen.startswith(where) and "310001" in seen


def test_numeric_values_stay_with_their_visitor():
    """A sets a number, B sets another. A's repaint shows A's; B's page and repaint never do."""
    cases = (
        # component, action, posted name, A's number, B's number, where the value paints
        (SpinButton, "spinbutton.set_value", "value", _NUMBER_A, _NUMBER_B, lambda m: f'aria-valuenow="{m}"'),
        (Slider, "slider.set_value", "value", _NUMBER_A, _NUMBER_B, lambda m: f'aria-valuenow="{m}"'),
        # SliderField's steps are sealed in each button (0, 25, 50, 75, 100).
        (SliderField, "slider.set", "n", "75", "25", lambda m: f">{m}%<"),
    )
    for component, action, name, number_a, number_b, painted in cases:
        _app, asgi, _inst = _boot(component, None)

        def click(client, number):
            ctrl = next(
                c for c in _controls(_get(asgi, client).text)
                if c["action"] == action and c["sealed"].get(name, number) == number
            )
            form = {} if name in ctrl["sealed"] else {name: number}
            r = _post(asgi, ctrl, form, client)
            assert r.status_code == 200, (action, r.text)
            return _html(r)

        assert painted(number_a) in click(_CLIENT_A, number_a), action
        b_page = _get(asgi, _CLIENT_B).text
        b_repaint = click(_CLIENT_B, number_b)
        assert painted(number_b) in b_repaint, action
        assert painted(number_a) not in b_page, action
        assert painted(number_a) not in b_repaint, action


def _inputs(html, name):
    tree = _Tree()
    tree.feed(html)
    return [node.attrs for node in tree.all if node.tag == "input" and node.attrs.get("name") == name]


def test_passwordfield_revealed_secret_is_not_painted_or_stored():
    """Hold then Reveal: the secret is on no page, no repaint, and nowhere in state."""
    app, asgi, inst = _boot(PasswordField, None)
    ctrl = _controls(_get(asgi, _CLIENT_A).text)
    setter = next(item for item in ctrl if item["action"] == "password.set")
    secret = "zzvis-secret-revealed"
    posted = _post(asgi, setter, {"secret": secret}, _CLIENT_A)
    assert posted.status_code == 200, posted.text
    toggle = next(item for item in _controls(_get(asgi, _CLIENT_A).text) if item["action"] == "password.toggle")
    revealed = _post(asgi, toggle, {}, _CLIENT_A)
    assert revealed.status_code == 200, revealed.text
    assert "••••••••" in revealed.text  # A's own repaint says a secret is held
    assert secret not in posted.text + revealed.text
    assert secret not in _stored(app, inst)
    for html in (_get(asgi, _CLIENT_A).text, _get(asgi, _CLIENT_B).text):
        assert secret not in html
        inputs = _inputs(html, "secret")
        assert inputs
        assert all(node.get("type") == "text" for node in inputs)
        assert all(node.get("value", "") == "" for node in inputs)


def test_password_mask_does_not_vary_with_secret_length():
    """A held secret renders as eight bullets, for any length."""
    pages = []
    for secret in ("ab", "abcdefghijkl"):
        _app, asgi, _inst = _boot(PasswordField, None)
        setter = next(item for item in _controls(_get(asgi, _CLIENT_A).text) if item["action"] == "password.set")
        posted = _post(asgi, setter, {"secret": secret}, _CLIENT_A)
        assert posted.status_code == 200, posted.text
        pages.append(posted.text.replace(secret, ""))
        assert "••••••••" in posted.text
        assert posted.text.count("•") == 8
    lede = [page.split('class=\\"lede\\">', 1)[1].split("<", 1)[0] for page in pages]
    assert lede[0] == lede[1]


def test_passwordfield_with_no_secret_renders_empty():
    """With no secret held, the lede is ``empty`` and has no mask."""
    for shown in (False, True):
        inst = PasswordField()
        inst.shown = shown
        html = str(inst.render())
        lede = html.split('class="lede">', 1)[1].split("</p>", 1)[0]
        assert lede.strip() == "empty"
        assert "•" not in html


def _otp_verify(code):
    """A posts *code* to ``otp.verify``. Returns ``(app, asgi, inst, A's response)``."""
    app, asgi, inst = _boot(Otp, None)
    verify = next(item for item in _controls(_get(asgi, _CLIENT_A).text) if item["action"] == "otp.verify")
    posted = _post(asgi, verify, {"code": code}, _CLIENT_A)
    assert posted.status_code == 200, posted.text
    return app, asgi, inst, posted


def test_refused_otp_digits_are_absent_from_the_next_visitor():
    """Demo ``000000`` is refused. The digits are on no page and nowhere in state."""
    digits = "000000"
    app, asgi, inst, posted = _otp_verify(digits)
    with _as(app, _CLIENT_A):
        assert not bool(inst.ok)
        assert "not valid" in str(inst.err)
    html = _get(asgi, _CLIENT_B).text
    assert not visitor_flow.sightings(html.replace("000000 is refused", ""), digits)  # the demo hint names the code
    assert "not valid" not in html  # A's error is A's
    assert digits not in _stored(app, inst)
    assert _inputs(html, "code")
    assert all(node.get("value", "") == "" for node in _inputs(html, "code"))


def test_short_otp_is_not_stored_for_either_visitor():
    """A code refused for its length is not stored. A sees the error; B does not."""
    digits = "83921"
    app, asgi, inst, posted = _otp_verify(digits)
    assert "Enter all six digits" in posted.text
    assert not visitor_flow.sightings(posted.text, digits)
    with _as(app, _CLIENT_A):
        assert not bool(inst.ok)
    html = _get(asgi, _CLIENT_B).text
    assert not visitor_flow.sightings(html, digits)
    assert "Enter all six digits" not in html
    assert digits not in _stored(app, inst)


def test_accepted_otp_code_is_not_stored():
    digits = "123456"
    app, _asgi, inst, posted = _otp_verify(digits)
    assert "Code accepted" in posted.text
    with _as(app, _CLIENT_A):
        assert bool(inst.ok)
    assert digits not in _stored(app, inst)


def _stored_values(app, inst) -> list:
    """Every leaf value the process keeps for *inst* (``__dict__`` and every visitor's bag).

    Compared by equality, so a random Cap token or visitor id that happens
    to contain the digits cannot match.
    """
    leaves, todo = [], [vars(inst), *_visitor_bags(app)]
    while todo:
        item = todo.pop()
        if isinstance(item, dict):
            todo.extend(item.values())
        elif isinstance(item, (list, tuple, set, frozenset)):
            todo.extend(item)
        else:
            leaves.append(item)
    return leaves


def test_otpgate_digits_are_not_stored_or_shown_to_the_next_visitor():
    """OtpGate.verify reads the posted digits only: refused or accepted, they are kept nowhere."""
    for digits, outcome in (("1357", "Code does not match"), ("2468", "Gate open.")):
        app, asgi, inst = _boot(OtpGate, None)
        verify = next(
            c for c in _controls(_get(asgi, _CLIENT_A).text)
            if c["action"] == "otpgate.verify" and "code" not in c["sealed"]
        )
        posted = _post(asgi, verify, {"code": digits}, _CLIENT_A)
        assert posted.status_code == 200, posted.text
        assert outcome in _html(posted)
        assert digits not in [str(v) for v in _stored_values(app, inst)], digits
        b_page = _get(asgi, _CLIENT_B).text
        assert outcome not in b_page  # A's result is A's
        typed = [n for n in _inputs(b_page, "code") if n.get("type") != "hidden"]  # hidden: the demo "Verify 2468" act
        assert typed
        assert all(node.get("value") in (None, "") for node in typed), typed


def _watch_authenticate(inst) -> list[str]:
    seen: list[str] = []
    real = inst.authenticate

    def spy(*, email: str, password: str, name: str, signup: bool):
        seen.append(password)
        return real(email=email, password=password, name=name, signup=signup)

    inst.authenticate = spy
    return seen


def _login_ctrl(asgi, client, action, **sealed):
    return next(
        item
        for item in _controls(_get(asgi, client).text)
        if item["action"] == action and all(item["sealed"].get(k) == v for k, v in sealed.items())
    )


def _a_types_and_shows(app, asgi, inst, secret: str):
    """A types an email and a password, then uses Show. Nothing of the password is kept."""
    toggle = _login_ctrl(asgi, _CLIENT_A, "login.toggle_password")
    typed = _post(asgi, toggle, {"email": "ada-a@x.test", "password": secret, "name": ""}, _CLIENT_A)
    assert typed.status_code == 200, typed.text
    assert "ada-a@x.test" in typed.text  # A's own repaint keeps A's email
    assert secret not in typed.text
    assert secret not in _stored(app, inst)


def test_empty_submit_does_not_sign_in_with_another_clients_password():
    """A types a password and uses Show. B submits an empty password.

    B is refused, ``authenticate`` is not called, and A's email is not on B's repaint.
    """
    secret = "password12"
    app, asgi, inst = _boot(Login, None)
    _a_types_and_shows(app, asgi, inst, secret)
    seen = _watch_authenticate(inst)
    submit = _login_ctrl(asgi, _CLIENT_B, "login.submit")
    posted = _post(asgi, submit, {"email": "bee-b@x.test", "password": "", "name": ""}, _CLIENT_B)
    assert posted.status_code == 200, posted.text
    assert seen == []
    for html in (posted.text, _get(asgi, _CLIENT_B).text):
        assert "You're in" not in html
        assert secret not in html
        assert "ada-a@x.test" not in html
    assert secret not in _stored(app, inst)


def test_empty_show_and_set_mode_do_not_sign_b_in():
    """B uses Show and the sign-in tab with an empty password after A typed one. B stays out."""
    secret = "password12"
    app, asgi, inst = _boot(Login, None)
    _a_types_and_shows(app, asgi, inst, secret)
    seen = _watch_authenticate(inst)
    for action, sealed in (("login.toggle_password", {}), ("login.set_mode", {"mode": "login"})):
        ctrl = _login_ctrl(asgi, _CLIENT_B, action, **sealed)
        r = _post(asgi, ctrl, {"email": "bee-b@x.test", "password": "", "name": ""}, _CLIENT_B)
        assert r.status_code == 200, r.text
        assert "ada-a@x.test" not in r.text
    submit = _login_ctrl(asgi, _CLIENT_B, "login.submit")
    posted = _post(asgi, submit, {"email": "bee-b@x.test", "password": "", "name": ""}, _CLIENT_B)
    assert posted.status_code == 200, posted.text
    assert "You're in" not in posted.text
    assert seen == []
    assert secret not in _stored(app, inst)


class _Gate(Login):
    id = "login"

    def authenticate(self, *, email, password, name, signup):
        return self.Accept(email)

    def greeting(self, user_id):
        return f"Signed in as {user_id}"


def test_successful_login_keeps_no_password():
    """A signs in. The password is in no repaint and nowhere in state; A's page is A's only."""
    secret = "password12"
    app, asgi, inst = _boot(_Gate, None)
    seen = _watch_authenticate(inst)
    submit = _login_ctrl(asgi, _CLIENT_A, "login.submit")
    posted = _post(asgi, submit, {"email": "ada-a@x.test", "password": secret, "name": ""}, _CLIENT_A)
    assert posted.status_code == 200, posted.text
    assert seen == [secret]
    _COOKIES[_CLIENT_A] = posted.headers["set-cookie"].split(";", 1)[0]
    assert "Signed in as ada-a@x.test" in _get(asgi, _CLIENT_A).text
    assert secret not in repr(vars(app._channel.state))
    assert "ada-a@x.test" not in _get(asgi, _CLIENT_B).text
    with _as(app, _CLIENT_B):
        assert inst.email == ""
    assert "password" not in vars(type(inst))
    assert secret not in _stored(app, inst)
    assert "ada-a@x.test" not in repr(vars(inst))  # per visitor, not app-wide
