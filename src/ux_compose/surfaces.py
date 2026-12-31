"""
Surface catalog + mount — additive world-builder.

Does not replace App.add or Channel.
It unifies scan → validate → Behavior registration → optional Page gate.

Laws enforced here:
* fail-closed id / path clashes
* ≤1 page owner per file (extra renderables become fragments: no URL)
* define-in-module only (imported classes are not auto-registered)

Page unit + host bind (when asgi_app is provided):
* Page units live under ``base_directory`` (default ``routes/``).
* Class name should match the module stem (``hello.py`` → ``Hello``).
* ``mount_surfaces`` builds ``RouterHooks(resolve_unit=...)`` so the
  synthetic page GET receives the live Behavior instance from
  ``unit_registry`` (keyed by ``cls.id`` or ``cls.__name__.lower()``).
* Page units have no HTTP verbs. Isolation: no Compose types leak into
  ux-dom render.
* Host bind lives in ``surfaces_host`` (Invisible Strategy — ``ux_compose.routing``).
"""

from __future__ import annotations

import importlib
import logging
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Optional, Sequence

from ux_compose.component import Component, written_as
from ux_compose.routing.core import (
    import_route_module,
    isolate_package_imports,
    load_detached_module,
)

logger = logging.getLogger("ux_compose.surfaces")

__all__ = [
    "ActionInfo",
    "Surface",
    "SurfaceBundle",
    "SurfaceError",
    "scan_surfaces",
    "validate_surfaces",
    "mount_surfaces",
    "mount_components",
]


class SurfaceError(Exception):
    def __init__(self, message: str, *, errors: Optional[list[str]] = None):
        super().__init__(message)
        self.errors = list(errors or [])


@dataclass(frozen=True)
class ActionInfo:
    name: str
    publish: bool = True
    caps: tuple[str, ...] = ()


@dataclass
class Surface:
    """One product unit in the catalog."""

    id: str
    cls: type
    module: str
    symbol: str
    source_file: str
    is_page: bool = False
    url_path: str = ""
    actions: tuple[ActionInfo, ...] = ()
    instance: Any = None


@dataclass
class SurfaceBundle:
    """Sealed mount evidence — additive observability."""

    surfaces: dict[str, Surface] = field(default_factory=dict)
    route_table: list[dict[str, Any]] = field(default_factory=list)
    action_table: list[dict[str, Any]] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    sealed: bool = False
    unit_registry: dict[str, Any] = field(default_factory=dict)



def _is_action(obj: Any) -> bool:
    if obj is None or not callable(obj):
        return False
    if getattr(obj, "_ux_behavior_action", False):
        return True
    fn = getattr(obj, "__func__", None)
    if fn is not None and getattr(fn, "_ux_behavior_action", False):
        return True
    if type(obj).__name__ in ("ActionMethod", "BoundAction"):
        return True
    if getattr(obj, "_ux_action", False):
        return True
    return False


def _action_infos(cls: type) -> tuple[ActionInfo, ...]:
    out: list[ActionInfo] = []
    for name, val in vars(cls).items():
        if name.startswith("_") or not _is_action(val):
            continue
        caps = tuple(
            getattr(val, "_ux_behavior_caps", None)
            or getattr(val, "_ux_caps", ())
            or ()
        )
        publish = bool(getattr(val, "_ux_publish", True))
        out.append(ActionInfo(name=name, publish=publish, caps=caps))
    return tuple(sorted(out, key=lambda a: a.name))


def _is_renderable(cls: type) -> bool:
    return any(
        callable(getattr(cls, n, None))
        for n in ("render", "__render__", "__async_render__")
    )


def _is_unit_cls(cls: type) -> bool:
    if not isinstance(cls, type) or cls.__name__.startswith("_"):
        return False
    for b in cls.__mro__:
        mod = getattr(b, "__module__", "") or ""
        if b.__name__ == "Component" and (
            mod.startswith("ux_compose") or mod.startswith("ux_behavior")
        ):
            return True
    if _is_renderable(cls) and (_action_infos(cls) or getattr(cls, "routes", None)):
        return True
    return False


