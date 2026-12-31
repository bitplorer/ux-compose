"""``level=`` and ``live=`` of ``build()`` do what the docs say, or it raises (#199)."""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest
from starlette.testclient import TestClient
from ux_dom import Channel, Document, XElement

from ux_compose.brand import brand_wrap
from ux_compose.build import build
from ux_compose.scaffold import create_app

OFFLINE, CHANNEL, MOTION, RAISES = 1, 2, 3, ValueError
TABLE = {
    "auto": {"auto": MOTION, "channel": MOTION, "null": OFFLINE},
    1: {"auto": OFFLINE, "channel": RAISES, "null": OFFLINE},
    2: {"auto": CHANNEL, "channel": CHANNEL, "null": RAISES},
    3: {"auto": MOTION, "channel": MOTION, "null": RAISES},
    0: {"auto": RAISES, "null": RAISES},
    4: {"auto": RAISES, "null": RAISES},
}


@pytest.fixture
def shop(tmp_path, monkeypatch):
    monkeypatch.delenv("REDIS_URL", raising=False)
    monkeypatch.setenv("UX_CHANNEL_SECRET", "only-for-tests-0123456789-abcdefghijklmnop")
    routes = tmp_path / "level_live_shop" / "routes"
    routes.mkdir(parents=True)
    (routes / "index.py").write_text("class Index:\n    def render(self):\n        return '<p>shop</p>'\n", encoding="utf-8")
    return routes.parent


@pytest.mark.parametrize("host", ["asgi", "fastapi"])
@pytest.mark.parametrize(("level", "live", "wanted"), [(lv, li, w) for lv, row in TABLE.items() for li, w in row.items()])
def test_level_and_live_agree_or_raise(shop, host, level, live, wanted):
    if wanted is RAISES:
        with pytest.raises(ValueError, match="level"):
            build(shop, host=host, level=level, live=live)
        return
    app = build(shop, host=host, level=level, live=live)
    asgi = app.asgi
    assert int(app.level) == wanted
    assert (app._channel is not None) is (wanted >= CHANNEL)
    assert app._motion is (wanted == MOTION)
    with TestClient(asgi) as http:
        assert "<p>shop</p>" in http.get("/").text
        assert http.post("/ux-channel/action", json={}).status_code in ((400, 401, 403, 422) if wanted >= CHANNEL else (404, 405))


def test_create_app_writes_no_level_that_build_refuses(tmp_path):
    with pytest.raises(ValueError, match="unknown level 0"):
        create_app(tmp_path / "zero", level=0)
    assert not (tmp_path / "zero").exists()


@pytest.mark.parametrize("host", ["asgi", "fastapi"])
def test_a_level_1_scaffold_runs_without_a_channel_or_a_secret(tmp_path, host):
    """The files that ``create-app --level 1`` writes, untouched, in their own process."""
    root = create_app(tmp_path / "offline", name="offline", level=1, host=host)
    probe = (
        "import app\n"
        "from starlette.testclient import TestClient\n"
        "assert app._app._channel is None and int(app._app.level) == 1\n"
        "assert app._app.dispatch('hello.inc')\n"
        "http = TestClient(app.asgi)\n"
        "page = http.get('/hello').text\n"
        "assert 'hello.inc' in page and '/css/' in page and '/ux-channel/static/' not in page\n"
        "assert http.post('/ux-channel/action', json={}).status_code == 404\n"
    )
    env = {k: v for k, v in os.environ.items() if k not in ("UX_CHANNEL_SECRET", "UX_BEHAVIOR_SECRET", "DEBUG")}
    src = str(Path(__file__).resolve().parents[2] / "src")
    env["PYTHONPATH"] = os.pathsep.join([str(root), src])
    done = subprocess.run([sys.executable, "-c", probe], cwd=root, env=env, capture_output=True, text=True, timeout=120)
    assert done.returncode == 0, done.stderr
    assert done.stderr.count("has no Channel") == 1
    assert "hello.inc, hello.pulse" in done.stderr


SCRIPT = "/ux-channel/static/ux-channel.js"


@pytest.mark.parametrize("host", ["asgi", "fastapi"])
@pytest.mark.parametrize("shell", ["document", "brand", "own"])
def test_the_page_loads_the_channel_script_only_with_a_channel(shop, host, shell):
    document = Document(head=[], body=[], ensure_csrf_token=False).use(XElement(), Channel.optional(bridge=True))
    wrap = {"document": document, "brand": brand_wrap(document, brand="Acme"), "own": lambda *child: document(*child)}[shell]
    for live, loads in (("null", False), ("auto", True)):  # the same Document, offline first
        result = build(shop, host=host, live=live, document=document, wrap=wrap)
        page = TestClient(result.asgi).get("/").text
        assert (SCRIPT in page) is loads
        assert ("ux-bridge.js" in page) is loads
        assert "x_element.js" in page and "<p>shop</p>" in page


ROUTE = '''
from ux_compose import Component, action

class Base(Component):
    def render(self):
        return "<p>cart</p>"

    @action(caps=())
    def add(self):
        return None

class Cart(Base):
    id = "cart"

class Plain(Component):
    id = "plain"
    def render(self):
        return "<p>plain</p>"
'''


@pytest.mark.parametrize(("live", "level", "warns"), [("null", "auto", True), ("auto", 1, True), ("auto", 2, False)])
def test_actions_without_a_channel_are_named_once(shop, caplog, live, level, warns):
    (shop / "routes" / "cart.py").write_text(ROUTE, encoding="utf-8")
    result = build(shop, live=live, level=level)
    http = TestClient(result.asgi)
    assert "Channel" not in http.get("/cart").text + http.get("/cart").text
    said = [r.getMessage() for r in caplog.records if r.name == "ux_compose.build"]
    assert [m.split()[0] for m in said] == (["Base", "Cart"] if warns else [])
    assert all("add" in m and "level=2" in m and "cart.py" in m for m in said)
    assert not any("Plain" in m for m in said)
