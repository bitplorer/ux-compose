"""A page is painted once for a request, with what of its address it takes. An action has no address."""
from __future__ import annotations

import textwrap

import pytest
from starlette.testclient import TestClient

from tests.visitor_flow import browser_intent, post, visit
from ux_compose.build import build
from ux_compose.component import from_address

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
    return build(tmp_path / name, **settings).asgi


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
    ("each", ", area, sku", 'assert (area, sku) == ("wood", "oak")'),
    ("rest", ", **address", 'assert address == dict(area="wood", sku="oak")'),
])
def test_a_page_gets_its_address(tmp_path, host, name, params, line):
    asgi = _app(tmp_path, f"{name}_{host}", params, line, live="null", host=host)
    assert "page" in TestClient(asgi).get("/shop/wood/oak").text


@pytest.mark.parametrize(("name", "params", "shown"), [
    ("takes", ', area, sku="none"', "sku"),
    ("rest", ", **address", "str(address)"),
])
def test_a_refused_action_says_so_and_paints_no_page_with_a_default(tmp_path, name, params, shown):
    asgi = _app(tmp_path, f"refused_{name}", params, shown=shown)
    cookie, page = visit(asgi, path="/shop/wood/oak")
    answer = post(asgi, cookie, browser_intent(page, "sku.no"))
    assert answer.status_code == 422 and "Sold out" in answer.text
    assert "page" not in answer.text


@pytest.mark.parametrize("host", ["fastapi", "asgi"])
def test_a_number_in_the_address_is_an_int_and_anything_else_is_no_page(tmp_path, host):
    asgi = _app(tmp_path, f"number_{host}", ", area, sku: int", shown="repr(sku + 1)", live="null", host=host)
    client = TestClient(asgi)
    for sku, shown in (("7", "8"), ("0", "1"), ("-3", "-2"), ("9223372036854775807", "9223372036854775808")):
        page = client.get(f"/shop/wood/{sku}")
        assert page.status_code == 200 and f"page{shown}" in page.text
    unknown = client.get("/nothing")
    for sku in ("oak", "007", "+7", "%207", "7%0A", "1_0", "1.0", "-0", "%D9%A3", "9223372036854775808", "9" * 5000):
        page = client.get(f"/shop/wood/{sku}")
        assert (page.status_code, page.text) == (404, unknown.text), sku
    assert client.head("/shop/wood/7").status_code == 200 and client.head("/shop/wood/oak").status_code == 404


@pytest.mark.parametrize(("name", "params", "said"), [
    ("typo", ", area, skuu", r"\[sku\].py: the address has \{sku\}, but Sku.render\(\) does not take it"),
    ("rest_only", ", area, *sku", r"the address has \{sku\}, but Sku.render\(\) does not take it"),
    ("by_place", ", sku, /, area", r"the address has \{sku\}, but Sku.render\(\) does not take it"),
    ("nothing", "", r"the address has \{area\}, but Sku.render\(\) does not take it"),
    ("kind", ", area, sku: list", r"sku of Sku.render\(\) comes from the address, so its type is str or int, not list"),
])
def test_a_page_that_cannot_take_its_address_stops_the_start(tmp_path, name, params, said):
    with pytest.raises(RuntimeError, match=said):
        _app(tmp_path, f"stops_{name}", params, live="null")


SHARED = """
from ux_compose import Component, MorphState, action, bind, button, div

class Card(Component):
    seen = MorphState(0)

    def render(self, title="none", on_open=None, sku=""):
        return div(f"{title} {sku} {self.seen}", button("Open", **bind(self.open)))

    @action
    def open(self):
        self.seen = self.on_open(self.seen)
"""


def test_a_file_can_hold_a_component_with_its_inputs(tmp_path):
    root = tmp_path / "configured"
    (root / "routes" / "shop").mkdir(parents=True)
    (root / "configured_card.py").write_text(SHARED, encoding="utf-8")
    page = "from configured_card import Card\n{name} = Card({id}title='{title}', on_open=lambda seen: seen + {step})\n"
    for file, name, given, title, step in (("card", "card", "", "First", 1), ("shop/[sku]", "sku", "id='second', ", "Shop", 5)):
        (root / "routes" / f"{file}.py").write_text(page.format(name=name, id=given, title=title, step=step), encoding="utf-8")
    import sys

    sys.path.insert(0, str(root))
    try:
        app = build(root)
        asgi = app.asgi
    finally:
        sys.path.remove(str(root))
    cookie, first = visit(asgi, path="/card")
    assert "First  0" in first
    answer = post(asgi, cookie, browser_intent(first, "card.open"))
    assert "First  1" in answer.text
    _, shop = visit(asgi, cookie, "/shop/oak")
    assert "Shop oak 0" in shop and 'id="second"' in shop
    assert {"card", "second"} <= set(app.behavior.components())
    assert (from_address(app.behavior.get("card")), from_address(app.behavior.get("second"))) == ([], ["sku"])
    assert "First  0" in visit(asgi, path="/card")[1]  # another visitor


OWN = "class Cart(Component):\n    def render(self):\n        return div('own page')\n"


@pytest.mark.parametrize("lines", [
    ("from {name}_shared import cart", OWN),
    (OWN, "from {name}_shared import cart"),
    ("from {name}_shared import cart, Basket as Cart",),
])
def test_a_file_with_an_object_and_a_class_of_its_name_stops_the_start(tmp_path, monkeypatch, lines, request):
    """The object would win, and the class may be the page with the checks."""
    name = f"both_{request.node.callspec.indices['lines']}"
    root = tmp_path / name
    (root / "routes").mkdir(parents=True)
    head = "from ux_compose import Component, div\n"
    shared = "class Basket(Component):\n    def render(self):\n        return div('shared')\n\nclass Tray(Basket): ...\n\ncart = Tray()\n"
    (root / f"{name}_shared.py").write_text(head + shared, encoding="utf-8")
    (root / "routes" / "cart.py").write_text(head + "\n".join(lines).format(name=name), encoding="utf-8")
    monkeypatch.syspath_prepend(str(root))
    with pytest.raises(RuntimeError, match=r"cart.py: class Cart and the object Tray\(...\) both have the name of the file"):
        build(root, live="null")
