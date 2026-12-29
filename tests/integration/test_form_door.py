"""Forms of a page whose ux-channel.js did not load: the browser posts them to Channel itself.

Each test reads the page as a browser does: it takes the form out of the HTML and sends its fields.
"""
from __future__ import annotations

import json
from html.parser import HTMLParser

import pytest
from fastapi import FastAPI
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from starlette.testclient import TestClient

from tests.visitor_flow import readable
from ux_compose import App, Component, MorphState, action, bind, control, div, input_, button, update_with
from ux_compose.author import act, field, post_form
from ux_dom.dom.src.htmltags import option, select, textarea

EVIL = '<b>"x'
ORIGIN = {"origin": "http://testserver"}  # a browser sends it with every form post


class Forms(HTMLParser):
    """The forms of a page: action, and name → value of what a submit sends."""

    def __init__(self, html: str):
        super().__init__()
        self.forms: list[dict] = []
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "form":
            self.forms.append({"to": attrs.get("action"), "method": attrs.get("method"), "fields": {}})
        elif tag == "input" and self.forms and attrs.get("name"):
            self.forms[-1]["fields"][attrs["name"]] = attrs.get("value", "")

    def of(self, name: str, **args) -> dict:
        return next(
            f for f in self.forms
            if f["fields"].get("_ux_action") == name
            and all(json.loads(f["fields"].get("_ux_args", "{}")).get(k) == v for k, v in args.items())
        )


class Bag(Component):
    id = "bag"
    lines = MorphState(())
    placed = 0

    def render(self):
        return div(
            f"lines={len(self.lines)}",
            *(act("bag.add", f"Add {sku}", sku=sku) for sku in ("oak", "elm")),
            post_form(
                field("note"),
                input_(type="password", name="pin"),
                textarea("", name="long"),
                select(option("a", value="a", selected=True), option("b", value="b"), name="size"),
                input_(type="checkbox", name="gift", value="yes"),
                input_(type="text", name="code", autocomplete="one-time-code"),
                button("Send", type="submit", **bind(self.send)),
            ),
            act("bag.place", "Place order"),
            id=self.id,
        )

    @action(caps=())
    def add(self, sku: str = ""):
        self.lines = (*self.lines, sku)
        return update_with(self)

    @action(caps=())
    def send(self, note: int = 0, **rest):
        return update_with(self)

    @action(caps=(), once=True)
    def place(self):
        type(self).placed += 1
        self.lines = ()
        return update_with(self)


class Secret(Component):
    id = "secret"

    def render(self):
        return div(post_form(input_(type="password", name="word"), button("Save", type="submit", **bind(self.save))), id=self.id)

    @action(caps=())
    def save(self, word: str = ""):
        return update_with(self)


@pytest.fixture
def site(monkeypatch):
    monkeypatch.setattr(Bag, "placed", 0)
    app = App.boot("Doors", strict_caps=True)
    app.add(Bag, Secret)
    asgi = FastAPI()
    app.use_channel(asgi_app=asgi)
    asgi.state.page = lambda: None

    @asgi.get("/shop")
    def shop():
        return asgi.state.page() or HTMLResponse(str(app.behavior.get("bag").render()))

    @asgi.get("/plain")
    def plain():
        return HTMLResponse("<p>no form</p>", headers={"cache-control": "public, max-age=60"})

    @asgi.get("/secret")
    def secret():
        return HTMLResponse(str(app.behavior.get("secret").render()))

    client = TestClient(asgi, follow_redirects=False, headers={"accept": "text/html"})
    client.asgi, client.app_ = asgi, app
    return client


def submit(client, form, page="/shop?q=1", **typed):
    return client.post(form["to"], data={**form["fields"], **typed}, headers={**ORIGIN, "referer": f"http://testserver{page}"})


def test_a_post_runs_and_goes_back_to_the_page(site):
    form = Forms(site.get("/shop?q=1").text).of("bag.add", sku="oak")
    assert (form["to"], form["method"]) == ("/ux-channel/action", "post")
    r = submit(site, form)
    assert (r.status_code, r.headers["location"]) == (303, "/shop?q=1")
    assert "lines=1" in site.get("/shop").text


