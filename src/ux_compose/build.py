"""``app = build(__file__, name="Shop")``: the app of a folder.

It gets the pages of ``routes/``, the components of ``components/``, ``/css`` from ``assets/``, a Channel for the
actions, and an HTML page around each fragment. ``uvicorn app:app`` serves it.

Order: host.open, App, document, Channel, App.mount (scan, bind_pages=False), DirectoryRoutes.discover (the paths),
components, host.bind, css. Two walkers, one product door. The path law and the HTML wrap live elsewhere.
"""
from __future__ import annotations

import ast
import logging
from pathlib import Path
from typing import Any

from ux_compose.app import App
from ux_compose.assets import WebAssets
from ux_compose.routing.core import (
    BuildLockTimeout,
    begin_build_import_wait,
    end_build_import_wait,
    lock_timeout_from_env,
    parse_lock_timeout,
)
from ux_compose.surfaces import mount_components

__all__ = ["BuildLockTimeout", "build"]

_UNSET = object()
logger = logging.getLogger(__name__)


def _rebind_detached_pages(app: Any, registry: dict, bundle: Any, records: list) -> None:
    """Dispatch and GET use the dotted route class, not the scan copy.

    Scan already registered this id in this build. The path-unique module
    is dropped when the build ends, so the dotted instance has to take
    its place. That swap is bookkeeping: it must not go through
    ``behavior.add``, which refuses an id that is taken. A page whose registry
    instance is already the dotted class is left as it is.
    """
    behavior = getattr(app, "_behavior", None)
    if behavior is None:
        return
    components = getattr(behavior, "_components", None)
    if not isinstance(components, dict):
        return
    for rec in records:
        page_cls = getattr(rec, "page_cls", None)
        if not isinstance(page_cls, type):
            continue
        sid = str(getattr(rec.unit, "id", None) or page_cls.__name__.lower())
        inst = registry.get(sid)
        if inst is None or inst is rec.page:
            continue
        inst_mod = str(getattr(type(inst), "__module__", ""))
        page_mod = str(getattr(page_cls, "__module__", ""))
        if rec.page is None and (inst_mod == page_mod or not inst_mod.startswith("ux_surface_")):
            continue
        replacement = page_cls() if rec.page is None else rec.page
        bind = getattr(replacement, "bind_behavior", None)
        if callable(bind):
            bind(behavior)
        else:
            setattr(replacement, "_behavior", behavior)
        components[sid] = replacement
        registry[sid] = replacement
        unit_registry = getattr(bundle, "unit_registry", None)
        if isinstance(unit_registry, dict):
            unit_registry[sid] = replacement


def _resolve_lock_timeout(lock_timeout: Any) -> float | None:
    """None waits until the other build finishes. Omitted reads the env, else 60."""
    if lock_timeout is _UNSET:
        return lock_timeout_from_env()
    return parse_lock_timeout(lock_timeout, where="UX_COMPOSE_BUILD_LOCK_TIMEOUT")


def _const_bool(node: ast.AST) -> bool | None:
    if isinstance(node, ast.Constant):
        return bool(node.value)
    return None


def _settings_openapi(package_dir: Path) -> bool | None:
    """Read ``OPENAPI = True/False`` from ``settings.py`` without importing it."""
    path = package_dir / "settings.py"
    if not path.is_file():
        return None
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    except Exception:
        return None
    for node in tree.body:
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id == "OPENAPI":
                    flag = _const_bool(node.value)
                    if flag is not None:
                        return flag
        elif isinstance(node, ast.AnnAssign):
            target = node.target
            if isinstance(target, ast.Name) and target.id == "OPENAPI" and node.value is not None:
                flag = _const_bool(node.value)
                if flag is not None:
                    return flag
    return None


