"""``@action(uploads=...)``: one rule for the files, on the page and on the server."""
import html
import json
import re
import subprocess
import sys
import threading
from dataclasses import dataclass

import pytest
from starlette.testclient import TestClient

from tests.visitor_flow import ORIGIN, Forms, boot, next_cookie, page_controls, visit, without_script
from ux_compose import (
    App, Component, MorphState, RefState, UploadFile, Uploads, ValidationError, action, bind, button, div, input_, post_form,
    sign_in,
)
from ux_valio import StringValidator

TYPE = "application/ux-channel+upload"
got: list = []


@pytest.fixture(autouse=True)
def _nothing_yet():
    got.clear()


class Album(Component):
    id = "album"
    names = MorphState(())
    seen = MorphState("no")

    def render(self, max_files: int = 2):
        return div(
            post_form(
                input_(type="file", name="files"),
                input_(name="note"),
                button("Send", type="submit", **bind(self.send, folder="f1")),
            ),
            button("Look", type="button", **bind(self.look)),
            "|".join(self.names),
        )

    @action(uploads=lambda self: Uploads(max_bytes=10, max_files=self.max_files, types=(".txt",)))
    def send(self, files: list[UploadFile], folder: str = "", note: str = ""):
        got.append((files, [file.file.read() for file in files], folder, note, self.seen))
        if note == "bad":
            raise ValidationError("Check the note", fields={"note": "Not this one."})
        if note == "broken":
            raise RuntimeError("the action has a mistake")
        self.names = tuple(file.filename for file in files)

    @action
    def look(self):
        self.seen = "yes"


class Browser:
    """One visitor with ux-channel.js on the page of a component."""

    def __init__(self, component, *others):
        self.app, asgi, _ = boot(component)
        self.app.add(*others)
        self.client = TestClient(asgi, raise_server_exceptions=False)
        self.visit()

    def visit(self, cookie=None):
        self.cookie, self.page = visit(self.client.app, cookie)
        self.head = {**ORIGIN, "X-Channel": "1", "Cookie": self.cookie}

    def control(self, name):
        return next(c for c in page_controls(self.page) if c["action"] == name)

    def upload(self, name, *files, note="", body=None):
        control = self.control(name)
        intent = json.dumps({
            "action": name, "args": control["sealed"], "cap": control["cap"], "form": {"note": note} if note else {},
            "files": [{"name": file, "size": len(data)} for file, data in files],
        }).encode()
        start = len(intent).to_bytes(4) + intent
        content = body(start) if body else start + b"".join(data for _, data in files)
        return self.client.post("/ux-channel/upload", headers={**self.head, "Content-Type": TYPE}, content=content)

    def click(self, name):
        control = self.control(name)
        body = {"action": name, "args": control["sealed"], "cap": control["cap"]}
        return self.client.post("/ux-channel/action", headers=self.head, json=body)


def rule_on(page: str) -> dict:
    return json.loads(html.unescape(re.search(r'data-channel-uploads="([^"]*)"', page)[1]))


def test_the_page_and_the_server_have_the_rule_of_this_object():
    for most in (1, 3):
        browser = Browser(Album(max_files=most))
        assert browser.app.channel.registry.uploads_of("album.send").max_files == most
        assert rule_on(browser.page)["max_files"] == most
        assert browser.upload("album.send", *[("a.txt", b"A")] * most).json()["ok"]
        assert browser.upload("album.send", *[("a.txt", b"A")] * (most + 1)).status_code == 422


def test_the_action_gets_the_files_beside_its_other_values():
    answer = Browser(Album).upload("album.send", ("a.txt", b"AAA"), ("b.txt", b"BB"), note="hi")
    assert answer.json()["ok"] and "a.txt|b.txt" in answer.text
    [(files, contents, *others)] = got
    assert (contents, others) == ([b"AAA", b"BB"], ["f1", "hi", "no"])
    assert all(type(file) is UploadFile for file in files)


@pytest.mark.parametrize("note", ["fine", "bad", "broken"])
def test_the_files_are_closed_when_the_action_has_ended(note):
    assert Browser(Album).upload("album.send", ("a.txt", b"A"), note=note).json()["ok"] is (note == "fine")
    [(files, *_)] = got
    assert files[0].file.closed