def test_the_cap_knows_its_page_without_a_referer(site):
    form = Forms(site.get("/shop?q=1").text).of("bag.add", sku="oak")
    r = site.post(form["to"], data=form["fields"], headers=ORIGIN)
    assert (r.status_code, r.headers["location"]) == (303, "/shop?q=1")


def test_a_double_click_places_one_order(site):
    form = Forms(site.get("/shop").text).of("bag.place")
    assert [submit(site, form).status_code for _ in range(2)] == [303, 303]
    assert Bag.placed == 1


def test_two_clicks_on_add_add_two(site):
    form = Forms(site.get("/shop").text).of("bag.add", sku="elm")
    assert [submit(site, form).status_code for _ in range(2)] == [303, 303]
    assert "lines=2" in site.get("/shop").text


def test_a_refused_form_comes_back_with_the_error_and_the_typed_text(site):
    form = Forms(site.get("/shop?q=1").text).of("bag.send")
    r = submit(site, form, note=EVIL, long=EVIL, size="b", gift="yes", pin="31415926535897", code="27182818284590")
    assert r.status_code == 422 and "no-store" in r.headers["cache-control"]
    assert EVIL not in r.text
    seen = readable(r.text)  # Caps are hex: a value inside one shows only when decoded
    assert "args_hash" in seen and "31415926535897" not in seen and "27182818284590" not in seen
    again = Forms(r.text).of("bag.send")
    assert again["fields"]["note"] == EVIL
    assert 'aria-invalid="true"' in r.text and 'id="bag.send-note-refused"' in r.text
    assert "&lt;b&gt;" in r.text.split("<textarea")[1].split("</textarea>")[0]
    assert 'selected="selected" value="b"' in r.text and 'checked="checked"' in r.text
    assert r.text.count('role="alert"') == 2, "one message for the form, one at the field"
    fixed = submit(site, again, page="/ux-channel/action", note="5")
    assert (fixed.status_code, fixed.headers["location"]) == (303, "/shop?q=1")


def test_a_refused_form_of_a_child_comes_back_on_the_page_of_its_parent(site):
    site.asgi.state.page = lambda: HTMLResponse(str(div("the shop", Bag())))
    r = submit(site, Forms(site.get("/shop").text).of("bag.send"), note=EVIL)
    assert r.status_code == 422 and "the shop" in r.text
    assert Forms(r.text).of("bag.send")["fields"]["note"] == EVIL and "bag.send-note-refused" in r.text

def test_markup_in_the_error_is_text(site):
    app = site.app_

    @app._channel.registry.before
    def refuse(intent, args):
        from ux_channel import Result

        return Result.failure("validation", EVIL, fields={"note": [EVIL]})

    r = submit(site, Forms(site.get("/shop").text).of("bag.send"), note="5")
    assert r.status_code == 422 and EVIL not in r.text and r.text.count("&lt;b&gt;") >= 2


def test_only_the_refused_form_of_several_shows_the_error(site):
    form = Forms(site.get("/shop").text).of("bag.add", sku="elm")
    form["fields"]["_ux_cap"] += "x"
    r = submit(site, form)
    assert r.status_code == 422 and r.text.count('role="alert"') == 1
    assert r.text.index('role="alert"') > r.text.index("Add oak")


@pytest.mark.parametrize("answer, status", [
    (lambda: RedirectResponse("/login"), 303),
    (lambda: JSONResponse({"no": 1}, 403), 403),
    (lambda: HTMLResponse("gone", 404), 404),
])
def test_the_page_checks_access_again(site, answer, status):
    form = Forms(site.get("/shop").text).of("bag.send")
    site.asgi.state.page = answer
    r = submit(site, form, note="bad")
    assert r.status_code == status and "bag" not in r.text
    assert r.headers.get("location") == ("/login" if status == 303 else None)


def test_a_page_that_does_not_show_the_form_gives_the_short_page(site):
    form = Forms(site.get("/shop").text).of("bag.send")
    site.asgi.state.page = lambda: HTMLResponse("<p>closed</p>")
    r = submit(site, form, note="bad")
    assert r.status_code == 422 and "closed" not in r.text
    assert 'href="/shop"' in r.text and "note" in r.text


