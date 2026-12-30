"""Unit: product asset layout lives on ux-compose."""
from __future__ import annotations

import errno
import os
import sys
from pathlib import Path

import pytest
from ux_dom import Csp, Document

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from ux_compose.assets import CSS_URL_PREFIX, OUTPUT_CSS_NAME, WebAssets
from ux_compose.build import build
from ux_compose.scaffold import create_app
from ux_compose.tailwind import discover_css_io

from tests.asgi_http import asgi_http


def test_layout_paths(tmp_path):
    wa = WebAssets(base_dir=tmp_path / "assets", dry_run=True)
    assert wa.static.css == (tmp_path / "assets" / "static" / "file" / "css").resolve()
    assert wa.output_css.name == OUTPUT_CSS_NAME
    assert wa.css_href == f"{CSS_URL_PREFIX}/{OUTPUT_CSS_NAME}"
    assert not wa.static.css.exists()


def test_ensure_creates_css_js_not_database(tmp_path):
    wa = WebAssets(base_dir=tmp_path / "assets", dry_run=False)
    assert wa.static.css.is_dir()
    assert wa.static.js.is_dir()
    assert not (wa.dir / "database").exists()
    assert not (wa.dir / "upload").exists()
    assert not (wa.dir / "cache").exists()
    assert not (wa.dir / "templates").exists()


def test_discover_css_io_uses_compose_layout(tmp_path):
    root = create_app(tmp_path / "shop", name="shop")
    io = discover_css_io(root)
    assert io is not None
    inp, out = io
    wa = WebAssets.from_app_root(root, dry_run=True)
    assert inp == wa.input_css
    assert out == wa.output_css
    assert out == root / "assets" / "static" / "file" / "css" / "output.css"


def test_discover_css_io_none_without_input(tmp_path):
    root = tmp_path / "empty"
    root.mkdir()
    (root / "app.py").write_text("# no css\n", encoding="utf-8")
    (root / "app").mkdir()
    (root / "app" / "tailwindcss.py").write_text("# leftover showcase compiler\n", encoding="utf-8")
    assert discover_css_io(root) is None


def test_scaffold_settings_imports_compose_webassets(tmp_path):
    root = create_app(tmp_path / "p", name="p")
    settings = (root / "settings.py").read_text(encoding="utf-8")
    document = (root / "document.py").read_text(encoding="utf-8")
    app = (root / "app.py").read_text(encoding="utf-8")
    assert "from ux_compose import WebAssets" in settings
    assert "from ux_dom import WebAssets" not in settings
    assert "webassets=" not in document
    assert "/css/{OUTPUT_CSS}" in document
    assert "from document import document" in app
    assert "from settings import webassets" in app
    assert "wrap=document" in app
    assert "except Exception:" not in app
    assert "except ImportError" not in app


def test_mount_css_requires_asgi(tmp_path):
    wa = WebAssets(base_dir=tmp_path / "assets", dry_run=False)
    try:
        wa.mount_css(None)
        raise AssertionError("expected TypeError")
    except TypeError as e:
        assert "ASGI" in str(e)


def test_mount_css_wraps_plain_asgi(tmp_path):
    wa = WebAssets(base_dir=tmp_path / "assets", dry_run=False)
    wa.output_css.write_text("body{color:red}", encoding="utf-8")

    async def inner(scope, receive, send):
        await send({"type": "http.response.start", "status": 204, "headers": []})
        await send({"type": "http.response.body", "body": b"", "more_body": False})

    wrapped = wa.mount_css(inner)
    assert wrapped is not inner

    status, headers, body = asgi_http(wrapped, "/css/output.css")
    assert status == 200
    assert "text/css" in headers["content-type"]
    assert body == b"body{color:red}"
    assert asgi_http(wrapped, "/other")[0] == 204


def test_mount_css_rejects_traversal(tmp_path):
    wa = WebAssets(base_dir=tmp_path / "assets", dry_run=False)
    secret = tmp_path / "secret.txt"
    secret.write_text("nope", encoding="utf-8")

    async def inner(scope, receive, send):
        raise AssertionError("must not fall through for /css")

    wrapped = wa.mount_css(inner)
    assert asgi_http(wrapped, "/css/../secret.txt")[0] == 404


@pytest.mark.skipif(os.name != "nt", reason="only Windows reads a path with a host or a drive in a name")
@pytest.mark.parametrize("path", ["/css/\\\\host.invalid\\share\\x.css", "/css/Q:/x.css"])
def test_mount_css_asks_the_disk_only_about_its_own_folder(tmp_path, monkeypatch, path):
    wa = WebAssets(base_dir=tmp_path / "assets", dry_run=False)
    wrapped = wa.mount_css(lambda scope, receive, send: None)
    asked = []
    for name in ("realpath", "stat"):
        module = os.path if name == "realpath" else os
        real = getattr(module, name)

        def spy(target, *args, _real=real, **kwargs):
            asked.append(str(target))
            if "host.invalid" in str(target) or str(target).startswith("Q:"):
                target = tmp_path / "none"
            return _real(target, *args, **kwargs)

        monkeypatch.setattr(module, name, spy)
    assert asgi_http(wrapped, path)[0] == 404
    assert [a for a in asked if a.startswith(("\\\\host.invalid", "Q:"))] == []


def _reject_question_marks(monkeypatch, winerror: int) -> None:
    """``os.stat`` fails on a name that ends in ``?`` as Windows does, on every OS."""
    real = os.stat

    def stat(path, *args, **kwargs):
        if str(path).endswith("?"):
            error = OSError(errno.EINVAL, "Invalid argument", str(path))
            error.winerror = winerror
            raise error
        return real(path, *args, **kwargs)

    monkeypatch.setattr(os, "stat", stat)


@pytest.mark.parametrize("host", ["fastapi", "asgi"])
def test_css_name_the_os_rejects_is_404_with_the_policy(tmp_path, host, monkeypatch):
    (tmp_path / "pkg" / "routes").mkdir(parents=True)
    document = Document(head=[], body=[], ensure_csrf_token=False).use(Csp.prod())
    asgi = build(tmp_path / "pkg", host=host, live="null", document=document).asgi
    WebAssets(tmp_path / "assets").mount_css(asgi)
    _reject_question_marks(monkeypatch, 123)  # ERROR_INVALID_NAME
    status, headers, _ = asgi_http(asgi, "/css/?")
    assert status == 404
    assert "'nonce-" in headers["content-security-policy"]


def test_another_os_error_on_a_css_file_is_not_a_404(tmp_path, monkeypatch):
    from starlette.applications import Starlette

    asgi = WebAssets(tmp_path / "assets").mount_css(Starlette())
    _reject_question_marks(monkeypatch, 87)  # ERROR_INVALID_PARAMETER, the same errno
    with pytest.raises(OSError):
        asgi_http(asgi, "/css/?")
