"""Every argument of these public functions has an effect or raises (#198).

A new argument fails ``test_every_argument_is_in_the_table`` until it has a row.
"""
from __future__ import annotations

import inspect

import pytest
from fastapi import APIRouter, FastAPI
from starlette.testclient import TestClient
from ux_channel import Channel, ChannelConfig
from ux_dom import Document
from ux_dom.dom import title

from ux_compose import App
from ux_compose.build import build
from ux_compose.routing.asgi import DirectoryASGI
from ux_compose.scaffold import create_app
from ux_compose.wire.caps import live_channel

SECRET, OTHER = "only-for-tests-0123456789-abcdefghijklmnop", "also-for-tests-9876543210-zyxwvutsrqponmlk"
HOSTS = ["asgi", "fastapi"]


@pytest.fixture
def shop(tmp_path, monkeypatch):
    for name in ("REDIS_URL", "UX_BEHAVIOR_SECRET", "UXCOMPOSE_STATE_STORE", "DEBUG"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("UX_CHANNEL_SECRET", SECRET)
    for folder, text in (("routes", "shop"), ("pages", "other")):
        (tmp_path / "args_shop" / folder).mkdir(parents=True)
        (tmp_path / "args_shop" / folder / "index.py").write_text(
            f"from ux_compose import Component\nclass Index(Component):\n    id = 'index'\n    def render(self):\n        return '<p>{text}</p>'\n", encoding="utf-8"
        )
    return tmp_path / "args_shop"


def get(result, path="/"):
    return TestClient(result.asgi).get(path)


def offline(shop, host, **arguments):
    return build(shop, **{"host": host, "live": "null", **arguments})


def shell(text):
    return Document(head=[title(text)], body=[], ensure_csrf_token=False)


def refused(match, call, error=ValueError):
    with pytest.raises(error, match=match):
        call()


# --- build ---------------------------------------------------------------


def b_package_dir(shop, host):
    assert "<p>shop</p>" in get(offline(shop, host)).text


def b_name(shop, host):
    assert offline(shop, host, name="Corner").app.name == "Corner"


def b_host(shop, host):
    assert isinstance(offline(shop, host).asgi, DirectoryASGI if host == "asgi" else FastAPI)
    refused("unknown host", lambda: offline(shop, "flask"))


def b_live(shop, host):
    assert offline(shop, host).app._channel is None
    for live in ("auto", "channel"):
        assert build(shop, host=host, live=live).app._channel is not None


def b_level(shop, host):
    for level in (1, 2, 3):  # with every live= value: test_build_level_live.py
        assert int(build(shop, host=host, level=level).app.level) == level


def b_base(shop, host):
    assert "<p>other</p>" in get(offline(shop, host, base="pages")).text


def b_fail_closed(shop, host):
    (shop / "routes" / "broken.py").write_text("raise RuntimeError('broken page')\n", encoding="utf-8")
    refused("broken page", lambda: offline(shop, host), Exception)
    assert "<p>shop</p>" in get(offline(shop, host, fail_closed=False)).text


def b_use_htmx(shop, host):
    assert "vary" not in get(offline(shop, host)).headers
    assert get(offline(shop, host, use_htmx=True)).headers["vary"] == "HX-Request"


def b_asgi_app(shop, host):
    async def own(scope, receive, send): ...

    for live in ("auto", "null"):
        refused("must be a FastAPI app", lambda: build(shop, host=host, live=live, asgi_app=own))
    api = FastAPI()
    if host == "asgi":
        refused("with host='auto' or 'fastapi'", lambda: offline(shop, host, asgi_app=api))
    else:
        assert offline(shop, host, asgi_app=api).asgi is api


def b_document(shop, host):
    assert "Shell" in get(offline(shop, host, document=shell("Shell"))).text


def b_wrap(shop, host):
    assert "Shell" not in get(offline(shop, host, document=shell("Shell"), wrap=None)).text


def b_cek(shop, host):
    assert build(shop, host=host, cek="require").app._cek == "require"
    refused("cannot leave Cap Host live", lambda: build(shop, host=host, cek="off"), RuntimeError)
    refused("off or require", lambda: offline(shop, host, cek="other"))


def b_channel_settings(shop, host):
    app = build(shop, host=host, channel_settings={"max_cap_age": 1800}).app
    assert app._channel.config.max_cap_age == 1800
    for offline_by in ({"live": "null"}, {"level": 1}):
        refused("channel_settings= needs a Channel", lambda: build(shop, host=host, channel_settings={}, **offline_by))


def b_openapi(shop, host):
    if host == "asgi":
        refused("openapi=True has no effect", lambda: offline(shop, host, openapi=True))
        (shop / "settings.py").write_text("OPENAPI = True\n", encoding="utf-8")
        refused("openapi=True has no effect", lambda: offline(shop, host))
        return
    assert get(offline(shop, host, openapi=True), "/openapi.json").status_code == 200
    assert get(offline(shop, host, openapi=False), "/openapi.json").status_code == 404
    refused("openapi=False has no effect", lambda: offline(shop, host, openapi=False, asgi_app=FastAPI()))
    offline(shop, host, asgi_app=FastAPI())
    offline(shop, host, openapi=False, asgi_app=FastAPI(openapi_url=None))


def b_strict_caps(shop, host):
    for strict in (True, False):
        assert offline(shop, host, strict_caps=strict).app._behavior.strict_caps is strict


def b_lock_timeout(shop, host):
    refused("UX_COMPOSE_BUILD_LOCK_TIMEOUT", lambda: offline(shop, host, lock_timeout="nan"))


# --- use_channel: host "asgi" means without an ASGI app --------------------


def new():
    return App.boot("args", strict_caps=False)


def c_asgi_app(shop, host):
    api = FastAPI()
    new().use_channel(asgi_app=api)
    with TestClient(api) as http:
        assert http.get("/ux-channel/static/ux-channel.js").status_code == 200
    for wrong in (object(), APIRouter()):
        refused(f"needs a FastAPI app, got {type(wrong).__name__}", lambda: new().use_channel(asgi_app=wrong), TypeError)
    channel = new().use_channel()._channel
    refused("needs a FastAPI app, got Channel", lambda: new().use_channel(asgi_app=channel), TypeError)
    refused("asgi_app already carries a Channel, from ", lambda: new().use_channel(asgi_app=api), RuntimeError)


def c_config(shop, host):
    config = ChannelConfig.development(secret=OTHER, path="/own")
    if host == "fastapi":
        refused("cannot use config=", lambda: new().use_channel(asgi_app=FastAPI(), config=config))
        return
    app = new().use_channel(config=config)
    assert app._channel.config == config
    refused("cannot use config= from .*test_no_argument_is_ignored.py:", lambda: app.use_channel(asgi_app=FastAPI()))


def c_secret(shop, host):
    app = new().use_channel(secret=OTHER, **({"asgi_app": FastAPI()} if host == "fastapi" else {}))
    assert app._channel.config.secret == OTHER
    if host == "asgi":  # headless first: the secret moves along
        assert app.use_channel(asgi_app=FastAPI())._channel.config.secret == OTHER
    refused("secret=. is empty", lambda: new().use_channel(secret=""))


def c_channel(shop, host):
    channel = Channel.boot(config=ChannelConfig.development(secret=OTHER))
    if host == "fastapi":
        refused("cannot use channel=", lambda: new().use_channel(asgi_app=FastAPI(), channel=channel))
        return
    assert new().use_channel(channel=channel)._channel is channel
    refused("needs a booted Channel, got object", lambda: new().use_channel(channel=object()), TypeError)


def c_channel_settings(shop, host):
    settings, asgi = {"max_cap_age": 1800, "rate_limit_per_minute": 600}, {"asgi_app": FastAPI()} if host == "fastapi" else {}
    app = new().use_channel(channel_settings=settings, secret=OTHER, **asgi)
    channel = app._channel
    assert (channel.config.max_cap_age, channel.config.rate_limit_per_minute, channel.config.secret) == (1800, 600, OTHER)
    # A later call may repeat them, or leave them out.
    assert app.use_channel(**asgi).use_channel(channel_settings=settings, **asgi)._channel is channel
    refused(r"already has a Channel.*\(channel_settings\[max_cap_age\]\)",
            lambda: app.use_channel(channel_settings={**settings, "max_cap_age": 60}, **asgi), RuntimeError)
    if host == "asgi":  # headless first: the settings move along
        assert app.use_channel(asgi_app=FastAPI())._channel.config.max_cap_age == 1800


# --- App.mount -------------------------------------------------------------


def mount(shop, **arguments):
    return App.boot("args").mount(shop, **arguments)


def m_package_dir(shop, host):
    assert set(mount(shop).surfaces) == {"index"}


def m_asgi_app(shop, host):
    async def own(scope, receive, send): ...

    for wrong in (own, APIRouter(), offline(shop, "asgi").asgi):
        for folder in (shop, shop / "no_pages"):
            refused("must be a FastAPI app", lambda: mount(folder, asgi_app=wrong, host=host))
    api = FastAPI()
    if host == "asgi":
        refused("with host='auto' or 'fastapi'", lambda: mount(shop, asgi_app=api, host=host))
        refused("with host='auto' or 'fastapi'", lambda: App.boot("args").use_host(host).mount(shop, asgi_app=api))
    else:
        mount(shop, asgi_app=api, host=host)
        assert "<p>shop</p>" in TestClient(api).get("/").text


def m_host(shop, host):  # each known host: m_asgi_app
    for app in ({}, {"asgi_app": FastAPI()}):
        refused("unknown host 'flask'", lambda: mount(shop, host="flask", **app))


def m_bind_pages(shop, host):
    assert set(mount(shop, bind_pages=False).surfaces) == {"index"}
    refused("bind_pages=False", lambda: mount(shop, bind_pages=False, asgi_app=FastAPI()))


def m_base(shop, host):
    assert "pages" in mount(shop, base="pages").surfaces["index"].source_file


def m_fail_closed(shop, host):
    (shop / "routes" / "broken.py").write_text("raise RuntimeError('broken page')\n", encoding="utf-8")
    refused("broken page", lambda: mount(shop), Exception)
    assert set(mount(shop, fail_closed=False).surfaces) == {"index"}


def m_on_surface(shop, host):
    seen = []
    mount(shop, on_surface=seen.append)
    assert [s.id for s in seen] == ["index"]


# --- create_app ------------------------------------------------------------


def n_dest(shop, host):
    assert (create_app(shop / "made") / "app.py").is_file()


def n_name(shop, host):
    assert "Corner" in (create_app(shop / "made", name="Corner") / "app.py").read_text(encoding="utf-8")


def n_level(shop, host):
    assert "level=2" in (create_app(shop / "made", level=2) / "app.py").read_text(encoding="utf-8")
    refused("unknown level 4", lambda: create_app(shop / "four", level=4))


def n_host(shop, host):
    assert f'"{host}"' in (create_app(shop / "made", host=host) / "app.py").read_text(encoding="utf-8")
    refused(r"unknown host 'flask': use auto\|fastapi\|asgi", lambda: create_app(shop / "flask", host="flask"))
    assert not (shop / "flask").exists()


def n_brand(shop, host):
    assert "Acme" in (create_app(shop / "made", brand="Acme") / "app.py").read_text(encoding="utf-8")


def _rows(prefix):
    return {name[2:]: row for name, row in list(globals().items()) if name.startswith(prefix)}


ROWS = {"build": (build, _rows("b_")), "use_channel": (App.use_channel, _rows("c_")),
        "mount": (App.mount, _rows("m_")), "create_app": (create_app, _rows("n_"))}


@pytest.mark.parametrize("door", ROWS)
def test_every_argument_is_in_the_table(door):
    function, rows = ROWS[door]
    parameters = inspect.signature(function).parameters
    assert set(rows) == set(parameters) - {"self"}
    assert not [p for p in parameters.values() if p.kind in (p.VAR_KEYWORD, p.VAR_POSITIONAL)]


@pytest.mark.parametrize("host", HOSTS)
@pytest.mark.parametrize(("door", "argument"), [(door, name) for door, (_f, rows) in ROWS.items() for name in rows])
def test_the_argument_has_an_effect_or_raises(shop, door, argument, host):
    ROWS[door][1][argument](shop, host)


@pytest.mark.parametrize("carried", [False, True])
def test_a_second_different_channel_names_both_places_and_no_secret(shop, carried):
    asgi = {"asgi_app": FastAPI()} if carried else {}
    app = new().use_channel(secret=SECRET, **asgi)
    app.use_channel(**asgi).use_channel(secret=SECRET, **asgi).use_channel(config=app._channel.config, **asgi)
    for arguments, named in (
        ({"secret": OTHER}, "(secret)"),
        ({"config": ChannelConfig.development(secret=OTHER, path="/own")}, "config.secret"),
        ({"channel": Channel.boot(config=ChannelConfig.development(secret=OTHER))}, "(channel)"),
    ):
        with pytest.raises(RuntimeError, match="already has a Channel") as caught:
            app.use_channel(**arguments, **asgi)
        text = str(caught.value)
        assert named in text and text.count("test_no_argument_is_ignored.py:") == 2
        assert SECRET not in text and OTHER not in text


def test_a_channel_does_not_move_to_a_second_app(shop):
    """Two apps with one secret would each spend the same once-Cap."""
    first, second = FastAPI(), FastAPI()
    app = new().use_channel(asgi_app=first)
    channel = app._channel
    refused(r"already has a Channel.*\(asgi_app\)", lambda: app.use_channel(asgi_app=second), RuntimeError)
    assert app._channel is channel
    assert not hasattr(second.state, "ux_compose_channel") and TestClient(second).post("/ux-channel/action").status_code == 404


def test_a_refused_call_keeps_the_channel_and_its_secret(shop):
    app = new().use_channel(secret=OTHER)
    channel = app._channel
    refused("needs a FastAPI app", lambda: app.use_channel(asgi_app=object()), TypeError)
    assert app._channel is app._behavior._wire is live_channel() is channel
    assert app.use_channel(asgi_app=FastAPI())._channel.config.secret == OTHER


def test_an_app_that_has_started_is_refused_untouched(shop):
    started = FastAPI()
    TestClient(started).get("/")
    app = new().use_channel(secret=OTHER)
    routes, session = list(started.routes), vars(app._behavior).copy()
    refused("before the ASGI app starts", lambda: app.use_channel(asgi_app=started), RuntimeError)
    assert started.routes == routes
    assert {k: v for k, v in vars(app._behavior).items() if session.get(k) is not v} == {}


def test_only_one_way_to_configure_the_channel(shop):
    config = ChannelConfig.development()
    refused("only one of config, secret", lambda: new().use_channel(config=config, secret=SECRET))
    channel = Channel.boot(config=config)
    for own in ({"config": config}, {"channel": channel}):
        refused("channel_settings= cannot change", lambda: new().use_channel(channel_settings={"max_cap_age": 60}, **own))


# region is an argument of Behavior.attach, not a field of ChannelConfig.
@pytest.mark.parametrize("name", ["secret", "path", "redis_url", "allow_memory_stores", "environment", "region", "max_cap_agee"])
@pytest.mark.parametrize("host", HOSTS)
def test_a_setting_that_is_not_the_apps_raises_and_changes_nothing(shop, host, name):
    asgi = FastAPI()
    routes, call = list(asgi.routes), {"asgi_app": asgi} if host == "fastapi" else {}
    app = new()
    refused(name, lambda: app.use_channel(channel_settings={name: SECRET}, **call), TypeError)
    assert app._channel is None and asgi.routes == routes
    assert app.use_channel(**call)._channel is not None


@pytest.mark.parametrize("settings", [{"cek": " Require "}, {"morph_html_policy": None}, {"trace_enabled": False, "trace_http": False}])
def test_the_same_settings_again_are_not_another_channel(shop, monkeypatch, settings):
    """However they are spelled, and with DEBUG, which turns tracing on by default."""
    monkeypatch.setenv("DEBUG", "1")
    app = new().use_channel(channel_settings=settings)
    channel = app._channel
    assert app.use_channel(channel_settings=settings)._channel is channel
    if "trace_http" in settings:
        assert not (channel.config.trace_enabled or channel.config.trace_http)


@pytest.mark.parametrize("host", HOSTS)
def test_channel_settings_are_a_dict_of_values_channel_accepts(shop, host):
    asgi = {"asgi_app": FastAPI()} if host == "fastapi" else {}
    refused("needs a dict", lambda: new().use_channel(channel_settings=Channel.boot(config=ChannelConfig.development()), **asgi), TypeError)
    refused("push_open", lambda: new().use_channel(channel_settings={"push_open": True}, **asgi))  # outside dev only
