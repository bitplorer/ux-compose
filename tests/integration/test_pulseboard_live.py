"""Integration: Pulseboard app build + health + composed GET."""

from __future__ import annotations

import html as _htmlmod
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT))

pytest.importorskip("fastapi")


def test_pulseboard_build_health_and_home():
    from apps.pulseboard.app import main
    from tests.asgi_http import asgi_get

    ux, asgi, bundle = main()
    from apps.pulseboard.server import attach_doors

    asgi = attach_doors(asgi, ux)
    assert ux is not None
    assert bundle is not None
    if asgi is None:
        pytest.skip("FastAPI ASGI not built")

    r = asgi_get(asgi, "/api/health")
    assert r.status_code == 200
    data = r.json()
    assert data.get("app") == "Pulseboard"
    assert "desk_kpis" in data.get("board", [])

    r2 = asgi_get(asgi, "/")
    assert r2.status_code == 200
    assert "text/html" in r2.headers.get("content-type", "")
    assert "Pulseboard" in r2.text
    assert "desk_kpis" in r2.text
    assert "desk_kanban" in r2.text
    assert "desk_timeline" in r2.text

    r3 = asgi_get(asgi, "/pipeline")
    assert r3.status_code == 200
    assert "This week's paper" in _htmlmod.unescape(r3.text)


def test_pulseboard_kpi_action_morphs():
    from apps.pulseboard.app import main
    from apps.pulseboard.server import attach_doors
    from tests import visitor_flow

    ux, asgi, _ = main()
    asgi = attach_doors(asgi, ux)
    if asgi is None:
        pytest.skip("no asgi")
    cookie, page = visitor_flow.visit(asgi)
    hit = visitor_flow.post(asgi, cookie, visitor_flow.browser_intent(page, "desk_kpis.tick_up"))
    assert hit.status_code == 200
    assert "MRR" in hit.text
