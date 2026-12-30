"""One component in two panels: doctor warns, and the error of the page names both (#251)."""
from __future__ import annotations

import ast
import sys

import pytest

from ux_compose import App, Component, MorphState, action, div, update_with
from ux_compose.doctor import doctor, scan_shared_content

LOGIN = """
from ux_compose import Component, MorphState, div

class Login(Component):
    id = "login"
    mode = MorphState("login")
    def render(self):
        return div(id=self.id)
"""
SIGN_IN = """
from components.login import Login
from components.dialog import Dialog

class SignIn(Dialog):
    id = "sign_in"
    def content(self):
        return Login()
"""
VOTE = """
from components.login import Login as LoginCard
from components.sheet import Sheet as Base
from ux_compose import div, h2

class Vote(Base):
    id = "vote"
    def content(self):
        return div(h2("Vote"), LoginCard())
"""


def _app(tmp_path, **files):
    folder = tmp_path / "components"
    folder.mkdir()
    for name, source in files.items():
        (folder / f"{name}.py").write_text(source, encoding="utf-8")
    return tmp_path


def _warnings(root):
    return [d for d in doctor([root], fail=False).diagnostics if "Login" in d or "Badge" in d]


def test_doctor_names_both_panels_the_component_and_the_fix(tmp_path):
    root = _app(tmp_path, login=LOGIN, sign_in=SIGN_IN, vote=VOTE)
    [warning] = _warnings(root)
    for word in ("SignIn", "Vote", "Login", "class SecondLogin(Login): id = 'second_login'", "never on one page"):
        assert word in warning
    assert doctor([root], fail=True).ok  # it teaches, it does not stop anything


@pytest.mark.parametrize(
    "second",
    [
        "",
        # A class and an id of its own.
        VOTE.replace("class Vote", "class VoteLogin(LoginCard):\n    id = 'vote_login'\n\nclass Vote").replace("LoginCard())", "VoteLogin())"),
        # A class of its own has an id of its own, also without a line for it.
        VOTE.replace("class Vote", "class VoteLogin(LoginCard):\n    pass\n\nclass Vote").replace("LoginCard())", "VoteLogin())"),
        # Not a panel of the kit.
        VOTE.replace("class Vote(Base)", "class Vote"),
    ],
    ids=["one panel", "own class and id", "own class", "no panel"],
)
def test_doctor_is_silent(tmp_path, second):
    assert _warnings(_app(tmp_path, login=LOGIN, sign_in=SIGN_IN, vote=second)) == []


PARTS = """
from ux_compose import Component, MorphState, action, current_user, div, span

class Login(Component):
    mode = MorphState("login")
    def render(self):
        return div(id=self.id)

class Drawer(Component):
    open = MorphState(False)
    def __init__(self, body="", *, head="", id=""):
        super().__init__(id=id)
        self.body, self.head = body, head
    def content(self):
        return ""
    def render(self):
        return div(self.head, self._panel() if self.open else "", id=self.id)
    def _panel(self):
        return div(self.body, self.content())

class Box(Component):
    def __init__(self, body="", *, id=""):
        super().__init__(id=id)
        self.body = body
    def render(self):
        return div(self.body, id=self.id)
"""


def _page(name, returns, before="pass", more=""):
    return f"""
class {name}(Component):
    open = MorphState(False)
    def render(self):
        {before}
        return {returns}
{more}
"""


FIRST = "first = Drawer(Login(), id='first')\n"


def _scan(tmp_path, **files):
    """``one`` and ``two`` are pages, the rest is in components/."""
    for name, source in {"parts": PARTS, **files}.items():
        folder = tmp_path / ("routes" if name in ("one", "two") else "components")
        folder.mkdir(exist_ok=True)
        head = "" if name == "parts" else "from components.parts import Box, Drawer, Login\nfrom ux_compose import Component, MorphState, current_user, div\n"
        (folder / f"{name}.py").write_text(head + source, encoding="utf-8")
    return scan_shared_content(sorted(tmp_path.rglob("*.py")))