@pytest.mark.parametrize("name, data", [("a.exe", b"A"), ("a.txt", b"A" * 11)])
def test_a_file_against_the_rule_is_refused_whatever_the_page_says(name, data):
    assert Browser(Album).upload("album.send", (name, data)).status_code == 422
    assert not got


def test_an_action_without_a_rule_takes_no_file():
    browser = Browser(Album)
    assert browser.page.count("data-channel-uploads=") == 1  # the button of send
    assert browser.upload("album.look", ("a.txt", b"A")).status_code == 400


def test_other_clicks_go_on_during_an_upload_and_the_action_sees_what_they_changed():
    browser, begun, clicked = Browser(Album), threading.Event(), threading.Event()

    def slow(start):
        yield start + b"A"
        begun.set()
        assert clicked.wait(20)
        yield b"A"

    answers = []
    upload = threading.Thread(
        target=lambda: answers.append(browser.upload("album.send", ("a.txt", b"AA"), body=slow)), daemon=True
    )
    upload.start()
    assert begun.wait(20)
    assert browser.click("album.look").json()["ok"]
    clicked.set()
    upload.join(20)
    assert answers[0].json()["ok"] and got[0][-1] == "yes"


@dataclass
class Info:
    note: str = StringValidator(min_length=2)


class Order(Component):
    id = "order"

    def render(self):
        return post_form(
            input_(type="file", name="files"), input_(name="note"), button("Send", type="submit", **bind(self.send))
        )

    @action(once=True, uploads=Uploads("files", max_bytes=10))
    def send(self, info: Info, files: list[UploadFile]):
        got.append((info.note, files[0].filename))


def test_files_go_with_a_checked_form_and_an_action_that_runs_once():
    browser = Browser(Order)
    refused = browser.upload("order.send", ("a.txt", b"A"), note="x")
    assert refused.status_code == 422 and list(refused.json()["error"]["fields"]) == ["note"]
    assert [browser.upload("order.send", ("a.txt", b"A"), note="fine").json()["ok"] for _ in range(2)] == [True, False]
    assert got == [("fine", "a.txt")]


def test_a_browser_without_the_script_sends_the_files_with_the_form():
    client = without_script(Album)
    page = client.get("/").text
    assert 'enctype="multipart/form-data"' in page
    form = Forms(page).of("album.send")
    fields = {name: value for name, value in form["fields"].items() if name != "files"}
    send = {"url": form["to"], "files": [("files", ("a.txt", b"AAA")), ("files", ("b.txt", b"BB"))]}
    assert client.post(data=fields, **send).status_code == 303
    assert got[0][1] == [b"AAA", b"BB"]
    refused = client.post(data={**fields, "note": "bad"}, **send)
    assert refused.status_code == 422 and "Not this one." in refused.text
    assert 'enctype="multipart/form-data"' in refused.text and "UploadFile" not in refused.text


class Vault(Album, signed_in="/login"):
    id = "vault"


class Hall(Component):
    """A page for everybody with the form of a guarded component, so a guest has a valid Cap for it."""

    id = "hall"

    def render(self):
        return div(
            post_form(input_(type="file", name="files"), button("Send", type="submit", **bind(Vault().send))),
            button("In", type="button", **bind(self.enter)),
        )

    @action
    def enter(self):
        return sign_in(7, to="/")


def test_a_guest_sends_no_file_to_a_component_for_signed_in_users():
    browser = Browser(Hall, Vault)
    # Not one byte of the file is there: the question who calls comes before they are read.
    answer = browser.upload("vault.send", ("a.txt", b"A"), body=lambda start: iter([start]))
    assert (answer.status_code, answer.json()["ops"]) == (200, [{"op": "navigate", "href": "/login"}])
    form = Forms(browser.page).of("vault.send")
    plain = browser.client.post(
        form["to"], data={k: v for k, v in form["fields"].items() if k != "files"}, files={"files": ("a.txt", b"A")},
        headers={**ORIGIN, "Accept": "text/html", "Cookie": browser.cookie}, follow_redirects=False,
    )
    assert (plain.status_code, plain.headers["location"]) == (303, "/login")
    assert not got
    browser.visit(next_cookie(browser.cookie, browser.click("hall.enter")))
    assert browser.upload("vault.send", ("a.txt", b"A")).json()["ok"] and got[0][1] == [b"A"]