def _folder_url_prefix(rel_dir: str, base_directory: str) -> str:
    rel = rel_dir.replace("\\", "/").strip("/")
    base = base_directory.replace("\\", "/").strip("/")
    if rel == base or not rel:
        return ""
    if rel.startswith(base + "/"):
        parts = rel[len(base) + 1 :].split("/")
    else:
        parts = rel.split("/") if rel else []
    cleaned: list[str] = []
    for part in parts:
        if not part or part.startswith("_") or part == ".":
            continue
        if part == "..":
            if cleaned:
                cleaned.pop()
            continue
        if part.startswith("(") and part.endswith(")"):
            continue
        cleaned.append(part)
    return ("/" + "/".join(cleaned)) if cleaned else ""


def _file_url(prefix: str, stem: str) -> str:
    from ux_compose.routing.core import http_path

    segs = [p for p in (prefix or "").strip("/").split("/") if p] + [stem]
    return http_path(*segs)


def _same_resolved_file(mod: Any, file: Path) -> bool:
    origin = getattr(mod, "__file__", None)
    if not isinstance(origin, str) or not origin:
        return False
    try:
        return Path(origin).resolve() == file.resolve()
    except OSError:
        return False


def _load_from_file(module: str, file: Path) -> Any:
    """Load ``file`` under a name that is unique to its resolved path.

    A name derived only from the dotted module would be shared by two
    directories that use the same folder name. Module code runs outside
    ``package_import_lock``.
    """
    del module
    return load_detached_module(file)


def _import_module(module: str, file: Path) -> Any:
    resolved = Path(file).resolve()
    cached = sys.modules.get(module)
    if cached is not None and _same_resolved_file(cached, resolved):
        return import_route_module(module, resolved)
    try:
        loaded = importlib.import_module(module)
    except Exception:
        return _load_from_file(module, file)
    if _same_resolved_file(loaded, resolved):
        return import_route_module(module, resolved)
    return _load_from_file(module, file)


def scan_surfaces(
    package_dir: str | Path,
    *,
    base_directory: str = "routes",
    fail_closed: bool = False,
) -> list[Surface]:
    """Discover units under package_dir/base_directory (define-in-module only)."""
    root = Path(package_dir).resolve()
    isolate_package_imports(root)
    base = root / base_directory
    if not base.exists():
        return []

    pkg = root.name
    found: list[Surface] = []

    for file in sorted(base.rglob("*.py")):
        if file.name == "__init__.py" or file.stem.startswith("_"):
            continue
        if any(p.startswith("_") for p in file.relative_to(root).parts[:-1]):
            continue

        rel_parent = str(file.parent.relative_to(root)).replace("\\", "/")
        module = f"{pkg}.{rel_parent.replace('/', '.')}.{file.stem}".replace("..", ".")
        while ".." in module:
            module = module.replace("..", ".")

        try:
            mod = _import_module(module, file)
        except Exception as exc:
            logger.exception("surface scan import failed %s: %s", file, exc)
            if fail_closed:
                raise SurfaceError(
                    f"surface scan import failed {file}: {exc}"
                ) from exc
            continue

        mod_name = getattr(mod, "__name__", module)
        prefix = _folder_url_prefix(rel_parent, base_directory)
        url = _file_url(prefix, file.stem)

        from ux_compose.routing.core import _stem_key, page_object

        page = page_object(mod, file.stem)
        if page is not None:
            found.append(
                Surface(
                    id=page.id,
                    cls=type(page),
                    module=mod_name,
                    symbol=type(page).__name__,
                    source_file=str(file),
                    is_page=True,
                    url_path=url,
                    actions=_action_infos(type(page)),
                    instance=page,
                )
            )

        units_in_file: list[tuple[str, type]] = []
        for name, obj in vars(mod).items():
            if name.startswith("_") or not isinstance(obj, type):
                continue
            if not _is_unit_cls(obj) or obj is type(page):
                continue
            if getattr(obj, "__module__", None) not in (mod_name, module, file.stem):
                continue
            units_in_file.append((name, obj))

        page_assigned = page is not None
        stem = _stem_key(file.stem)
        for name, obj in units_in_file:
            sid = str(getattr(obj, "id", None) or obj.__name__.lower())
            renderable = _is_renderable(obj)
            stem_hit = stem in (_stem_key(name), _stem_key(obj.__name__))
            is_page = bool(renderable and stem_hit and not page_assigned)
            if is_page:
                page_assigned = True
            found.append(
                Surface(
                    id=sid,
                    cls=obj,
                    module=mod_name,
                    symbol=name,
                    source_file=str(file),
                    is_page=is_page,
                    url_path=url if is_page else "",
                    actions=_action_infos(obj),
                )
            )

    return found


