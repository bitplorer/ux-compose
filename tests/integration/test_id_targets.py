"""An op reaches the element with exactly this id, whatever characters the id has."""
from __future__ import annotations

import json
from pathlib import Path

import pytest
import ux_channel
from ux_behavior import update

from tests.chrome import Chrome, wait_for
from ux_compose import Component, focus, morph_play, update_with
from ux_compose.dom import TrustedHtml
from ux_compose.hmr import CLIENT_JS
from ux_compose.wire.caps import ops_to_wire

PLAIN = ("hello", "todo-list", "_x", "-x", "größe")
OTHER = {
    "a b": '[id="a b"]',
    "a.b": '[id="a.b"]',
    "a:b": '[id="a:b"]',
    "1x": '[id="1x"]',
    "[0]": '[id="[0]"]',
    'say "hi"': r'[id="say \"hi\""]',
    "a\\b": r'[id="a\\b"]',
}
TARGETS = {**{name: f"#{name}" for name in PLAIN}, **OTHER}


def _box(name: str) -> Component:
    class Box(Component):
        id = name

        def render(self):
            return TrustedHtml(f'<main><div id="{name}">new</div></main>')

    return Box()


@pytest.mark.parametrize(("name", "target"), TARGETS.items())
def test_the_target_of_a_paint(name, target):
    [paint] = ops_to_wire(update_with(_box(name)))
    [other] = ops_to_wire(morph_play(name, None, component=_box(name)))
    assert paint["target"] == other["target"] == target
    if '"' not in name:
        assert paint["html"] == other["html"] == f'<div id="{name}">new</div>'  # without the shell


@pytest.mark.parametrize(("name", "target"), TARGETS.items())
def test_an_id_in_an_op_of_ux_behavior(name, target):
    if not name.startswith("["):  # there it is a selector already
        [moved] = ops_to_wire(focus(name))
        [paint] = ops_to_wire(update(name))
        assert moved["target"] == paint["target"] == target


def test_a_selector_stays():
    [paint] = ops_to_wire(morph_play("#a > b", None, component=_box("x")))
    [moved] = ops_to_wire(focus('[name="q"]'))
    assert (paint["target"], moved["target"]) == ("#a > b", '[name="q"]')


@pytest.fixture
def browser():
    chrome = Chrome()
    try:
        yield chrome
    finally:
        chrome.close()


def test_the_paint_and_the_focus_reach_that_element(browser):
    """For CSS "#a b" is a <b> inside of #a."""
    client = Path(ux_channel.__file__).with_name("static") / "ux-channel.js"
    browser.evaluate("""document.body.innerHTML = '<p id="a"><b tabindex="0">keep</b></p><div id="a b" tabindex="0">old</div>'; 0""")
    browser.evaluate(client.read_text(encoding="utf-8") + "\n;0")
    ops = ops_to_wire(update_with(_box("a b"), extra_ops=[focus("a b")]))
    ops[0]["html"] = ops[0]["html"].replace("<div ", '<div tabindex="0" ')
    browser.evaluate(f"uxChannel.applyResult({json.dumps({'v': '1', 'ok': True, 'ops': ops})}).then(() => 0)")
    assert browser.evaluate("document.getElementById('a b').textContent") == "new"
    assert browser.evaluate("document.querySelector('b').textContent") == "keep"
    assert browser.evaluate("document.activeElement.id") == "a b"


def test_a_reload_after_a_save_finds_the_field_again_by_any_name(browser):
    """The page of a worker that came back: the fields have no id, and the first has another name."""
    page = '<div id="box"><input name="ab"><input name="a&quot;b\\c"></div>'
    browser.evaluate(f"""
        window.sockets = [];
        window.WebSocket = class {{ constructor(url) {{ if (url.endsWith("/hmr")) sockets.push(this); }} }};
        window.fetch = async () => ({{ ok: true, headers: {{ get: () => "text/html" }}, text: async () => {json.dumps(page)} }});
        document.body.innerHTML = {json.dumps(page)};
        window.before = document.querySelectorAll("input")[1];
        before.focus(); 0""")
    browser.evaluate(CLIENT_JS.replace("location.href", '"http://app.test/"') + "\n;0")
    browser.evaluate("sockets.at(-1).onclose({ code: 1012 }); 0")
    wait_for(browser, "sockets.length > 1")
    browser.evaluate("sockets.at(-1).onopen(); 0")
    wait_for(browser, "!before.isConnected && document.activeElement !== document.body")
    assert browser.evaluate("document.activeElement.name") == 'a"b\\c'
