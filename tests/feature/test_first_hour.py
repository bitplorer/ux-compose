"""What a new author does wrong in the first hour gets one clear message."""
from __future__ import annotations

import socket
import subprocess

import pytest

from ux_compose.build import build
from ux_compose.cli import main
from ux_compose.routing import DirectoryRoutes, RouterHooks
from ux_compose.scaffold import create_app

PAGE = """from ux_compose import Component, div

class {name}(Component):
    def render(self):
        {body}
"""
SECRET = "only-for-tests-0123456789-abcdefghijklmnop"


def _app(tmp_path, file, name, body="return div('hi', id=self.id)", folder="routes"):
    root = tmp_path / "firsthour"
    (root / folder).mkdir(parents=True)
    (root / folder / file).write_text(PAGE.format(name=name, body=body), encoding="utf-8")
    return root


def _paths(root, **kw):
    return [row["path"] for row in build(root, live="null", **kw).bundle.route_table]


def test_a_file_with_an_underscore_is_a_page(tmp_path):
    assert _paths(_app(tmp_path, "my_page.py", "MyPage")) == ["/my_page"]


@pytest.mark.parametrize("file,want", [("shop.py", "Shop"), ("my_page.py", "MyPage")])
def test_a_page_with_another_name_is_an_error_that_names_the_right_one(tmp_path, file, want):
    root = _app(tmp_path, file, "Store")
    with pytest.raises(Exception, match=f"must be named {want}, like the file; it has Store") as caught:
        _paths(root)
    assert str(root / "routes" / file) in str(caught.value)


def test_parts_and_helpers_are_not_pages(tmp_path):
    root = _app(tmp_path, "_parts.py", "Store")
    (root / "routes" / "money.py").write_text(
        "class Euro:\n    def render(self, n):\n        return f'{n} EUR'\n", encoding="utf-8"
    )
    assert _paths(root) == []


@pytest.mark.parametrize("name", ["Shop", "Store"])
def test_a_page_that_the_hook_leaves_out_is_no_error(tmp_path, name):
    root = _app(tmp_path, "shop.py", name)
    assert not DirectoryRoutes(root, hooks=RouterHooks(accept_symbol=lambda *a: False)).discover()


def test_a_file_that_no_class_can_be_named_like(tmp_path):
    with pytest.raises(Exception, match="no component can be named like the file.*_404.py"):
        _paths(_app(tmp_path, "404.py", "NotFound"))


@pytest.mark.parametrize("body", ["div('hi', id=self.id)", "pass"])
def test_a_render_without_return_is_an_error(tmp_path, body):
    with pytest.raises(Exception, match=r"Shop.render\(\) returns nothing. Is its `return` missing\?"):
        _paths(_app(tmp_path, "shop.py", "Shop", body))


@pytest.mark.parametrize("body", ["raise NotImplementedError", "return None if self.id else div()", "yield div()"])
def test_a_render_that_can_answer_is_left_alone(tmp_path, body):
    assert _paths(_app(tmp_path, "shop.py", "Shop", body)) == ["/shop"]


def test_a_base_folder_that_is_not_there(tmp_path):
    root = _app(tmp_path, "shop.py", "Shop", folder="pages")
    assert _paths(root, base="pages") == ["/shop"]
    with pytest.raises(ValueError, match="there is no folder .*screens"):
        _paths(root, base="screens")


def test_a_misspelt_channel_setting(tmp_path):
    root = _app(tmp_path, "shop.py", "Shop")
    with pytest.raises(TypeError, match="no setting 'rate_limit_per_minut'; did you mean 'rate_limit_per_minute'"):
        build(root, channel_settings={"rate_limit_per_minut": 3})


def test_create_app_can_serve_dev_and_keeps_secrets_out_of_git(tmp_path):
    root = create_app(tmp_path / "shop", name="shop")
    assert "ux-compose[serve] @ " in (root / "requirements.txt").read_text(encoding="utf-8")
    ignored = (root / ".gitignore").read_text(encoding="utf-8").splitlines()
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    database = [f"users.db{end}" for end in ("", "-wal", "-shm", "-journal")]  # of docs/guides/SIGN_IN.md
    kept_out = subprocess.run(["git", "check-ignore", *database], cwd=root, capture_output=True, text=True)
    assert kept_out.stdout.split() == database
    assert {".env", ".uxcompose-serve-dev.*", ".venv/"} <= set(ignored)
    (root / ".gitignore").write_text("mine\n", encoding="utf-8")
    create_app(root, name="shop")
    assert (root / ".gitignore").read_text(encoding="utf-8") == "mine\n"


@pytest.mark.parametrize("mode", ["dev", "prod"])
def test_serve_in_a_folder_without_an_app(tmp_path, monkeypatch, capsys, mode):
    monkeypatch.chdir(tmp_path)
    assert main(["serve", mode, "nosuchapp:asgi"]) == 2
    err = capsys.readouterr().err
    assert "there is no nosuchapp.py in" in err and "create-app" in err


@pytest.mark.parametrize("mode", ["dev", "prod"])
def test_serve_on_a_port_that_is_taken(tmp_path, monkeypatch, capsys, mode):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("UX_CHANNEL_SECRET", SECRET)
    (tmp_path / "app.py").write_text("raise SystemExit('not imported')\n", encoding="utf-8")
    with socket.create_server(("127.0.0.1", 0)) as taken:
        port = taken.getsockname()[1]
        assert main(["serve", mode, "--host", "127.0.0.1", "--port", str(port)]) == 1
    out, err = capsys.readouterr()
    assert f"port {port} is in use on 127.0.0.1:{port}" in err
    assert "http://" not in out  # nothing that looks like success


def test_serve_leaves_a_host_without_ipv4_to_uvicorn(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("UX_CHANNEL_SECRET", SECRET)
    (tmp_path / "app.py").write_text("asgi = None\n", encoding="utf-8")
    ran = []
    monkeypatch.setattr("uvicorn.run", lambda *a, **kw: ran.append(kw["host"]))
    main(["serve", "prod", "--host", "nosuch.invalid", "--port", "8080"])
    assert ran == ["nosuch.invalid"]
