"""The examples: what they may not teach, and that their buttons work."""
from __future__ import annotations

import ast
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT))

from ux_compose import App


def test_examples_never_import_channel():
    root = ROOT / "examples"
    forbidden = {"ux_channel", "cek", "cek_host"}
    violations = []
    for p in root.rglob("*.py"):
        tree = ast.parse(p.read_text(encoding="utf-8"), filename=str(p))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for a in node.names:
                    if a.name.split(".")[0] in forbidden:
                        violations.append(f"{p}: import {a.name}")
            elif isinstance(node, ast.ImportFrom):
                mod = node.module or ""
                if mod.split(".")[0] in forbidden:
                    violations.append(f"{p}: from {mod}")
    assert violations == [], violations


_SOFT_FLOOR = (
    "document = None",
    "if document is not None",
    "unlock skipped",
    "Channel absent — live mint skipped",
    "when unlocked",
    "Unlocking L2",
    "no Channel required",
    "when Channel available",
    "degrades if Channel absent",
    "app = asgi = bundle = document = None",
    "if scene is None",
    "if scene is not None",
    "Without ux-motion",
)


def test_examples_no_document_absent_or_unlock_soft():
    """Examples must not teach Document-absent / unlock / optional-motion floors."""
    root = ROOT / "examples"
    hits = []
    for p in root.rglob("*.py"):
        text = p.read_text(encoding="utf-8")
        rel = p.relative_to(ROOT)
        for needle in _SOFT_FLOOR:
            if needle in text:
                hits.append(f"{rel}: {needle!r}")
    assert hits == [], hits


@pytest.mark.parametrize(
    "package, path, action",
    [("page_unit_demo", "/hello", "hello.inc"), ("live_asgi_app", "/", "livecounter.inc")],
)


def test_the_button_of_a_page_unit_example_counts(package, path, action):
    """The page signs an action the app has, and its args survive the HTML."""
    res = _press(ROOT / "examples" / package, path, action)
    assert res.status_code == 200, res.text
    assert "1</" in str(res.json()["ops"])


CARTS = [
    (doc, i, block)
    for doc in ("README.md", "START_HERE.md", "docs/guides/SNIPPETS.md")
    for i, block in enumerate(
        re.findall(r"```python\n(.*?)```", (ROOT / doc).read_text(encoding="utf-8"), re.S)
    )
    if "class Cart(Component)" in block and "button(" in block
]


@pytest.mark.parametrize("block", [c[2] for c in CARTS], ids=[f"{d}-{i}" for d, i, _ in CARTS])
def test_every_button_of_a_cart_in_the_docs_names_an_action(tmp_path, block):
    page = tmp_path / "shop" / "routes" / "cart.py"
    page.parent.mkdir(parents=True)
    page.write_text(block.split("\napp = App.boot")[0], encoding="utf-8")
    res = _press(tmp_path / "shop", "/cart", "cart.add", buttons=block.count("button(\""))
    assert res.status_code == 200, res.text


def _press(package, path, action, buttons=1):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from tests.intent_from_control import intent_from_control

    asgi = FastAPI()
    app = App.boot("Ex", level=1)
    app.use_channel(asgi_app=asgi)
    app.mount(
        package,
        asgi_app=asgi,
        base="routes",
        fail_closed=True,
        bind_pages=True,
    )
    client = TestClient(asgi, base_url="https://testserver")
    html = client.get(path).text
    assert html.count(f'data-channel-action="{action}"') == buttons, html
    intent = intent_from_control(html, action)
    return client.post("/ux-channel/action", json=intent, headers={"X-Channel": "1"})
