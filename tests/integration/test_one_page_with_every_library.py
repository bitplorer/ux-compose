"""One page with every ux-* library, under ``uxcompose serve dev`` in Chrome.

Sign-in and a dialog of ux-components (opened with ux-motion), a refused form, a list and a
chart of ux-bridges. Then a save restarts the workers, and the visitor keeps everything.

It needs ux-components and ux-bridges, which are no dependency of ux-compose. CI installs them,
and so does the daily job ``newest-mains``. By hand, next to an installed ux-compose with its pins:

    pip install --no-deps "ux-components @ git+https://github.com/bitplorer/ux-components.git" \
        "ux-bridges @ git+https://github.com/bitplorer/ux-bridges.git"

Chart.js and SortableJS come from jsDelivr, as in an app.
"""
from __future__ import annotations

import importlib
import json
import os
from textwrap import dedent

import httpx
import pytest

from tests.chrome import Chrome, wait_for
from tests.integration.test_serve_dev_smoke import HANG, _start, _stop, _wait

for library in ("ux_components", "ux_bridges"):
    if "CI" in os.environ:  # a skip there would hide that the test never runs
        importlib.import_module(library)
    else:
        pytest.importorskip(library)

PAGE = dedent('''\
    from ux_bridges import chart, sortable
    from ux_components.dialog import Dialog
    from ux_components.login import Login as LoginCard
    from ux_compose import (
        Component, MorphState, ValidationError, action, bind, button, current_user, div, input_, p, post_form,
        section, update_with,
    )

    TASKS = {"a": "Buy linen", "b": "Cut the cloth", "c": "Sew"}
    MONTHS = ["Jan", "Feb", "Mar"]


    class Login(LoginCard):
        id = "login"

        def __init__(self):
            super().__init__(on_login=self.check, signed_in=self.greet)

        def check(self, email, password):
            return "ann" if password == "correct horse 1" else None

        def greet(self):
            return f"Hello {current_user()}"


    class Ask(Dialog):
        id = "ask"


    class Tasks(Component):
        id = "tasks"
        order = MorphState(["a", "b", "c"])

        @action
        def reorder(self, order: list[str]):
            if sorted(order) == sorted(TASKS):
                self.order = order
            return update_with(self)

        def render(self):
            items = [(key, TASKS[key]) for key in self.order]
            return section(
                sortable("task-list", items, on_change=bind(self.reorder), label="Tasks"),
                p("Saved: " + " ".join(self.order)),
                id=self.id,
            )


    class Sales(Component):
        id = "sales"
        month = MorphState("")

        @action
        def open(self, dataset: int, index: int):
            if 0 <= index < len(MONTHS):
                self.month = MONTHS[index]
            return update_with(self)

        def render(self):
            data = {"labels": MONTHS, "datasets": [{"label": "Sales", "data": [3, 5, 2]}]}
            return section(
                chart("sales-chart", "bar", data, label="Sales per month", on_click=bind(self.open)),
                p(f"Month: {self.month}"),
                id=self.id,
            )


    class Note(Component):
        id = "note"
        text = MorphState("")

        @action
        def save(self, text: str = ""):
            if len(text) < 3:
                raise ValidationError("Not saved", fields={"text": "Write three letters or more"})
            self.text = text
            return update_with(self)

        def render(self):
            return section(
                post_form(
                    input_(name="text", id="note-text", aria_label="Note"),
                    button("Save", type="submit", id="note-save", **bind(self.save)),
                ),
                p(f"Note: {self.text}"),
                id=self.id,
            )


    class Desk(Component):
        id = "desk"

        def render(self):
            return div(p("Version 1"), p(f"User: {current_user()}"), Login(), Ask(), Note(), Tasks(), Sales(), id=self.id)
''')


def _write_page(root):
    (root / "routes" / "desk.py").write_text(PAGE, encoding="utf-8")
    (root / "app.py").write_text(dedent('''\
        from ux_bridges import adapters
        from ux_compose import build
        from ux_dom import Channel, Csp, Document, XElement
        from ux_dom.dom import link, title
        from ux_motion import Motion, MotionChannel

        document = Document(
            head=[title("Desk"), link(rel="stylesheet", href="/css/output.css")], body=[], ensure_csrf_token=False
        ).use(XElement(), Csp.auto(), Channel.optional(bridge=True), adapters("chart", "sortable"), Motion(), MotionChannel())
        app = build(__file__, document=document)
    '''), encoding="utf-8")


@pytest.fixture
def site(tmp_path):
    root, port, log, _env, proc = _start(tmp_path, _write_page)
    try:
        url = f"http://127.0.0.1:{port}/desk"
        _wait(lambda: httpx.get(url, timeout=HANG).status_code == 200, HANG, "GET /desk 200", log, proc)
        yield root, url, log
    finally:
        stopped = _stop(proc)
    assert stopped, log.read_text(errors="replace")


