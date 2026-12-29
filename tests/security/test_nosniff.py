"""A browser takes a page and a file for what the header says, never for what it finds inside."""
from __future__ import annotations

import pytest
from fastapi.responses import HTMLResponse

from tests.asgi_http import asgi_get
from ux_compose import WebAssets
from ux_compose.build import build

HOME = """
from ux_compose.dom import div
class Index:
    def render(self):
        return div("home", id="index")
"""


@pytest.mark.parametrize("host", ["fastapi", "asgi"])
def test_pages_and_files_carry_nosniff_and_an_own_header_wins(tmp_path, monkeypatch, host):
    monkeypatch.delenv("REDIS_URL", raising=False)
    (tmp_path / "site" / "routes").mkdir(parents=True)
    (tmp_path / "site" / "routes" / "index.py").write_text(HOME, encoding="utf-8")
    assets = WebAssets(tmp_path / "assets", dry_run=False)
    assets.output_css.write_text("p{}", encoding="utf-8")
    asgi = assets.mount_css(build(tmp_path / "site", host=host, live="auto").asgi)

    def own():
        return HTMLResponse("x", headers={"X-Content-Type-Options": "own"})

    asgi.get("/own")(own)
    seen = {path: asgi_get(asgi, path).headers.get("x-content-type-options") for path in ("/", "/css/output.css", "/own")}
    assert seen == {"/": "nosniff", "/css/output.css": "nosniff", "/own": "own"}
