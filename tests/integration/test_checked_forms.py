"""A form whose rules are its types: the browser sends the fields, the action gets the checked form.

On both hosts, with the script and without it.
"""
from __future__ import annotations

import re
from html import unescape
from pathlib import Path

import pytest
from starlette.testclient import TestClient
from ux_dom import Csp, Document

from tests.visitor_flow import ORIGIN, Forms, browser_intent, post, visit
from ux_compose.build import build

# No postponed annotations: ux-valio reads the types when the class is made.
PAGE = '''\
from dataclasses import dataclass

from ux_compose import Component, MorphState, action, bind, button, div, input_, post_form
from ux_valio import BooleanValidator, EmailValidator, FieldError, IntegerValidator, StringValidator


@dataclass
class Joining:
    email: str = EmailValidator()
    password: str = StringValidator(min_length=8, max_length=64, message="Use 8 to 64 characters.")
    again: str = StringValidator()
    age: int = IntegerValidator(min_value=18, max_value=120)
    nick: str | None = StringValidator(max_length=10)
    news: bool = BooleanValidator(default=True)

    @again.post_validate
    def same(self, value: str) -> str:
        if value != self.password:
            raise FieldError("The two passwords differ.")
        return value

    @password.post_validate
    def known(self, value: str) -> str:
        if value == "zz-known-password":
            raise ValueError(f"{value} is in the list")
        return value


@dataclass
class Moving:
    row: int = IntegerValidator(min_value=1)
    place: int = IntegerValidator(min_value=1)


class Index(Component):
    id = "letter"
    joined = MorphState("")
    count = MorphState(1)

    def render(self):
        return div(
            f"joined={self.joined} count={self.count}",
            post_form(
                input_(type="email", name="email"),
                input_(type="password", name="password", autocomplete="new-password"),
                input_(type="password", name="again", autocomplete="new-password"),
                input_(type="number", name="age"),
                input_(name="nick"),
                input_(type="checkbox", name="news"),
                button("Join", type="submit", **bind(self.join, source="page")),
            ),
            post_form(input_(type="number", name="count"), button("Set", type="submit", **bind(self.set_count))),
            post_form(input_(type="number", name="place"), button("Move", type="submit", **bind(self.move, row=5))),
            id=self.id,
        )

    @action(caps=())
    def join(self, form: Joining, source: str = ""):
        self.joined = repr((form.email, form.age, form.nick, form.news, source))

    @action(caps=(), once=True)
    def set_count(self, count: int):
        self.count = count + 1

    @action(caps=())
    def move(self, form: Moving):
        self.joined = repr((form.row, form.place))
'''
GOOD = {"email": " Ada@Example.com ", "password": "analytical", "again": "analytical", "age": "36", "nick": ""}


