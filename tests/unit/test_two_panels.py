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
from ux_components.dialog import Dialog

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


DRAWER = """
from ux_compose import Component, MorphState, div

class Drawer(Component):
    open = MorphState(False)
    def __init__(self, body="", *, id=""):
        super().__init__(id=id)
        self.body = body
    def render(self):
        return div(self._panel() if self.open else "", id=self.id)
    def _panel(self):
        return div(self.body)

class Box(Component):
    def __init__(self, body="", *, id=""):
        super().__init__(id=id)
        self.body = body
    def render(self):
        return div(self.body, id=self.id)
"""
HEAD = """
from components.drawer import Box, Drawer
from components.login import Login
from ux_compose import Component, MorphState, current_user, div
"""
PAGE = """
class {name}(Component):
    open = MorphState(False)
    def render(self):
        {body}
"""


def _page(name, body):
    return PAGE.format(name=name, body=body)


FIRST = _page("First", "return div(Login() if self.open else '')")


@pytest.mark.parametrize(
    "code, holders",
    [
        ("class A(Drawer):\n    def content(self):\n        return Login()\n", "A and First"),
        ("a = Drawer(Login(), id='a')", "Drawer(id='a') and First"),
        ("a = Drawer(id='a', body=div(Login()))", "Drawer(id='a') and First"),
        ("a = Drawer(id='a', body=lambda target: Login())", "Drawer(id='a') and First"),
        ("def form(target):\n    return Login()\n\na = Drawer(id='a', body=form)", "Drawer(id='a') and First"),
        ("class A(Drawer):\n    def __init__(self):\n        super().__init__(Login())\n", "A and First"),
        (_page("A", "return div(self.open and Login())"), "A and First"),
        (_page("A", "shown = bool(self.open)\n        return div(Login()) if shown else div()"), "A and First"),
        (_page("A", "if not self.open:\n            return div()\n        return div(Login())"), "A and First"),
        # Always there, so the page works until First opens.
        (_page("A", "return div(Login())"), "A and First"),
        ("a = Box(Login(), id='a')", "Box(id='a') and First"),
        ("a = Box(Drawer(Login(), id='b'), id='a')", "Drawer(id='b') and First"),
    ],
    ids=["content", "input", "tags in an input", "lambda", "function", "own constructor", "render", "render by a name",
         "early return", "always", "always, input", "panel in a box"],
)
def test_doctor_sees_every_way_to_show_a_component(tmp_path, code, holders):
    root = _app(tmp_path, login=LOGIN, drawer=DRAWER, page=HEAD + code + "\n" + FIRST)
    [warning] = _warnings(root)
    assert f": {holders} hold the same component, Login." in warning


@pytest.mark.parametrize(
    "code",
    [
        # Every page shows it, always. Twice on one page stops at the first look.
        _page("A", "return div(Login())") + _page("B", "return div(Login())"),
        "a = Box(Login(), id='a')\nb = Box(Login(), id='b')",
        # Two pages that ask who the visitor is, not what their own state is.
        _page("A", "return div(Login() if current_user() is None else '')") + _page("B", "return div(Login() if current_user() is None else '')"),
        _page("A", "return div('open' if self.open else '', Login())") + _page("B", "return div(Login())"),
        # An id of its own.
        FIRST + "a = Drawer(id='a', body=Login(id='second_login'))",
        # One panel, on two pages.
        _page("A", "return div(Drawer(id='a', body=Login()))") + _page("B", "return div(Drawer(id='a', body=Login()))"),
    ],
    ids=["always", "always, input", "not its state", "beside", "own id", "one panel"],
)
def test_doctor_is_silent_without_a_second_panel(tmp_path, code):
    assert _warnings(_app(tmp_path, login=LOGIN, drawer=DRAWER, page=HEAD + code)) == []


@pytest.mark.parametrize(
    "code",
    ["def form(target):\n    return Drawer(body=form)\n\na = Drawer(id='a', body=form)", "a = " + "'x' + " * 5000 + "'x'"],
    ids=["a function that names itself", "very deep"],
)
def test_doctor_comes_to_an_end(tmp_path, code):
    assert _warnings(_app(tmp_path, login=LOGIN, drawer=DRAWER, page=HEAD + code)) == []


def _chain(n):
    steps = "".join(f"def f{i}(target):\n    return Drawer(body=div(f{i + 1}, f{i + 1}))\n" for i in range(n))
    return steps + f"def f{n}(target):\n    return Login()\na = Drawer(id='a', body=f0)"


@pytest.mark.parametrize(
    "code",
    [
        _chain,
        lambda n: _page("A", "\n        ".join(f"if self.open == {i}: return div(Login())" for i in range(n))),
        lambda n: _page("A", "if self.open == 0: return div()" + "".join(
            f"\n        elif self.open == {i}: return div(Login())" for i in range(1, n))),
    ],
    ids=["functions in a chain", "early returns", "elif"],
)
def test_twice_the_code_is_twice_the_work(tmp_path, monkeypatch, code):
    children, steps = ast.iter_child_nodes, [0]

    def count(node):
        steps[0] += 1
        return children(node)

    monkeypatch.setattr(ast, "iter_child_nodes", count)
    file = tmp_path / "page.py"

    def work(n):
        file.write_text(LOGIN + DRAWER + code(n), encoding="utf-8")
        steps[0] = 0
        scan_shared_content([file])
        return steps[0]

    assert work(24) < 2.5 * work(12)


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