@pytest.mark.parametrize(
    "code, holders",
    [
        ("class A(Drawer):\n    def content(self):\n        return Login()\n", "A and Drawer(id='first')"),
        ("a = Drawer(Login(), id='a')", "Drawer(id='a') and Drawer(id='first')"),
        ("a = Drawer(id='a', body=div(Login()))", "Drawer(id='a') and Drawer(id='first')"),
        ("a = Drawer(id='a', body=lambda target: Login())", "Drawer(id='a') and Drawer(id='first')"),
        ("a = Box(Drawer(Login(), id='b'), id='a')", "Drawer(id='b') and Drawer(id='first')"),
        (_page("A", "div(Login() if self.open else '')"), "A and Drawer(id='first')"),
        (_page("A", "div(self.open and Login())"), "A and Drawer(id='first')"),
        (_page("A", "div(Login()) if shown else div()", "shown = bool(self.open)"), "A and Drawer(id='first')"),
        (_page("A", "div()", "if self.open: return div(Login())"), "A and Drawer(id='first')"),
        (_page("A", "div(self._part() if self.open else '')", more="    def _part(self):\n        return Login()"), "A and Drawer(id='first')"),
    ],
    ids=["content", "input", "tags in an input", "lambda", "panel in a box", "render", "and", "a name for the state",
         "if", "helper"],
)
def test_doctor_sees_every_way_to_show_a_component(tmp_path, code, holders):
    [warning] = _scan(tmp_path, a=code, one=FIRST)
    assert f": {holders} hold the same component, Login." in warning


def test_doctor_sees_a_panel_beside_what_its_page_always_shows(tmp_path):
    [warning] = _scan(tmp_path, one=_page("Home", "div(Login(), Drawer(Login(), id='a'))"))
    assert ": Drawer(id='a') and Home hold the same component, Login." in warning


ALWAYS = _page("Two", "div(Login())")


@pytest.mark.parametrize(
    "files",
    [
        # Two pages.
        {"one": _page("One", "div(Login(), 'form')", "if self.open: return div(Login(), 'thanks')"), "two": ALWAYS},
        {"one": _page("One", "div(Login() if self.open else 'overview')"), "two": ALWAYS},
        {"one": _page("One", "Drawer(head=Login(), id='shell')"), "two": ALWAYS},
        {"one": "a = Drawer(Login(), id='a')", "two": "b = Drawer(Login(), id='b')"},
        # The login page, and a dialog that other pages have.
        {"dialog": "a = Drawer(Login(), id='a')", "two": ALWAYS},
        # Always shown, beside something else that is not.
        {"a": _page("A", "div(self._top(), 'x' if self.open else '')", more="    def _top(self):\n        return Login()"), "b": FIRST},
        {"a": "a = Drawer(head=Login(), id='a')", "b": FIRST},
        {"a": _page("A", "div(self._top(), self._top() if self.open else '')", more="    def _top(self):\n        return Login()"), "b": FIRST},
        # A whole app in one file: a login page, and a dialog.
        {"a": _page("A", "div(Login())") + FIRST},
        {"a": _page("A", "div('x' if self.open else '', Login())"), "b": FIRST},
        {"a": _page("A", "div(Login(), 'form')", "if self.open: return div(Login(), 'thanks')"), "b": FIRST},
        {"a": _page("A", "div(Login())"), "b": _page("B", "div(Login())")},
        {"a": "a = Box(Login(), id='a')\nb = Box(Login(), id='b')"},
        # Who the visitor is, not the state.
        {"a": _page("A", "div(Login() if current_user() is None else '')"), "b": FIRST},
        # An id of its own.
        {"a": "a = Drawer(Login(id='second_login'), id='a')", "b": FIRST},
        # One panel on two pages.
        {"one": _page("One", "div(Drawer(Login(), id='a'))"), "two": _page("Two", "div(Drawer(Login(), id='a'))")},
        # It has actions, and nobody shows it there.
        {"a": _page("A", "div()", more="    @action\n    def go(self):\n        return Login() if self.open else None"), "b": FIRST},
    ],
    ids=["both ways, and a page", "tab, and a page", "shell, and a page", "a panel on each page", "login page and dialog",
         "helper", "open input", "helper, both ways", "one file", "beside", "both ways", "always", "always, input", "visitor", "own id", "one panel", "action"],
)
def test_doctor_is_silent_in_an_ordinary_app(tmp_path, files):
    assert _scan(tmp_path, **files) == []


@pytest.mark.parametrize(
    "code",
    ["class A(B):\n    pass\n\nclass B(A):\n    def x(self):\n        return self.x()", "a = " + "'x' + " * 5000 + "'x'"],
    ids=["a circle of classes", "very deep"],
)
def test_doctor_comes_to_an_end(tmp_path, code):
    assert _scan(tmp_path, a=code) == []


def test_twice_the_code_is_twice_the_work(tmp_path, monkeypatch):
    children, steps = ast.iter_child_nodes, [0]

    def count(node):
        steps[0] += 1
        return children(node)

    monkeypatch.setattr(ast, "iter_child_nodes", count)

    def work(n):
        steps[0] = 0
        ways = "".join(f"\n        elif self.open == {i}: return div(Login())" for i in range(n))
        _scan(tmp_path, a=_page("A", "div()", "if self.open: return div()" + ways))
        return steps[0]

    assert work(48) < 2.5 * work(24)