@pytest.fixture(params=["fastapi", "asgi"])
def site(request, tmp_path, monkeypatch):
    for name in ("REDIS_URL", "UX_BEHAVIOR_SECRET", "UXCOMPOSE_STATE_STORE", "DEBUG"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("UX_CHANNEL_SECRET", "only-for-tests-0123456789-abcdefghijklmnop")
    routes = tmp_path / "checked_forms_shop" / "routes"
    routes.mkdir(parents=True)
    (routes / "index.py").write_text(PAGE, encoding="utf-8")
    document = Document(head=[], body=[], ensure_csrf_token=False).use(Csp.prod())
    return build(routes.parent, name="shop", host=request.param, live="auto", document=document).asgi


def send(site, cookie, action="letter.join", path="/", **typed):
    """What the script sends for the form on this visitor's page, with *typed* in it."""
    intent = browser_intent(visit(site, cookie, path)[1], action)
    return post(site, cookie, {**intent, "form": {**intent["form"], **typed}}).json()


def told(html):
    """Field -> the error that assistive technology reads for it."""
    texts = dict(re.findall(r'<p[^>]*id="([^"]+-refused)"[^>]*>([^<]*)</p>', html))
    found = {}
    for tag in re.findall(r"<input[^>]*>", html):
        if 'aria-invalid="true"' in tag:
            found[re.search(r'name="(\w+)"', tag)[1]] = texts[re.search(r'aria-describedby="([^"]+)"', tag)[1]]
    return found


def test_the_action_gets_checked_values(site):
    cookie, _ = visit(site)
    assert send(site, cookie, **GOOD, news="on")["ok"] is True
    assert "joined=('ada@example.com', 36, None, True, 'page')" in unescape(visit(site, cookie)[1])


def test_every_refused_field_says_why_and_the_form_keeps_what_was_typed(site):
    cookie, _ = visit(site)
    result = send(site, cookie, email="zz-mail", password="zz-pass", again="zz-other", age="3", nick="zz-long-nick")
    assert (result["ok"], result["error"]["code"]) == (False, "validation")
    html = result["ops"][0]["html"]
    assert told(html) == {
        "email": "Enter an e-mail address like name@example.com.",
        "password": "Use 8 to 64 characters.",
        "age": "Enter a whole number from 18 to 120.",
        "nick": "Enter at most 10 characters.",
    }
    assert 'value="zz-mail"' in html and 'value="3"' in html
    assert "zz" not in str(result["error"])
    assert "zz-pass" not in html and "zz-other" not in html
    assert "joined= " in visit(site, cookie)[1]


@pytest.mark.parametrize("typed, field", [
    ({"age": "many"}, "age"),
    ({"age": ""}, "age"),
    ({"age": "3.5"}, "age"),
    ({"age": ["36", "37"]}, "age"),
    ({"again": "other-pass"}, "again"),
    ({"email": ""}, "email"),
    ({"email": ["a@example.com", "b@example.com"]}, "email"),
    ({"email": "a" * 100_000 + "@example.com"}, "email"),
    ({"news": "perhaps"}, "news"),
])
def test_a_wrong_value_is_told_at_its_field(site, typed, field):
    cookie, _ = visit(site)
    result = send(site, cookie, **{**GOOD, **typed})
    assert list(result["error"]["fields"]) == [field]
    assert list(told(result["ops"][0]["html"])) == [field]


def test_the_text_of_an_error_that_is_not_for_the_visitor_stays_here(site, caplog):
    cookie, _ = visit(site)
    result = send(site, cookie, **{**GOOD, "password": "zz-known-password", "again": "zz-known-password"})
    assert result["error"]["fields"] == {"password": ["Use 8 to 64 characters."]}
    assert "zz-known" not in str(result) and "zz-known" not in caplog.text
    assert "Joining.password" in caplog.text and "FieldError" in caplog.text


def test_a_missing_field_and_an_extra_one(site):
    cookie, page = visit(site)
    intent = browser_intent(page, "letter.join")
    no_age = {k: v for k, v in GOOD.items() if k != "age"}
    assert post(site, cookie, {**intent, "form": no_age}).json()["error"]["fields"] == {"age": ["This field is required."]}
    for extra in ("is_admin", "form", "self"):
        assert post(site, cookie, {**intent, "form": {**GOOD, extra: "1"}}).json()["ok"] is False
    assert "joined= " in visit(site, cookie)[1]


def test_two_visitors_do_not_see_each_other(site):
    one, two = visit(site)[0], visit(site)[0]
    send(site, one, **GOOD)
    refused = send(site, two, **{**GOOD, "email": "zz-mail"})
    assert "ada@example.com" not in str(refused)
    assert "ada@example.com" in visit(site, one)[1]
    for cookie in (one, two):
        page = visit(site, cookie)[1]
        assert "zz-mail" not in page and "refused" not in page


def test_without_the_script_the_page_says_the_same(site):
    client = TestClient(site, follow_redirects=False, headers={"accept": "text/html", **ORIGIN})

    def submit(**typed):
        form = Forms(client.get("/").text).of("letter.join")
        fields = {k: v for k, v in form["fields"].items() if k != "news"}  # a browser sends no unchecked box
        return client.post(form["to"], data={**fields, **GOOD, **typed})

    refused = submit(age="3", again="other-pass")
    assert refused.status_code == 422
    assert told(refused.text) == {"again": "The two passwords differ.", "age": "Enter a whole number from 18 to 120."}
    assert submit().status_code == 303
    assert "joined=('ada@example.com', 36, None, False, 'page')" in unescape(client.get("/").text)


def test_one_number_needs_no_form_class(site):
    cookie, page = visit(site)
    intent = browser_intent(page, "letter.set_count")

    def send_count(count):
        return post(site, cookie, {**intent, "form": {"count": count}}).json()

    refused = send_count("many")
    assert refused["error"]["fields"] == {"count": ["must be a whole number"]}
    assert send_count("4")["ok"] is True  # nothing ran, so the Cap still works
    assert "count=5" in visit(site, cookie)[1]


def test_a_button_gives_a_number_to_the_form(site):
    cookie, page = visit(site)
    assert send(site, cookie, "letter.move", place="2")["ok"] is True
    assert "joined=(5, 2)" in visit(site, cookie)[1]
    # without the script
    client = TestClient(site, follow_redirects=False, headers={"accept": "text/html", **ORIGIN})
    form = Forms(client.get("/").text).of("letter.move")
    assert client.post(form["to"], data={**form["fields"], "place": "3"}).status_code == 303
    assert "joined=(5, 3)" in client.get("/").text


def test_the_guide_works_as_written(tmp_path, monkeypatch):
    monkeypatch.setenv("UX_CHANNEL_SECRET", "only-for-tests-0123456789-abcdefghijklmnop")
    guide = (Path(__file__).parents[2] / "docs/guides/FORMS.md").read_text(encoding="utf-8")
    newsletter, password, album = re.findall(r"```python\n(.*?)```", guide, re.S)
    routes = tmp_path / "forms_guide_shop" / "routes"
    routes.mkdir(parents=True)
    (routes / "newsletter.py").write_text(newsletter + "\n\n" + password, encoding="utf-8")
    (routes / "album.py").write_text(album, encoding="utf-8")
    site = build(routes.parent, name="shop", host="asgi", live="auto").asgi
    path = "/newsletter"
    cookie, page = visit(site, path=path)
    action = re.search(r'data-channel-action="([^"]+\.join)"', page)[1]
    refused = send(site, cookie, action, path, email="ada@example.com", age="3")
    assert told(refused["ops"][0]["html"]) == {"age": "You have to be 18 or older."}
    assert send(site, cookie, action, path, email="ada@example.com", age="36")["ok"] is True
    assert "ada@example.com is on the list." in visit(site, cookie, path)[1]
    assert "data-channel-uploads=" in visit(site, cookie, "/album")[1]