def test_only_a_form_with_a_file_field_is_multipart():
    form = post_form(input_(name="note"), button("Send", type="submit", data_channel_action="x.y"))
    assert "enctype" not in str(form)


def _started(rule, **state):
    class Wrong(Component):
        id = "wrong"

        def render(self):
            return div()

        @action(uploads=rule)
        def send(self, files: list[UploadFile]): ...

        def limit(self):
            return self.count

        for name, field in state.items():
            locals()[name] = field

    return boot(Wrong)


@pytest.mark.parametrize("state", [MorphState(3), RefState(3), MorphState(3, shared=True), MorphState(3, backend="store")])
def test_a_rule_that_reads_a_state_is_an_error_at_the_start(state):
    with pytest.raises(TypeError, match="'wrong.send': Wrong.count is a state"):
        _started(lambda self: Uploads("files", max_bytes=self.limit()), count=state)


@pytest.mark.parametrize("rule, why", [
    (Uploads("photos", max_bytes=1), "no parameter 'photos'"),
    ({"max_bytes": 1}, "not dict"),
    (True, "not bool"),
    (lambda self: None, "not NoneType"),
    (lambda self: Uploads("files", max_bytes=0), "max_bytes"),
    (Uploads(max_bytes=0), "max_bytes"),
])
def test_a_wrong_rule_is_an_error_at_the_start_that_names_the_action(rule, why):
    with pytest.raises(TypeError, match=f"'wrong.send': .*{why}"):
        _started(rule)


@pytest.mark.parametrize("kind", [UploadFile, UploadFile | None, "UploadFile"])
@pytest.mark.parametrize("rule", [Uploads(max_bytes=1), Uploads("photo", max_bytes=1)])
def test_a_parameter_for_one_file_is_an_error_at_the_start(kind, rule):
    class One(Component):
        def render(self):
            return div()

        @action(uploads=rule)
        def send(self, photo: kind): ...

    with pytest.raises(TypeError, match=r"'one.send': write photo: list\[UploadFile\]"):
        boot(One)


def test_the_name_can_be_left_out_only_if_one_parameter_takes_files():
    class Two(Component):
        def render(self):
            return div()

        @action(uploads=Uploads(max_bytes=1))
        def send(self, front: list[UploadFile], back: list[UploadFile]): ...

    with pytest.raises(TypeError, match=r"'two.send': write the name of the parameter .*Uploads\(\"files\""):
        boot(Two)


def test_the_file_input_shows_the_rule_and_keeps_what_is_written_there():
    def tag(most):
        return re.search(r"<input[^>]*type=\"file\"[^>]*>", Browser(Album(max_files=most)).page)[0]

    assert 'accept=".txt"' in tag(2) and "multiple" in tag(2) and "multiple" not in tag(1)

    class Own(Order):
        def render(self):
            return post_form(
                input_(type="file", name="files", accept="image/*"), button("Send", type="submit", **bind(self.send))
            )

    assert 'accept="image/*"' in Browser(Own).page


@pytest.mark.parametrize("name, act, why", [("photos", "send", "takes them as files"), ("files", "look", "takes none")])
def test_a_file_field_that_the_action_does_not_take_is_an_error(name, act, why):
    class Page(Album):
        id = "page"

        def render(self):
            return post_form(input_(type="file", name=name), button("Send", type="submit", **bind(getattr(self, act))))

    _, asgi, _ = boot(Page)
    with pytest.raises(ValueError, match=why):
        visit(asgi)


def test_the_page_works_without_a_channel():
    app = App.boot("Offline")
    app.add(Album)
    assert 'enctype="multipart/form-data"' in str(app.behavior.get("album").render())


def test_the_two_names_load_the_channel_and_nothing_else_does():
    code = (
        "import sys, ux_compose; assert 'ux_channel' not in sys.modules; "
        "ux_compose.Uploads, ux_compose.UploadFile; assert 'ux_channel' in sys.modules"
    )
    subprocess.run([sys.executable, "-c", code], check=True, timeout=60)