def _component_module(root: Path, file: Path) -> Any:
    """The module of a file in ``components/``, under the name that a page has for it, or can have later."""
    short = ".".join(file.relative_to(root).with_suffix("").parts)
    names = (short, f"{root.name}.{short}")
    loaded = [n for n in names if n in sys.modules and _same_resolved_file(sys.modules[n], file)]
    if len(loaded) == 2 and any(isinstance(obj, Component) for obj in vars(sys.modules[short]).values()):
        raise SurfaceError(f"{file} is imported as {loaded[0]} and as {loaded[1]}, so its objects exist twice: use one name")
    if loaded:
        return sys.modules[loaded[0]]
    package = sys.modules.get("components")
    ours = package is None or str(root / "components") in map(str, getattr(package, "__path__", ()))
    on_path = any(Path(entry or ".").resolve() == root for entry in sys.path)
    return importlib.import_module(short) if ours and on_path else _import_module(names[1], file)


def mount_components(package_dir: str | Path, app: Any, bundle: SurfaceBundle, *, fail_closed: bool = True) -> None:
    """Add what the files of ``components/`` make: each object, and each class that has no object of its id.

    Only with state or actions; the others need no app. A name or file that starts with ``_`` is private.
    """
    root = Path(package_dir).resolve()
    folder = root / "components"
    objects: dict[int, Surface] = {}
    classes: list[Surface] = []
    for file in sorted(folder.rglob("*.py")):
        if any(part.startswith("_") for part in file.relative_to(folder).parts):
            continue
        try:
            module = _component_module(root, file)
        except SurfaceError:
            raise
        except Exception as exc:
            logger.exception("component import failed %s: %s", file, exc)
            if fail_closed:
                raise SurfaceError(f"component import failed {file}: {exc}") from exc
            continue
        for name, obj in vars(module).items():
            cls = obj if isinstance(obj, type) else type(obj)
            if name.startswith("_") or not issubclass(cls, Component) or not cls._ux_live:
                continue
            made = Surface(id=obj.id, cls=cls, module=module.__name__, symbol=name, source_file=str(file),
                           actions=_action_infos(cls))
            if obj is not cls:
                made.instance = obj
                objects.setdefault(id(obj), made)  # one that another file imports is the same one
            elif cls.__module__ == module.__name__:
                classes.append(made)
    known = app.behavior.components()
    for made in [*objects.values(), *classes]:
        there = known.get(made.id)
        if there is not None and (there is made.instance or made.instance is None and written_as(type(there)) == written_as(made.cls)):
            continue
        app.add(made.instance or made.cls)
        known = app.behavior.components()
        made.instance = known[made.id]
        bundle.surfaces[made.id] = made
        bundle.unit_registry[made.id] = made.instance
        bundle.action_table += _action_rows(made)


def _action_rows(surface: Surface) -> list[dict[str, Any]]:
    return [
        {"name": f"{surface.id}.{a.name}", "surface": surface.id, "publish": a.publish, "caps": list(a.caps)}
        for a in surface.actions
    ]