def _without_channel_script(wrap: Any) -> Any:
    """The author's shell without the Channel client, for an app without a Channel.

    The page is filtered, not the Document: a wrap keeps its own reference to
    it, and another build may use the same Document with a Channel. A wrap that
    returns a string is left as it is.
    """
    from ux_compose.live_client import CHANNEL_JS_URL

    prefix = CHANNEL_JS_URL.rpartition("/")[0] + "/"

    def shell(*args: Any) -> Any:
        page = wrap(*args)
        for part in (getattr(page, "head", None), getattr(page, "body", None)):
            nodes = getattr(part, "children", None)
            if isinstance(nodes, list):
                nodes[:] = [n for n in nodes if not str((getattr(n, "attributes", None) or {}).get("src", "")).startswith(prefix)]
        return page

    return shell


def _warn_actions_without_channel(bundle: Any) -> None:
    """One warning per component whose actions no click can reach."""
    from ux_compose.surfaces import _is_action

    for surface in getattr(bundle, "surfaces", {}).values():
        names = [n for n in dir(surface.cls) if not n.startswith("_") and _is_action(getattr(surface.cls, n, None))]
        if names:
            logger.warning(
                "%s has live actions, but this app has no Channel, so a click on them does nothing: %s. "
                "Build with level=2 or higher (and without live='null'), or remove the actions. (%s)",
                surface.symbol, ", ".join(f"{surface.id}.{n}" for n in names), surface.source_file,
            )


def _shell(name: str, css: str) -> Any:
    """The Document of an app that writes none."""
    from ux_dom import Channel, Csp, Document, XElement
    from ux_dom.dom import link, meta, title

    return Document(
        head=[
            meta(charset="utf-8"),
            meta(name="viewport", content="width=device-width, initial-scale=1"),
            title(name),
            link(href=css, rel="stylesheet"),
        ],
        body=[],
        ensure_csrf_token=False,
    ).use(XElement(), Csp.auto(), Channel.optional())


def _attach_document(app: Any, document: Any, css: str, *, use_htmx: bool) -> Any:
    """Attach the author's Document, or the one of ``_shell``. HTMX stays opt-in."""
    try:
        if document is None:
            document = _shell(app.name, css)
        if use_htmx:
            from ux_compose.htmx import Htmx

            document.use(Htmx())
        app.use_dom(document)
        return document
    except ImportError as exc:
        raise ImportError(
            "ux-dom is required (Python ≥3.14). "
            "ux-compose hard-depends on the pinned specialist stack. "
            "Pass build(document=) with an author Document."
        ) from exc


