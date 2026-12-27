"""Which visitor address an app sees when uvicorn runs as ``uxcompose deploy`` wrote it (#209)."""
from __future__ import annotations

import http.client
import json
import os
import re
import shlex
import subprocess
import sys
import tomllib
from contextlib import contextmanager

import pytest

from ux_compose.cli.deploy import prepare_deploy

APP = """\
async def asgi(scope, receive, send):
    if scope["type"] == "http":
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": scope["client"][0].encode()})
"""
# The uvicorn CLI as it is, but a connection comes from the address in the file ``peer``.
UVICORN = """\
import sys, uvicorn.protocols.utils as utils
utils.get_remote_addr = lambda transport: (open("peer").read(), 1)
from uvicorn.main import main
main(sys.argv[1:])
"""
VISITOR, FORGED = "203.0.113.7", "198.51.100.66"
FLY_IPS = ("66.241.124.1", "2a09:8280:1::1:2")  # what `fly ips list` shows
TRUST_ALL = {"FORWARDED_ALLOW_IPS": "*"}  # Render's default: https://render.com/docs/environment-variables


def _recipe(root, provider):
    """``(uvicorn arguments, environment)`` out of the files written for *provider*."""

    def read(name):
        return (root / name).read_text(encoding="utf-8")

    env = {}
    if provider in ("docker", "fly"):
        command = json.loads(re.search(r"^CMD (.+)$", read("Dockerfile"), re.M)[1])[-1]
        if provider == "fly":
            env = tomllib.loads(read("fly.toml"))["env"]
    elif provider == "render":
        command = re.search(r"startCommand: (.+)", read("render.yaml"))[1]
    elif provider == "railway":
        command = json.loads(read("railway.json"))["deploy"]["startCommand"]
    else:
        command = re.search(r"^ExecStart=(.+)$", read("deploy/demo.service"), re.M)[1]
    program, *args = shlex.split(re.sub(r"--port \S+", "--port 0", command))
    assert program.endswith("uvicorn")
    return args, env


@contextmanager
def _serving(root, args, env):
    base = {k: v for k, v in os.environ.items() if k != "FORWARDED_ALLOW_IPS"}
    with subprocess.Popen(
        [sys.executable, "-c", UVICORN, *args],
        cwd=root,
        env={**base, **env},
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
    ) as proc:
        try:
            log = ""
            while not (port := re.search(r"running on http://\S+:(\d+)", log)):
                line = proc.stderr.readline()
                assert line, f"uvicorn ended:\n{log}"
                log += line

            def seen(peer, forwarded):
                (root / "peer").write_text(peer, encoding="ascii")
                conn = http.client.HTTPConnection("127.0.0.1", int(port[1]), timeout=30)
                conn.request("GET", "/", headers={"x-forwarded-for": ", ".join(forwarded)})
                body = conn.getresponse().read().decode()
                conn.close()
                return body

            yield seen
        finally:
            proc.kill()


@pytest.fixture
def root(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "app.py").write_text(APP, encoding="utf-8")
    return tmp_path


@pytest.mark.parametrize(
    ("provider", "peer", "platform"),
    [("docker", "172.17.0.1", {}), ("render", "10.0.0.5", TRUST_ALL), ("railway", "100.64.0.3", TRUST_ALL)],
)
def test_no_header_is_believed_where_no_proxy_address_is_known(root, provider, peer, platform):
    prepare_deploy(provider, app_name="demo")
    args, env = _recipe(root, provider)
    with _serving(root, args, {**platform, **env}) as seen:
        assert seen(peer, [FORGED, VISITOR]) == peer


def test_vps_believes_only_the_proxy_on_the_same_host(root):
    prepare_deploy("vps", app_name="demo")
    with _serving(root, *_recipe(root, "vps")) as seen:
        assert seen("127.0.0.1", [VISITOR]) == VISITOR
        assert seen("127.0.0.1", [FORGED, VISITOR]) == VISITOR
        assert seen(VISITOR, [FORGED]) == VISITOR  # straight to the open port


def test_fly_believes_its_proxy_and_the_apps_own_addresses(root):
    prepare_deploy("fly", app_name="demo")
    with _serving(root, *_recipe(root, "fly")) as seen:
        # Before the app's addresses are in fly.toml: one address for all, never a forged one.
        assert seen("172.16.3.4", [FORGED, VISITOR, FLY_IPS[0]]) == FLY_IPS[0]

    toml = root / "fly.toml"
    text = toml.read_text(encoding="utf-8")
    toml.write_text(text.replace('/16"', "/16," + ",".join(FLY_IPS) + '"'), encoding="utf-8")
    with _serving(root, *_recipe(root, "fly")) as seen:
        for own in FLY_IPS:
            assert seen("172.16.3.4", [VISITOR, own]) == VISITOR
            assert seen("172.16.3.4", [FORGED, VISITOR, own]) == VISITOR
            assert seen("172.16.3.4", [FORGED, own, VISITOR, own]) == VISITOR
        assert seen("fdaa::3", [FORGED]) == "fdaa::3"  # another app on the private network