def test_a_page_that_never_ends_gives_the_short_page(site, monkeypatch):
    import asyncio

    from starlette.responses import StreamingResponse

    async def forever():
        yield b"<p>live</p>"
        await asyncio.Event().wait()

    form = Forms(site.get("/shop").text).of("bag.send")
    monkeypatch.setattr("ux_compose.wire.boot.PAINT_S", 0.05)
    site.asgi.state.page = lambda: StreamingResponse(forever(), media_type="text/html")
    r = submit(site, form, note="bad")
    assert r.status_code == 422 and "live" not in r.text and "note" in r.text


def test_no_second_form_while_the_first_click_may_still_run(site):
    from ux_channel import Result

    form = Forms(site.get("/shop").text).of("bag.place")
    site.app_._channel.registry.before(lambda intent, args: Result.failure("unavailable", "still working"))
    r = submit(site, form)
    assert r.status_code == 422 and "still working" in r.text
    assert not [f for f in Forms(r.text).forms if f["fields"].get("_ux_action") == "bag.place"]


def test_a_form_in_a_request_cannot_set_what_the_page_shows(site):
    r = site.get("/shop", headers={"ux_compose.refused": "x", "ux-compose-refused": "x"})
    assert 'role="alert"' not in r.text


def test_pages_with_caps_are_not_stored(site):
    assert site.get("/shop").headers["cache-control"] == "private, no-store"
    assert site.get("/plain").headers["cache-control"] == "public, max-age=60"


def test_a_password_is_never_painted_back(site):
    form = Forms(site.get("/secret").text).of("secret.save")
    form["fields"]["_ux_cap"] += "x"
    r = submit(site, form, page="/secret", word="hunter2-long")
    assert r.status_code == 422 and 'role="alert"' in r.text and "hunter2" not in r.text


def test_a_form_without_an_action_is_a_mistake_of_the_author():
    with pytest.raises(ValueError, match="one submit button"):
        post_form(field("q"), button("Go", type="submit"))


def test_a_second_action_button_is_a_mistake_of_the_author():
    """The hidden fields name one action: without the script "Delete" would run "Keep"."""
    keep = button("Keep", type="submit", **control("k.keep"))
    for second in (button("Delete", **control("k.drop")), input_(type="submit", value="Delete", **control("k.drop"))):
        with pytest.raises(ValueError, match="one submit button"):
            post_form(keep, second)
    post_form(keep, button("Show", type="button", **control("k.show")))


@pytest.mark.parametrize("words", ["billing cc-number", "section-pay CC-CSC", "username current-password"])
def test_a_secret_is_known_by_any_word_of_autocomplete(words):
    from ux_compose.author import _show_refused
    from ux_compose.visitor import Refused

    group = div(input_(type="text", name="n", autocomplete=words))
    _show_refused(group, Refused("a.b", {}, "no", typed={"n": "4111"}))
    assert "4111" not in str(group)


def test_without_a_channel_the_form_has_no_address():
    from ux_compose.wire.caps import live_channel, register_live_channel

    kept = live_channel()
    register_live_channel(None)
    try:
        html = str(post_form(button("Go", type="submit", **control("a.b"))))
    finally:
        register_live_channel(kept)
    assert 'method="post"' in html and "action=" not in html.replace("data-ux-action=", "").replace("data-channel-action=", "")


def test_production_without_redis_warns_about_used_once_caps(monkeypatch, caplog):
    monkeypatch.delenv("REDIS_URL", raising=False)
    monkeypatch.delenv("DEBUG", raising=False)
    with pytest.warns(UserWarning, match="allow_memory_stores"):
        App.boot("Prod").use_channel(asgi_app=FastAPI(), secret="only-for-tests-0123456789-abcdefghijklmnop")
    assert "accepts a used once-Cap" in caplog.text


def test_several_inputs_of_one_name():
    """One error for the group, the chosen radio button, and each text in its own field."""
    from ux_compose.author import _show_refused
    from ux_compose.visitor import Refused

    group = div(
        *(input_(type="radio", name="size", value=v, checked=v == "s") for v in "sml"),
        *(input_(type="text", name="guest") for _ in range(3)),
    )
    _show_refused(group, Refused("a.b", {}, "no", {"size": ["sold out"]}, {"size": "m", "guest": ["Ann", "Bo"]}))
    html = str(group)
    assert html.count("sold out") == 1
    assert [i.attributes["value"] for i in group.children if i.attributes.get("checked")] == ["m"]
    assert [i.attributes["value"] for i in group.children if i.attributes.get("name") == "guest"] == ["Ann", "Bo", ""]
