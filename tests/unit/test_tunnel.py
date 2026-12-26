"""Unit: tunnel provider parsing and health probe host."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

import pytest

from ux_compose.cli.tunnel import local_probe_host, parse_provider, provider_available, start_tunnel


def test_parse_provider_aliases():
    assert parse_provider("none") == "none"
    assert parse_provider("off") == "none"
    assert parse_provider("ngrok") == "ngrok"
    assert parse_provider("cf") == "cloudflare"
    assert parse_provider("cloudflared") == "cloudflare"


def test_parse_provider_bad():
    with pytest.raises(ValueError):
        parse_provider("wireguard")


def test_local_probe_host_wildcard():
    assert local_probe_host("0.0.0.0") == "127.0.0.1"
    assert local_probe_host("::") == "127.0.0.1"
    assert local_probe_host("127.0.0.1") == "127.0.0.1"


def test_provider_available_none():
    assert provider_available("none") is True


def test_cloudflare_url_is_found_after_undecodable_output(tmp_path, monkeypatch):
    """cloudflared writes UTF-8; bytes the locale codec refuses must not stop the tunnel."""
    monkeypatch.chdir(tmp_path)
    # Python stands in for cloudflared: its first argument, `tunnel`, is then a script in the cwd.
    monkeypatch.setattr("ux_compose.cli.tunnel.shutil.which", lambda name: sys.executable)
    (tmp_path / "tunnel").write_text(
        "import os, threading\n"
        "os.write(1, bytes([0x81, 0xFF, 10]) + b'https://a-b.trycloudflare.com\\n')\n"
        "threading.Event().wait()\n",
        encoding="utf-8",
    )
    handle = start_tunnel("cloudflare", 8080)
    try:
        assert handle.public_url == "https://a-b.trycloudflare.com"
    finally:
        handle.close()
        handle.process.stdout.close()
