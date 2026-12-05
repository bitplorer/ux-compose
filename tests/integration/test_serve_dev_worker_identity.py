"""Integration: on Windows the worker port is free for a moment before uvicorn
binds it, so origin routes only to a worker that proves the session key.

Runs on every OS: the proof is plain HTTP plus HMAC.
"""
from __future__ import annotations

import socket
import sys
import threading
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

uvicorn = pytest.importorskip("uvicorn")

from ux_compose.cli import serve_dev
from ux_compose.cli.serve_dev import _ask_worker, _with_identity

KEY = "ab" * 16


async def page(scope, receive, send):
    await send({"type": "http.response.start", "status": 200, "headers": []})
    await send({"type": "http.response.body", "body": b"a page"})


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _serve(app):
    port = _free_port()
    server = uvicorn.Server(
        uvicorn.Config(app, host="127.0.0.1", port=port, lifespan="off", log_level="warning")
    )
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.time() + 10
    while not server.started and time.time() < deadline:
        time.sleep(0.05)
    assert server.started
    return port, server, thread


@pytest.fixture
def serve():
    running = []

    def start(app) -> int:
        port, server, thread = _serve(app)
        running.append((server, thread))
        return port

    yield start
    for server, thread in running:
        server.should_exit = True
        thread.join(5)


def test_our_worker_proves_itself(serve, monkeypatch):
    monkeypatch.setenv(serve_dev.WORKER_KEY_ENV, KEY)
    port = serve(_with_identity(page))
    assert _ask_worker(port, KEY) == "ours"


def test_a_squatter_answering_every_path_is_foreign(serve):
    assert _ask_worker(serve(page), KEY) == "foreign"


def test_a_worker_with_another_key_is_foreign(serve, monkeypatch):
    monkeypatch.setenv(serve_dev.WORKER_KEY_ENV, "cd" * 16)
    assert _ask_worker(serve(_with_identity(page)), KEY) == "foreign"


def test_nothing_listening_is_not_yet(serve):
    assert _ask_worker(_free_port(), KEY) == "closed"


def test_the_identity_path_does_not_hide_the_app(serve, monkeypatch):
    import urllib.request

    monkeypatch.setenv(serve_dev.WORKER_KEY_ENV, KEY)
    port = serve(_with_identity(page))
    with urllib.request.urlopen(f"http://127.0.0.1:{port}/hello", timeout=5) as r:
        assert r.read() == b"a page"
