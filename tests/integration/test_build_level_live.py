"""``level=`` and ``live=`` of ``build()`` do what the docs say, or it raises (#199)."""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from ux_compose.build import build
from ux_compose.scaffold import create_app

OFFLINE, CHANNEL, MOTION, RAISES = 1, 2, 3, ValueError
TABLE = {
    "auto": {"auto": MOTION, "channel": MOTION, "null": OFFLINE},
    1: {"auto": OFFLINE, "channel": RAISES, "null": OFFLINE},
    2: {"auto": CHANNEL, "channel": CHANNEL, "null": RAISES},
    3: {"auto": MOTION, "channel": MOTION, "null": RAISES},
    0: {"auto": RAISES, "null": RAISES},
    4: {"auto": RAISES, "null": RAISES},
}


@pytest.fixture
def shop(tmp_path, monkeypatch):
    monkeypatch.delenv("REDIS_URL", raising=False)
    monkeypatch.setenv("UX_CHANNEL_SECRET", "k" * 48)
    routes = tmp_path / "level_live_shop" / "routes"
    routes.mkdir(parents=True)
    (routes / "index.py").write_text("class Index:\n    def render(self):\n        return '<p>shop</p>'\n", encoding="utf-8")
    return routes.parent


@pytest.mark.parametrize("host", ["asgi", "fastapi"])
@pytest.mark.parametrize(("level", "live", "wanted"), [(lv, li, w) for lv, row in TABLE.items() for li, w in row.items()])
def test_level_and_live_agree_or_raise(shop, host, level, live, wanted):
    if wanted is RAISES:
        with pytest.raises(ValueError, match="level"):
            build(shop, host=host, level=level, live=live)
        return
    app, asgi, _bundle = build(shop, host=host, level=level, live=live)
    assert int(app.level) == wanted
    assert (app._channel is not None) is (wanted >= CHANNEL)
    assert app._motion is (wanted == MOTION)
    with TestClient(asgi) as http:
        assert "<p>shop</p>" in http.get("/").text
        assert http.post("/ux-channel/action", json={}).status_code in ((400, 401, 403, 422) if wanted >= CHANNEL else (404, 405))


def test_create_app_writes_no_level_that_build_refuses(tmp_path):
    with pytest.raises(ValueError, match="unknown level 0"):
        create_app(tmp_path / "zero", level=0)
    assert not (tmp_path / "zero").exists()


@pytest.mark.parametrize("host", ["asgi", "fastapi"])
def test_a_level_1_scaffold_runs_without_a_channel_or_a_secret(tmp_path, host):
    """The files that ``create-app --level 1`` writes, untouched, in their own process."""
    root = create_app(tmp_path / "offline", name="offline", level=1, host=host)
    probe = (
        "import app\n"
        "from starlette.testclient import TestClient\n"
        "assert app._app._channel is None and int(app._app.level) == 1\n"
        "assert app._app.dispatch('hello.inc')\n"
        "http = TestClient(app.asgi)\n"
        "assert 'hello.inc' in http.get('/hello').text\n"
        "assert http.post('/ux-channel/action', json={}).status_code == 404\n"
    )
    env = {k: v for k, v in os.environ.items() if k not in ("UX_CHANNEL_SECRET", "UX_BEHAVIOR_SECRET", "DEBUG")}
    src = str(Path(__file__).resolve().parents[2] / "src")
    env["PYTHONPATH"] = os.pathsep.join([str(root), src])
    done = subprocess.run([sys.executable, "-c", probe], cwd=root, env=env, capture_output=True, text=True, timeout=120)
    assert done.returncode == 0, done.stderr
