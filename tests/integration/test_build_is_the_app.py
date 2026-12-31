"""``app = build(__file__, name="Shop")``: one line, one value, with the shell, the CSS and ``components/``."""
import re
import textwrap

import pytest
from starlette.testclient import TestClient
from ux_dom import Channel, Csp, Document, XElement
from ux_dom.dom import title

from tests.visitor_flow import browser_intent, forget_modules_of, post, visit
from ux_compose import build
from ux_compose.surfaces import SurfaceError

PAGE = """
from ux_compose import Component, div

class Index(Component):
    def render(self):
        return div("hello")
"""
CART = """
from ux_compose import Component, MorphState, action, bind, button, div

class Cart(Component):
    count = MorphState(0)

    def render(self, title="Cart"):
        return div(f"{title}: {self.count}", button("Add", **bind(self.add)))

    @action
    def add(self):
        self.count += 1
"""


@pytest.fixture
def app_of(tmp_path, monkeypatch):
    """Writes the files of an app, and builds it from its ``app.py`` as a user does."""
    root = tmp_path / "shop"
    monkeypatch.syspath_prepend(str(root))

    def start(files=(), **settings):
        for name, text in {"app.py": "", "routes/index.py": PAGE, **dict(files)}.items():
            (root / name).parent.mkdir(parents=True, exist_ok=True)
            (root / name).write_text(textwrap.dedent(text), encoding="utf-8")
        return build(root / "app.py", name="Shop", **settings)

    yield start
    forget_modules_of(root)


@pytest.mark.parametrize("host", ["fastapi", "asgi"])
def test_the_app_is_what_build_returns(app_of, tmp_path, host):
    app = app_of(host=host)
    client = TestClient(app)
    page = client.get("/").text
    assert page.lower().startswith("<!doctype html") and re.search(r"<title>\s*Shop\s*</title>", page) and "hello" in page
    assert 'charset="utf-8"' in page and 'name="viewport"' in page and "ux-channel.js" in page
    assert 'href="/css/output.css"' in page and client.get("/css/output.css").status_code == 404
    css = tmp_path / "shop/assets/static/file/css/output.css"
    css.parent.mkdir(parents=True)
    css.write_text("a{}", encoding="utf-8")
    assert client.get("/css/output.css").text == "a{}"
    assert app.channel and app.asgi and app.bundle.route_table[0]["path"] == "/"


def _headers(app):
    sent = TestClient(app).get("/").headers
    return {name: re.sub(r"nonce-[^']+", "nonce", value) for name, value in sent.items() if name not in ("content-length", "set-cookie")}


@pytest.mark.parametrize("host", ["fastapi", "asgi"])
def test_the_shell_of_build_is_as_strict_as_the_one_that_create_app_wrote(app_of, host):
    written = Document(head=[title("Shop")], body=[], ensure_csrf_token=False).use(XElement(), Csp.auto(), Channel.optional())
    given = _headers(app_of(host=host, document=written))
    assert "script-src" in given["content-security-policy"]
    assert _headers(app_of(host=host)) == given


def test_in_production_it_needs_a_secret(app_of, monkeypatch):
    for name in ("DEBUG", "UX_CHANNEL_ENV", "UX_CHANNEL_SECRET", "UX_BEHAVIOR_SECRET"):
        monkeypatch.delenv(name, raising=False)
    with pytest.raises(Exception, match="(?i)secret"):
        app_of()


def test_a_page_of_text_stays_text_in_the_shell(app_of):
    page = PAGE.replace('div("hello")', '"<p>hello</p>"')
    assert "<p>hello</p>" in TestClient(app_of({"routes/index.py": page})).get("/").text


def test_a_component_in_its_folder_belongs_to_the_app(app_of):
    page = PAGE.replace("class Index", "from components.cart import Cart\n\nclass Index").replace('"hello"', "Cart()")
    app = app_of({"components/cart.py": CART, "routes/index.py": page})
    cookie, page = visit(app)
    assert post(app, cookie, browser_intent(page, "cart.add")).status_code == 200
    assert "Cart: 1" in visit(app, cookie)[1] and "Cart: 0" in visit(app)[1]


@pytest.mark.parametrize("name", ["a_cart", "my_cart"])
def test_so_does_an_object_with_its_inputs_and_then_its_class_alone_does_not(app_of, name):
    """``uxcompose add cart`` writes the class, the app gives it its inputs in a second file, before or after it by name."""
    app = app_of({
        "components/cart.py": CART,
        f"components/{name}.py": "from components.cart import Cart\n\ncart = Cart(title='Mine')\nsecond = Cart(id='second')\n",
        "routes/index.py": PAGE.replace("class Index", f"from components.{name} import cart\n\nclass Index").replace('"hello"', "cart"),
    })
    assert "Mine: 0" in visit(app)[1]
    assert set(app.behavior.components()) == {"index", "cart", "second"}


def test_only_what_has_state_or_actions_and_no_private_file(app_of):
    plain = "from ux_compose import Component, div\n\nclass Badge(Component):\n    def render(self):\n        return div('x')\n"
    app = app_of({"components/badge.py": plain, "components/_draft.py": CART, "components/forms/cart.py": CART})
    assert set(app.behavior.components()) == {"index", "cart"}


def test_one_file_under_two_names_with_an_object_is_an_error(app_of, tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(tmp_path))
    page = PAGE.replace("class Index", "import components.mine, shop.components.mine\n\nclass Index")
    with pytest.raises(SurfaceError, match="components.mine and as shop.components.mine"):
        app_of({"components/cart.py": CART, "routes/index.py": page,
                "components/mine.py": "from components.cart import Cart\n\ncart = Cart(title='Mine')\n"})


def test_a_component_that_does_not_load_stops_the_start(app_of):
    with pytest.raises(SurfaceError, match="broken.py: .*nothing"):
        app_of({"components/broken.py": "import nothing_there\n"})