def validate_surfaces(surfaces: Sequence[Surface], *, fail: bool = True) -> list[str]:
    errors: list[str] = []
    ids: set[str] = set()
    paths: set[str] = set()

    for s in surfaces:
        if not s.id or not str(s.id).strip():
            errors.append(f"{s.symbol}: empty id")
        if s.id in ids:
            errors.append(f"duplicate surface id {s.id!r}")
        ids.add(s.id)

        if s.is_page:
            if not s.url_path:
                errors.append(f"{s.id}: page without url_path")
            elif s.url_path in paths:
                errors.append(f"duplicate page path {s.url_path!r}")
            else:
                paths.add(s.url_path)

        for a in s.actions:
            if not hasattr(s.cls, a.name):
                errors.append(f"{s.id}.{a.name}: method missing")

    if errors and fail:
        raise SurfaceError(
            "surface validation failed:\n  - " + "\n  - ".join(errors),
            errors=errors,
        )
    return errors


def mount_surfaces(
    *,
    package_dir: str | Path,
    base_directory: str = "routes",
    compose_app: Any = None,
    asgi_app: Any = None,
    fail_closed: bool = True,
    bind_pages: bool = True,
    on_surface: Optional[Callable[[Surface], None]] = None,
    host: str = "auto",
) -> SurfaceBundle:
    """Scan → validate → Behavior.add → optional page router.

    Host bind is delegated to ``surfaces_host.attach_page_router``
    (``ux_compose.routing.DirectoryRoutes`` + ``host.bind``).

    ``asgi_app`` is a FastAPI app that gets the pages. Any other app raises,
    and so does ``bind_pages=False`` with an ``asgi_app``.
    """
    from ux_compose.routing.host import check

    check(host, asgi_app)
    if asgi_app is not None and not bind_pages:
        raise ValueError("bind_pages=False puts no page on asgi_app: leave one of the two out")
    surfaces = scan_surfaces(
        package_dir,
        base_directory=base_directory,
        fail_closed=fail_closed,
    )
    errors = validate_surfaces(surfaces, fail=fail_closed)
    bundle = SurfaceBundle(errors=list(errors))

    if compose_app is not None and surfaces:
        classes = [s.instance or s.cls for s in surfaces]
        if hasattr(compose_app, "add"):
            compose_app.add(*classes)

        behavior = getattr(compose_app, "_behavior", None) or getattr(
            compose_app, "behavior", None
        )
        components = {}
        if behavior is not None and hasattr(behavior, "components"):
            try:
                components = dict(behavior.components())
            except Exception:
                components = {}

        for s in surfaces:
            inst = components.get(s.id)
            if inst is None:
                try:
                    inst = s.cls()
                except Exception:
                    inst = None
            s.instance = inst
            bundle.surfaces[s.id] = s
            if inst is not None:
                bundle.unit_registry[s.id] = inst
            bundle.action_table += _action_rows(s)

            if s.is_page and s.url_path:
                bundle.route_table.append(
                    {
                        "method": ["get"],
                        "path": s.url_path,
                        "surface": s.id,
                        "file": s.source_file,
                    }
                )
            if on_surface is not None:
                on_surface(s)
    else:
        for s in surfaces:
            bundle.surfaces[s.id] = s
            bundle.action_table += _action_rows(s)

            if s.is_page and s.url_path:
                bundle.route_table.append(
                    {
                        "method": ["get"],
                        "path": s.url_path,
                        "surface": s.id,
                        "file": s.source_file,
                    }
                )

    if asgi_app is not None:
        try:
            from ux_compose.surfaces_host import attach_page_router

            document = getattr(compose_app, "_document", None) if compose_app is not None else None
            table = attach_page_router(
                asgi_app=asgi_app,
                package_dir=package_dir,
                base_directory=base_directory,
                unit_registry=bundle.unit_registry,
                fail_closed=fail_closed,
                host=host,
                document=document,
                wrap=document,
            )
            if table:
                bundle.route_table = table
        except ImportError:
            if fail_closed:
                raise
            logger.warning("page router not available; page gate skipped")

    bundle.sealed = True
    return bundle