def build(
    package_dir: str | Path,
    *,
    name: str = "App",
    host: str = "auto",
    live: str = "auto",
    level: int | str = "auto",
    base: str = "routes",
    fail_closed: bool = True,
    use_htmx: bool = False,
    asgi_app: Any = None,
    document: Any = None,
    wrap: Any = _UNSET,
    cek: str = "require",
    channel_settings: dict[str, Any] | None = None,
    openapi: Any = _UNSET,
    strict_caps: bool = True,
    lock_timeout: Any = _UNSET,
) -> App:
    """The app in the folder of ``package_dir``: that folder, or a file in it (``__file__``).

    name:
      The name of the app, and the title of its pages.

    document:
      Your own ux-dom ``Document``. Without one a page has this title, a viewport, ``/css/output.css`` and the
      scripts, with ``Csp.auto()``.

    wrap:
      What puts the HTML page around a fragment. Defaults to the document. ``wrap=None``: the bare fragment.

    use_htmx:
      Attach :class:`ux_compose.htmx.Htmx` (pinned htmx scripts with SRI).
      A page GET with ``HX-Request: true`` that is not a history restore
      gets the fragment, not the Document shell; HTML page responses send
      ``Vary: HX-Request``.

    openapi:
      FastAPI Swagger / ReDoc / ``/openapi.json``. Default off so
      ``routes/docs.py`` can own GET ``/docs``. ``True`` opts in.
      When omitted, ``settings.OPENAPI`` is honoured if present.
      Raises where it cannot apply: ``True`` on ``host="asgi"``, or
      another value than your own ``asgi_app`` has.

    asgi_app:
      Your own FastAPI app. Any other app raises.

    host:
      - ``"auto"`` — FastAPI if importable, else DirectoryASGI
      - ``"fastapi"`` — FastAPI + page binder (preferred)
      - ``"asgi"`` — DirectoryASGI. With a live Channel, a FastAPI app carries it and passes the rest on

    live:
      - ``"auto"`` — Channel, unless ``level`` is 1. ``build`` raises when it cannot attach
      - ``"channel"`` — Channel
      - ``"null"`` — offline Behavior only

    level:
      - ``"auto"`` — Channel and Motion; offline with ``live="null"``
      - ``1`` — no Channel. Raises with ``live="channel"``
      - ``2`` — Channel, no Motion. ``3`` — both. Raises with ``live="null"``

    cek:
      - ``"require"`` — product Cap Host (cek-runtime via ``App.use_cek``).
        Default. Skipped without a Channel.
        Cap Host ≠ HTTP Product host (ADR 0002).
      - ``"off"`` — only without a Channel. A live Channel boots with the Cap Host, so ``build`` raises

    channel_settings:
      Fields of ux-channel's ``ChannelConfig``, such as
      ``{"rate_limit_per_minute": 600, "max_cap_age": 1800}``. An unknown
      name raises, and so does any setting without a Channel.

    lock_timeout:
      Seconds to wait while another thread is importing this package name.
      Omitted reads ``UX_COMPOSE_BUILD_LOCK_TIMEOUT``, otherwise 60.
      A blank string is that same default. ``0`` tries once and raises
      ``BuildLockTimeout`` without waiting. ``None``, ``none``, and
      ``inf`` (any case) wait until the other import ends. A negative
      number, ``nan``, or any other bad value raises ``ValueError``.
      The message names ``UX_COMPOSE_BUILD_LOCK_TIMEOUT``. ``-1`` does
      not wait forever. ``App.mount`` and ``DirectoryRoutes.discover``
      use this same parser.
    """
    from ux_compose.routing.core import DirectoryRoutes, RouterHooks
    from ux_compose.routing.core import begin_build_module_notes, end_build_module_notes
    from ux_compose.routing.core import isolate_package_imports, package_build_lock
    from ux_compose.routing.core import pin_package_finder, unpin_package_finder
    from ux_compose.routing.core import (
        release_build_package_modules,
        snapshot_package_modules,
    )
    from ux_compose.routing.host import KIND_FASTAPI, bind as host_bind
    from ux_compose.routing.host import open as host_open
    from ux_compose.wire.cek import resolve_cek_mode

    package_dir = Path(package_dir).resolve()
    if package_dir.is_file():
        package_dir = package_dir.parent
    assets = WebAssets.from_app_root(package_dir)
    host_l = (host or "auto").lower()
    live_l = (live or "auto").lower()

    if live_l not in ("auto", "channel", "null"):
        raise ValueError(f"unknown live {live!r}: use auto|channel|null")
    auto_level = isinstance(level, str) and str(level).lower() == "auto"
    if not auto_level and int(level) not in (1, 2, 3):
        raise ValueError(f"unknown level {level!r}: use auto|1|2|3")
    offline_level = not auto_level and int(level) == 1
    if offline_level and live_l == "channel":
        raise ValueError(f"level={level!r} has no Channel, but live={live!r} asks for one: use level 2 or 3")
    if live_l == "null" and not auto_level and not offline_level:
        raise ValueError(f"level={level!r} needs a Channel, but live={live!r} has none: use level 1")
    want_channel = live_l != "null" and not offline_level
    if channel_settings is not None and not want_channel:
        raise ValueError(f"channel_settings= needs a Channel, but live={live!r} and level={level!r} have none")
    if base != "routes" and not (package_dir / base).is_dir():
        raise ValueError(f"build(base={base!r}): there is no folder {package_dir / base}")
    cek_mode = resolve_cek_mode(cek)

    if openapi is _UNSET:
        settings_flag = _settings_openapi(package_dir)
        openapi_flag = bool(settings_flag) if settings_flag is not None else False
    else:
        openapi_flag = bool(openapi)

    asgi, kind = host_open(
        name=name, host=host_l, asgi_app=asgi_app, openapi=openapi_flag
    )
    if (openapi is not _UNSET or openapi_flag) and openapi_flag != bool(getattr(asgi, "openapi_url", None)):
        raise ValueError(
            f"openapi={openapi_flag} has no effect here: host='asgi' has no OpenAPI, "
            "and your own asgi_app sets it in FastAPI(openapi_url=...)"
        )

    # Boot is L1. Channel/Motion attach below, after the process exists.
    app = App(name, strict_caps=strict_caps)
    document = _attach_document(app, document, assets.css_href, use_htmx=use_htmx)
    author_wrap = document if wrap is _UNSET else wrap
    partial = None
    if use_htmx:
        from ux_compose.htmx import is_partial

        partial = is_partial

    # A failure raises. Only live="null" and level 1 start without Channel.
    if want_channel:
        if kind != KIND_FASTAPI:
            from ux_compose.routing.fastapi import create

            asgi = create(name)  # carries the Channel; host_bind puts the pages behind it
        app.use_channel(asgi_app=asgi, channel_settings=channel_settings)
        # Product Cap Host: App door → Channel → CekHostCapService → cek-runtime.
        # Isolation: no ux_channel import here.
        app.use_cek(mode=cek_mode)
        if auto_level or int(level) >= 3:
            app.use_motion()
    elif callable(author_wrap):
        author_wrap = _without_channel_script(author_wrap)

    # Same folder name imports one at a time. The lock is reentrant for
    # this thread and times out for another thread. It is not global, so
    # other package names keep running, and package_import_lock stays off
    # the route body. isolate releases this lock while it waits for another
    # folder's import, then takes it again. Holding it across that wait
    # deadlocks a main.py that calls build().
    name_lock = package_build_lock(package_dir.name)
    timeout = _resolve_lock_timeout(lock_timeout)
    wait_token = begin_build_import_wait(timeout)
    acquired = False
    try:
        if timeout is None:
            name_lock.acquire()
            acquired = True
        elif name_lock.acquire(timeout=timeout):
            acquired = True
        else:
            raise BuildLockTimeout(package_dir.name, timeout)
        finder = pin_package_finder(package_dir)
        try:
            before = snapshot_package_modules(package_dir)
            begin_build_module_notes()
            try:
                isolate_package_imports(package_dir)

                bundle = app.mount(
                    package_dir,
                    asgi_app=None,
                    base=base,
                    fail_closed=fail_closed,
                    bind_pages=False,
                )


                registry = dict(getattr(bundle, "unit_registry", {}) or {})

                def _resolve(cls, path, name):
                    sid = str(getattr(cls, "id", None) or cls.__name__.lower())
                    return registry.get(sid)

                core = DirectoryRoutes(
                    package_dir,
                    base_directory=base,
                    hooks=RouterHooks(resolve_unit=_resolve),
                    fail_closed=fail_closed,
                )
                core.discover()
                _rebind_detached_pages(app, registry, bundle, core.records)
                mount_components(package_dir, app, bundle, fail_closed=fail_closed)
                if not want_channel:
                    _warn_actions_without_channel(bundle)
                asgi = host_bind(
                    asgi=asgi,
                    kind=kind,
                    core=core,
                    document=document,
                    wrap=author_wrap,
                    resolve_unit=_resolve,
                    partial=partial,
                )
                if bundle is not None and core.records:
                    bundle.route_table = core.route_table()
            finally:
                end_build_module_notes()
                release_build_package_modules(package_dir, before)
        finally:
            unpin_package_finder(finder)
    finally:
        if acquired and name_lock.depth_of_current() > 0:
            name_lock.release()
        end_build_import_wait(wait_token)

    app.asgi, app.bundle = assets.mount_css(asgi), bundle
    return app
