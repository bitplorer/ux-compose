"""A page is painted once for a request, with what of its address it takes. An action has no address."""
from __future__ import annotations

import textwrap

import pytest
from starlette.testclient import TestClient

from tests.visitor_flow import browser_intent, post, visit
from ux_compose.build import build

PAGE = """
from ux_compose import Component, MorphState, ValidationError, action, bind, button, div

painted = []

class Sku(Component):
    n = MorphState(0)

    def render(self{params}):
        painted.append(1)
        {line}
        return div("page", {shown}, button("No", **bind(self.no)), id=self.id)

    @action
    def no(self):
        raise ValidationError("Sold out")
"""


def _app(tmp_path, name, params, line="pass", shown="", **settings):
    pages = tmp_path / name / "routes" / "shop" / "[area]"
    pages.mkdir(parents=True)
    (tmp_path / name / "__init__.py").write_text("", encoding="utf-8")
    source = textwrap.dedent(PAGE).format(params=params, line=line, shown=shown or "''")
    (pages / "[sku].py").write_text(source, encoding="utf-8")
    return build(tmp_path / name, **settings)[1]


@pytest.mark.parametrize("host", ["fastapi", "asgi"])
def test_an_error_in_a_page_with_an_address_comes_through_as_it_is(tmp_path, host, caplog):
    fails = "sku + 1 if len(painted) == 1 else None"
    asgi = _app(tmp_path, f"wrong_{host}", ', sku="none", area="none"', fails, live="null", host=host)
    try:  # Starlette raises it here, the plain ASGI host logs it
        assert TestClient(asgi).get("/shop/wood/oak").status_code == 500
        said = caplog.text
    except TypeError as error:
        said = str(error)
    assert "can only concatenate str" in said and "address of the page" not in said


@pytest.mark.parametrize("host", ["fastapi", "asgi"])
@pytest.mark.parametrize(("name", "params", "line"), [
    ("one", ', sku="none"', 'assert sku == "oak"'),
    ("rest", ", **address", 'assert address == dict(area="wood", sku="oak")'),
    ("none", "", "pass"),
])
def test_a_page_gets_what_of_its_address_it_takes(tmp_path, host, name, params, line):
    asgi = _app(tmp_path, f"{name}_{host}", params, line, live="null", host=host)
    assert "page" in TestClient(asgi).get("/shop/wood/oak").text


@pytest.mark.parametrize(("name", "params", "shown", "painted"), [
    ("takes", ', sku="none"', "sku", False),
    ("rest", ", **address", "str(address)", False),
    ("not", "", "", True),
])
def test_a_refused_action_says_so_and_paints_no_page_with_a_default(tmp_path, name, params, shown, painted):
    asgi = _app(tmp_path, f"refused_{name}", params, shown=shown)
    cookie, page = visit(asgi, path="/shop/wood/oak")
    answer = post(asgi, cookie, browser_intent(page, "sku.no"))
    assert answer.status_code == 422 and "Sold out" in answer.text
    assert ("page" in answer.text) is painted