def test_the_page_paints_a_second_class_without_an_id_line():
    class Login(Component):
        id = "login"

        def render(self):
            return div(id=self.id)

    class VoteLogin(Login):
        pass

    assert (Login.id, VoteLogin.id) == ("login", "votelogin")  # so doctor has nothing to say


def test_doctor_is_silent_when_the_name_stands_for_two_classes(tmp_path):
    """Two apps in one folder, each with its own Login."""
    for app, panel in (("one", SIGN_IN), ("two", VOTE)):
        (tmp_path / app).mkdir()
        _app(tmp_path / app, login=LOGIN, panel=panel)
    assert _warnings(tmp_path) == []


def test_doctor_is_silent_when_only_a_base_stands_for_two_classes(tmp_path):
    files = {"badge": LOGIN.replace("Login", "Shape").replace("MorphState(", "str(") + "\nclass Badge(Shape):\n    pass\n",
             "other": LOGIN.replace("Login", "Shape")}
    panels = {name: text.replace("components.login", "components.badge").replace("Login", "Badge") for name, text in
              {"sign_in": SIGN_IN, "vote": VOTE}.items()}
    assert scan_shared_content(sorted(_app(tmp_path, **files, **panels).rglob("*.py"))) == []


def test_a_component_without_state_and_actions_may_be_in_both(tmp_path):
    badge = "from ux_compose import Component, span\n\nclass Badge(Component):\n    def render(self):\n        return span('new')\n"
    files = {name: text.replace("components.login", "components.badge").replace("Login", "Badge") for name, text in
             {"sign_in": SIGN_IN, "vote": VOTE}.items()}
    assert _warnings(_app(tmp_path, badge=badge, **files)) == []


def test_doctor_runs_nothing_of_the_app(tmp_path):
    boom = "raise SystemExit('imported')\n"
    called = SIGN_IN.replace("        return Login()", "        open('ran', 'w')\n        return Login()")
    root = _app(tmp_path, login=LOGIN + boom, sign_in=called + boom, vote=VOTE + boom)
    assert len(_warnings(root)) == 1
    assert not (tmp_path / "ran").exists()


def test_a_kit_component_that_is_imported_counts(tmp_path, monkeypatch):
    kit = tmp_path / "site" / "ux_components"
    kit.mkdir(parents=True)
    (kit / "__init__.py").write_text("raise SystemExit('imported')\n", encoding="utf-8")
    (kit / "login.py").write_text(LOGIN, encoding="utf-8")
    (kit / "separator.py").write_text(LOGIN.replace("Login", "Separator").replace("MorphState(", "str("), encoding="utf-8")
    monkeypatch.delitem(sys.modules, "ux_components", raising=False)
    monkeypatch.syspath_prepend(str(kit.parent))
    files = {name: text.replace("components.login", "ux_components.login") for name, text in
             {"sign_in": SIGN_IN, "vote": VOTE}.items()}
    (tmp_path / "app").mkdir()
    root = _app(tmp_path / "app", **files)
    assert len(scan_shared_content(sorted(root.rglob("*.py")))) == 1
    for name in files:
        path = root / "components" / f"{name}.py"
        path.write_text(files[name].replace("Login", "Separator").replace(".login", ".separator"), encoding="utf-8")
    assert scan_shared_content(sorted(root.rglob("*.py"))) == []  # it has no state


def test_the_page_error_names_both_panels():
    class Panel(Component):
        open = MorphState(False)

        def render(self):
            return div(self.content() if self.open else None, id=self.id)

        @action(caps=())
        def ask(self):
            self.open = True
            return update_with(self)

    class Login(Component):
        id = "login"
        mode = MorphState("login")

        def render(self):
            return div(id=self.id)

    class SignIn(Panel):
        id = "sign_in"

        def content(self):
            return Login()

    class Vote(Panel):
        id = "vote"

        def content(self):
            return Login()

    class Home(Component):
        id = "home"

        def render(self):
            return div(SignIn(), Vote(), id=self.id)

    app = App.boot("Shop", strict_caps=False)
    app.add(Login, SignIn, Vote, Home)
    app.dispatch("sign_in.ask")
    app.behavior.get("home").render()
    app.dispatch("vote.ask")
    with pytest.raises(ValueError, match=r"Login is on this page twice, in SignIn and in Vote, .*Login\(id='second_login'\)"):
        app.behavior.get("home").render()
