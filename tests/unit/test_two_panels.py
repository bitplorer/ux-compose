"""One component in two panels: doctor warns, and the error of the page names both (#251)."""
from __future__ import annotations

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
