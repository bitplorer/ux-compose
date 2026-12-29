"""A field that an app makes once and shows to every visitor keeps nothing of any of them."""
from __future__ import annotations

from tests.visitor_flow import boot, browser_post, visit
from ux_compose import (
    Component,
    ValidationError,
    action,
    bind,
    button,
    div,
    input_,
    option,
    post_form,
    select,
    textarea,
)

ONE = option("One", value="one")
TWO = option("Two", value="two")
FIELDS = div(
    input_(name="who", value="start"),
    textarea("start", name="note"),
    input_(name="news", type="checkbox", value="yes"),
    select(ONE, TWO, name="size"),
)


class Ask(Component):
    id = "ask"

    def render(self):
        return div(post_form(FIELDS, button("Send", type="submit", **bind(self.send))), id=self.id)

    @action(caps=())
    def send(self, who: str = "", note: str = "", news: str = "", size: str = ""):
        raise ValidationError("Not sent", fields={"who": "Not this one."})


def _fields(page):
    return page.split("<form")[1].split('<input name="_ux_')[0].split("<button")[0]


def test_what_one_visitor_typed_is_not_on_the_page_of_the_next():
    _app, asgi, _inst = boot(Ask)
    ann, before = visit(asgi)
    typed = {"who": "ann-private", "note": "ann-secret", "news": "yes", "size": "two"}
    refused = browser_post(asgi, ann, "ask.send", typed=typed).text
    for hers in ("ann-private", "ann-secret", "Not this one.", "checked", "selected"):
        assert hers in refused
    assert _fields(visit(asgi)[1]) == _fields(before)