@pytest.fixture
def chrome():
    browser = Chrome()
    # What went wrong without a visible sign, and which element ux-motion moved.
    browser.call("Page.enable", session=browser.session)
    browser.call(
        "Page.addScriptToEvaluateOnNewDocument",
        {"source": """
            window.wrong = []; window.moved = [];
            addEventListener("error", (e) => {
                const what = e.message || e.target.src || e.target.href;
                if (!what.endsWith("/css/output.css")) wrong.push(what);  // no Tailwind here
            }, true);
            addEventListener("unhandledrejection", (e) => wrong.push(String(e.reason)));
            addEventListener("securitypolicyviolation", (e) => wrong.push(e.violatedDirective + " " + e.blockedURI));
            const animate = Element.prototype.animate;
            Element.prototype.animate = function (...how) { moved.push(this.id); return animate.apply(this, how); };
        """},
        browser.session,
    )
    try:
        yield browser
    finally:
        browser.close()


def _fill(chrome, **values):
    for id, value in values.items():
        chrome.evaluate(f"document.getElementById({json.dumps(id.replace('_', '-'))}).value = {json.dumps(value)}")


def _click(chrome, css):
    chrome.evaluate(f"document.querySelector({json.dumps(css)}).click()")


def _keys(chrome, css, *names, alt=False):
    chrome.evaluate(f"document.querySelector({json.dumps(css)}).focus()")
    codes = {"ArrowRight": 39, "ArrowDown": 40, "Enter": 13}
    for name in names:
        for kind in ("rawKeyDown", "keyUp"):
            chrome.call(
                "Input.dispatchKeyEvent",
                {"type": kind, "key": name, "code": name, "windowsVirtualKeyCode": codes[name], "modifiers": int(alt)},
                chrome.session,
            )


def _shows(chrome, *texts, timeout=30):
    for text in texts:
        wait_for(chrome, f"document.body?.innerText.includes({json.dumps(text)})", timeout)


def test_a_visitor_uses_every_library_and_keeps_the_state_over_a_restart(site, chrome):
    root, url, log = site
    chrome.goto(url)
    _shows(chrome, "User: None")

    # Sign-in: refused, then let in. The page is a new one then.
    _fill(chrome, login_field_email="ann@example.test", login_field_password="wrong horse 1")
    _click(chrome, "#login-form [type=submit]")
    _shows(chrome, "That did not work.")
    _fill(chrome, login_field_password="correct horse 1")
    _click(chrome, "#login-form [type=submit]")
    _shows(chrome, "User: ann", "Hello ann")
    # Without the script a form still posts, but as a page load, and a plain button does nothing.
    wait_for(chrome, "document.readyState === 'complete' && typeof window.uxChannel === 'object'")

    # A form: the error stands at its field, what was typed stays.
    _fill(chrome, note_text="ab")
    _click(chrome, "#note-save")
    _shows(chrome, "Write three letters or more")
    assert chrome.evaluate("document.getElementById('note-text').getAttribute('aria-invalid')") == "true"
    assert chrome.evaluate("document.getElementById('note-text').value") == "ab"
    _fill(chrome, note_text="linen")
    _click(chrome, "#note-save")
    _shows(chrome, "Note: linen")
    assert "Write three letters" not in chrome.evaluate("document.body.innerText")

    # A component that opens with a motion.
    _click(chrome, "#ask-open")
    wait_for(chrome, "document.querySelector('#ask-panel:modal') && moved.includes('ask-panel')")
    _click(chrome, "#ask-dismiss")
    wait_for(chrome, "!document.querySelector('#ask-panel')")

    # The two JavaScript libraries.
    wait_for(chrome, "!!(window.Sortable && Sortable.get(document.querySelector('#tasks ul')))", 30)
    _keys(chrome, 'li[data-id="a"]', "ArrowDown", alt=True)
    _shows(chrome, "Saved: b a c")
    wait_for(chrome, "!!(window.Chart && Chart.getChart(document.querySelector('#sales canvas')))", 30)
    _keys(chrome, "#sales canvas", "ArrowRight", "ArrowRight", "Enter")
    _shows(chrome, "Month: Feb")

    # A save: new workers, and the open page changes by itself.
    chrome.evaluate("window.same = document.querySelector('#sales canvas')")
    page = root / "routes" / "desk.py"
    page.write_text(PAGE.replace("Version 1", "Version 2"), encoding="utf-8")
    try:
        _shows(chrome, "Version 2", timeout=HANG)
    except AssertionError as error:
        raise AssertionError(f"{error}\n{log.read_text(errors='replace')}") from None
    _shows(chrome, "User: ann", "Note: linen", "Saved: b a c", "Month: Feb")
    order = "[...document.querySelectorAll('li[data-id]')].map((item) => item.dataset.id).join(' ')"
    assert chrome.evaluate(order) == "b a c"

    assert chrome.evaluate("document.querySelector('#sales canvas') === same && !!Chart.getChart(same)")

    # The old page works with the new workers, and so does a new load.
    _fill(chrome, note_text="cotton")
    _click(chrome, "#note-save")
    _shows(chrome, "Note: cotton")
    assert chrome.evaluate("wrong") == []
    chrome.goto(url)
    _shows(chrome, "Version 2", "User: ann", "Note: cotton", "Saved: b a c", "Month: Feb")
    assert chrome.evaluate(order) == "b a c"
    assert chrome.evaluate("wrong") == []
