"""Doctor — protective coach for ux-compose."""
from __future__ import annotations

import ast
import errno
import importlib.machinery
import json
import os
import posixpath
import re
import socket
import sys
from bisect import bisect_left, bisect_right
from collections.abc import Mapping
from dataclasses import dataclass, field
from functools import cache
from importlib.util import find_spec
from pathlib import Path
from typing import Any, Iterable, List, Optional

__all__ = [
    "doctor",
    "DoctorResult",
    "IsolationViolation",
    "scan_isolation",
    "scan_render_chrome",
    "scan_shared_content",
    "scan_cek_host",
    "scan_fastapi_docs_collision",
    "scan_store_clone",
    "scan_store_precedence",
    "secret_readiness",
    "scan_product_readiness",
    "stdlib_shadows",
]


class IsolationViolation(Exception):
    """Raised when product code imports the wire or violates a hard law."""


FORBIDDEN_IMPORTS = {
    "ux_channel", "cek", "cek_host", "cek_surface", "MotionChannel",
}


# Not app source. Tool caches go by name. A venv needs ``pyvenv.cfg`` AND an
# interpreter; a bundle from ``uxcompose build --package`` needs a MANIFEST
# whose file list and hashes match the dir. Anything less is source.
SKIP_DIRS = frozenset({"__pycache__", ".git", ".pytest_cache", ".mypy_cache", "node_modules"})
BUNDLE_GENERATOR = "uxcompose build --package"
BUNDLE_GENERATED = frozenset({"MANIFEST.json", "run.sh", "README.RUN.txt"})
BUNDLE_TMP = ".uxcompose-"  # the work folder of a build; a killed one leaves it behind


def is_venv(path: str | Path) -> bool:
    p = Path(path)
    return (p / "pyvenv.cfg").is_file() and (
        os.path.lexists(p / "bin" / "python") or os.path.lexists(p / "Scripts" / "python.exe")
    )


def bundle_changes(path: str | Path, *, allow_venv: bool = True) -> list[str] | None:
    """What in a ``uxcompose build --package`` bundle that tool did not write; None if not one.

    A bundle's ``MANIFEST.json`` carries the marker. ``[]``: every listed file
    exists with that sha256, and the dir holds nothing else but the generated
    files, ``__pycache__/`` (from running it) and, with ``allow_venv``, a venv.
    Otherwise the extra files (under a dir the bundle does not have, that dir
    once, as ``name/``) and ``rel (changed)`` / ``rel (missing)`` for listed files.
    """
    import hashlib

    p = Path(path)
    try:
        manifest = json.loads((p / "MANIFEST.json").read_text(encoding="utf-8"))
        if not isinstance(manifest, dict) or manifest.get("generator") != BUNDLE_GENERATOR:
            return None
        listed = {f["path"]: f["sha256"] for f in manifest["files"]}
    except (OSError, ValueError, KeyError, TypeError):
        return None
    expected = set(listed) | BUNDLE_GENERATED
    expected_dirs = {parent.as_posix() for rel in expected for parent in Path(rel).parents}
    changes: list[str] = []
    for rel, digest in listed.items():
        f = p / rel
        if not f.is_file():
            changes.append(f"{rel} (missing)")
        elif f.is_symlink() or hashlib.sha256(f.read_bytes()).hexdigest() != digest:
            changes.append(f"{rel} (changed)")
    extra: set[str] = set()
    for dirpath, dirnames, filenames in os.walk(p):
        here = Path(dirpath)
        for d in dirnames:
            if (here / d).is_symlink() or (here / d).is_junction():
                extra.add(f"{(here / d).relative_to(p).as_posix()}/")
        dirnames[:] = [
            d
            for d in dirnames
            if d != "__pycache__"
            and not (here / d).is_symlink()
            and not (here / d).is_junction()
            and not (allow_venv and is_venv(here / d))
        ]
        for f in filenames:
            rel = (here / f).relative_to(p)
            if rel.as_posix() in expected:
                continue
            outer = next((d for d in reversed(rel.parents[:-1]) if d.as_posix() not in expected_dirs), None)
            extra.add(f"{outer.as_posix()}/" if outer else rel.as_posix())
    return sorted(changes + sorted(extra))


def is_bundle(path: str | Path, *, allow_venv: bool = True) -> bool:
    """True when ``path`` is a bundle ``uxcompose build --package`` wrote and nobody changed."""
    return bundle_changes(path, allow_venv=allow_venv) == []


# App source dirs at the root. Never skipped as a venv or bundle: two planted files would hide them.
SOURCE_DIRS = frozenset({"routes", "components", "assets", "deploy"})


def is_skipped_dir(path: Path, root: Path) -> bool:
    top, *below = path.relative_to(root).parts
    if path.name in SKIP_DIRS:
        return True
    if top in SOURCE_DIRS:  # never holds a build's work folder: --out is refused there, and routes/ serves any name
        return bool(below) and (is_venv(path) or is_bundle(path))
    return path.name.startswith(BUNDLE_TMP) or is_venv(path) or is_bundle(path)


def _walk_py(root: Path, notes: list[str] | None = None) -> list[Path]:
    """``*.py`` under ``root`` outside skipped dirs; ``notes`` gets one line per changed bundle."""
    found: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(root):
        here = Path(dirpath)
        dirnames[:] = sorted(
            d
            for d in dirnames
            # os.walk follows a Windows junction: one pointing up the tree loops, one pointing out leaves the app.
            if not (here / d).is_symlink()
            and not (here / d).is_junction()
            and not is_skipped_dir(here / d, Path(root))
        )
        if notes is not None and here != Path(root) and (changes := bundle_changes(here)):
            notes.append(
                f"{here} is a uxcompose bundle holding {', '.join(changes[:5])} "
                "(not written by uxcompose), so it is scanned as app source"
            )
        found.extend(Path(dirpath) / f for f in sorted(filenames) if f.endswith(".py"))
    return found


def _norm(path: Path | str) -> str:
    return str(path).replace("\\", "/")


def _is_forbidden(name: str) -> bool:
    if not name:
        return False
    return any(name == f or name.startswith(f + ".") for f in FORBIDDEN_IMPORTS)


def scan_isolation(paths: Iterable[str | Path]) -> list[str]:
    diagnostics: list[str] = []
    for raw in paths:
        p = Path(raw)
        if not p.exists() or p.suffix != ".py":
            continue
        if "ux_compose/wire" in _norm(p):
            continue
        try:
            tree = ast.parse(p.read_text(encoding="utf-8"), filename=str(p))
        except Exception as e:
            diagnostics.append(f"Could not parse {p}: {e}")
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if _is_forbidden(alias.name):
                        diagnostics.append(
                            f"Isolation violation in {p}: importing `{alias.name}`. Move behind wire/."
                        )
            elif isinstance(node, ast.ImportFrom):
                mod = node.module or ""
                if _is_forbidden(mod):
                    diagnostics.append(
                        f"Isolation violation in {p}: `from {mod} import ...`. Move behind wire/."
                    )
                for alias in node.names:
                    full = f"{mod}.{alias.name}" if mod else alias.name
                    if _is_forbidden(full) or _is_forbidden(alias.name):
                        diagnostics.append(
                            f"Isolation violation in {p}: from {mod} import {alias.name}."
                        )
    return diagnostics


_STORE_CLONE_CLASS_NAMES = frozenset(
    {
        "FileStateStore",
        "MemoryStateStore",
        "RedisStateStore",
        "StateConflict",
        "EditSlot",
    }
)


def scan_store_clone(paths: Iterable[str | Path]) -> list[str]:
    """Ownership Law: Channel owns StateStore. Compose must not clone it.

    ``serve_state.py`` is lifecycle (env / path / prepare / clear / drop).
    A second ``class FileStateStore`` in this tree is the PR #58 failure.
    """
    diagnostics: list[str] = []
    for raw in paths:
        p = Path(raw)
        if not p.exists() or p.suffix != ".py":
            continue
        sp = _norm(p)
        if "ux_compose/wire" in sp:
            continue
        if "/tests/" in sp:
            continue
        try:
            tree = ast.parse(p.read_text(encoding="utf-8"), filename=str(p))
        except Exception:
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef) and node.name in _STORE_CLONE_CLASS_NAMES:
                diagnostics.append(
                    f"Ownership violation in {p}: cloned StateStore class "
                    f"`{node.name}`. Channel owns stores; compose "
                    f"serve_state.py is lifecycle only (ADR 0006)."
                )
    return diagnostics


def scan_dual_document(paths: Iterable[str | Path]) -> list[str]:
    diagnostics: list[str] = []
    doc_calls: list[str] = []
    for raw in paths:
        p = Path(raw)
        if not p.exists() or p.suffix != ".py":
            continue
        sp = _norm(p)
        if "/tests/" in sp or sp.endswith("/tests") or "site-packages" in sp:
            continue
        try:
            tree = ast.parse(p.read_text(encoding="utf-8"), filename=str(p))
        except Exception:
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                func = node.func
                name = getattr(func, "id", None) or getattr(func, "attr", None)
                if name == "Document":
                    doc_calls.append(f"{p}:{getattr(node, 'lineno', '?')}")
    if len(doc_calls) > 1:
        diagnostics.append(
            f"Possible dual-Document risk: Document() appears {len(doc_calls)} times "
            f"({', '.join(doc_calls[:3])}...)."
        )
    return diagnostics


_RENDER_CHROME_SKIP = ("/tests/", "/src/ux_compose/", "site-packages")
_STUNNING_ROOT = "stunning-root"
_NAV_CLASS = (
    'class="nav"',
    "class='nav'",
    'className="nav"',
    "className='nav'",
)
_BRAND_MARKS = (
    "class=\"brand\"",
    "class='brand'",
    "className=\"brand\"",
    "className='brand'",
    "StunningCek",
)


def _is_routes_file(path: Path) -> bool:
    parts = Path(_norm(path)).parts
    return "routes" in parts and path.suffix == ".py"


def _render_chunks(src: str) -> list[str]:
    try:
        tree = ast.parse(src)
    except Exception:
        return []
    chunks: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == "render":
            chunk = ast.get_source_segment(src, node)
            if not chunk:
                lines = src.splitlines()
                start = max(0, (node.lineno or 1) - 1)
                end = node.end_lineno or start + 1
                chunk = "\n".join(lines[start:end])
            if chunk:
                chunks.append(chunk)
    return chunks


def scan_render_chrome(paths: Iterable[str | Path]) -> list[str]:
    """Teach: the brand bar belongs on ``wrap=``, not inside ``routes/*.py`` render().

    Residual (not fail-closed). Flags ``stunning-root`` and ``class="nav"``
    + brand patterns that nest the brand bar into morph payloads.
    """
    diagnostics: list[str] = []
    teach = (
        "The brand bar belongs on Document / build(wrap=brand_wrap(document, brand=...)), "
        "not in render(). Morph payloads stay fragments."
    )
    for raw in paths:
        p = Path(raw)
        if not p.exists() or not _is_routes_file(p):
            continue
        sp = _norm(p)
        if any(token in sp for token in _RENDER_CHROME_SKIP):
            continue
        try:
            src = p.read_text(encoding="utf-8")
        except Exception:
            continue
        for chunk in _render_chunks(src):
            hits: list[str] = []
            if _STUNNING_ROOT in chunk:
                hits.append(_STUNNING_ROOT)
            nav = any(token in chunk for token in _NAV_CLASS)
            brand = any(token in chunk for token in _BRAND_MARKS)
            if nav and brand:
                hits.append('class="nav" brand')
            elif nav:
                hits.append('class="nav"')
            if not hits:
                continue
            diagnostics.append(
                f"residual in {p}: render() contains the brand bar ({', '.join(hits)}). {teach}"
            )
    return diagnostics


def _call_name(node: ast.expr) -> str:
    """The name in ``name``, ``name(...)`` and ``module.name(...)``, else ""."""
    node = node.func if isinstance(node, ast.Call) else node
    return getattr(node, "attr", getattr(node, "id", ""))


def components_dir() -> Path | None:
    """The folder of the installed ux-components, or None. Runs nothing of it."""
    spec = find_spec("ux_components")
    return Path(spec.origin).parent if spec and spec.origin else None


def imports_components(root: str | Path) -> bool:
    """Does a file of the app import ux_components, in any form and at any depth?"""
    for path in _walk_py(Path(root)):
        try:
            tree = ast.parse(path.read_bytes())
        except Exception:
            continue  # scan_isolation says so
        for node in ast.walk(tree):
            names = [a.name for a in node.names] if isinstance(node, ast.Import) else []
            if isinstance(node, ast.ImportFrom) and not node.level:
                names = [node.module or ""]
            if any(name.split(".")[0] == "ux_components" for name in names):
                return True
    return False


def _methods(cls: ast.ClassDef) -> list[ast.FunctionDef | ast.AsyncFunctionDef]:
    """What paints: every method that is no action."""
    methods = [item for item in cls.body if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef))]
    return [item for item in methods if "action" not in map(_call_name, item.decorator_list)]


def _states(cls: ast.ClassDef) -> set[str]:
    return {
        target.id
        for item in cls.body
        if isinstance(item, (ast.Assign, ast.AnnAssign)) and _call_name(item.value or item) in ("MorphState", "RefState")
        for target in (item.targets if isinstance(item, ast.Assign) else [item.target])
        if isinstance(target, ast.Name)
    }


def _shown_sometimes(cls: ast.ClassDef, states: set[str]) -> set[ast.AST]:
    """What the methods of *cls* do only for some values of its *states*."""
    found: set[ast.AST] = set()
    for method in _methods(cls):
        names: set[str] = set()  # local names that hold a state

        def asks(node: ast.AST) -> bool:
            return any(
                (isinstance(n, ast.Attribute) and _call_name(n.value) == "self" and n.attr in states)
                or (isinstance(n, ast.Name) and n.id in names)
                for n in ast.walk(node)
            )

        inside = list(ast.walk(method))
        returns = sorted(n.lineno for n in inside if isinstance(n, ast.Return))
        some: set[ast.AST] = set()
        after = float("inf")  # the first early return under a condition ends on this line
        for node in inside:
            if isinstance(node, ast.Assign) and asks(node.value):
                names.update(target.id for target in node.targets if isinstance(target, ast.Name))
            elif isinstance(node, ast.IfExp) and asks(node.test):
                some.update((node.body, node.orelse))
            elif isinstance(node, ast.BoolOp) and asks(node.values[0]):
                some.update(node.values[1:])
            elif isinstance(node, ast.If) and asks(node.test):
                some.update((*node.body, *node.orelse))
                end = node.end_lineno or 0
                if bisect_right(returns, end) > bisect_left(returns, node.lineno):
                    after = min(after, end)
        todo: list[tuple[ast.AST, bool]] = [(method, False)]
        while todo:  # one walk for all conditions
            node, sometimes = todo.pop()
            sometimes = sometimes or node in some or getattr(node, "lineno", 0) > after
            if sometimes:
                found.add(node)
            todo.extend((child, sometimes) for child in ast.iter_child_nodes(node))
    return found


def scan_shared_content(paths: Iterable[str | Path]) -> list[str]:
    """Teach: a component belongs into one panel.

    A panel is a component that shows something only in some of its states. While one is
    closed, the page works, so nobody sees the mistake. Two that are always shown need no
    warning: the page stops at the first look.

    Read from the source, in ``render()``, in any other method such as ``content()``, and in
    the inputs of a component (also in a function of that file). A component without an ``id=``
    is its class name. Not seen: a name that two files define, a component from a variable or
    from another file's function, an imported one while
    ux-components is not installed, and a panel that hides by other means than its state.
    """
    kit = components_dir()
    trees: dict[Path, tuple[Path, ast.Module, dict[str, str]]] = {}
    classes: dict[str, dict[Path, ast.ClassDef]] = {}
    bases: dict[str, set[str]] = {}
    todo_files = list(map(Path, paths))
    for raw in todo_files:  # grows by the kit's own files that the app imports
        try:
            tree = ast.parse(raw.read_text(encoding="utf-8"))
        except Exception:
            continue  # scan_isolation has said so
        real: dict[str, str] = {}  # what this file calls it -> its class name
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                real.update({a.asname or a.name: a.name for a in node.names})
                if kit and (node.module or "").split(".")[0] == "ux_components":
                    theirs = (kit / f"{a.name.lower()}.py" for a in node.names)
                    todo_files.extend(f for f in theirs if f not in todo_files)
        trees[raw.resolve()] = (raw, tree, real)
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef):
                classes.setdefault(node.name, {})[raw.resolve()] = node
                bases.setdefault(node.name, set()).update(real.get(n, n) for n in map(_call_name, node.bases))

    @cache
    def family(name: str) -> frozenset[str]:
        found, todo = set(), [name]
        while todo:
            if (one := todo.pop()) not in found:
                found.add(one)
                todo.extend(bases.get(one, ()))
        return frozenset(found)

    def nodes(name: str) -> list[ast.ClassDef]:
        return [cls for one in family(name) for cls in classes.get(one, {}).values()]

    def unknown(name: str) -> bool:
        return any(one not in classes and one != "Component" for one in family(name))

    def is_component(name: str) -> bool:
        return ("Component" in family(name) or unknown(name)) if name in classes else name[:1].isupper()

    @cache
    def states(name: str) -> frozenset[str]:
        return frozenset(state for cls in nodes(name) for state in _states(cls))

    @cache
    def is_panel(name: str) -> bool:
        """What it shows depends on its state, or nobody can know."""
        return unknown(name) or any(
            isinstance(n, ast.Call) for cls in nodes(name) for n in _shown_sometimes(cls, set(states(name)))
        )

    @cache
    def is_shared(name: str) -> bool:
        """It has state or actions, so its id may stand on a page once."""
        return all(len(classes.get(one, ())) < 2 for one in family(name)) and any(
            _states(cls) or len(_methods(cls)) < sum(isinstance(i, (ast.FunctionDef, ast.AsyncFunctionDef)) for i in cls.body)
            for cls in nodes(name)
        )

    held: dict[str, dict[str, tuple[Path, bool]]] = {}  # component -> who shows it, where, only sometimes?
    for raw, tree, real in trees.values():
        functions = {f.name: f for f in tree.body if isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef))}

        # Node, who shows it, only sometimes?, what its class shows sometimes, and the functions that
        # an input may name here: None in such a function, because it is followed one step only.
        todo: list[tuple[ast.AST, str, bool, set[ast.AST], dict[str, Any] | None]] = [(tree, "", False, set(), {})]
        while todo:
            node, holder, closed, some, follow = todo.pop()
            for child in ast.iter_child_nodes(node):
                now, shut, inputs = holder, closed or child in some, follow
                if isinstance(child, ast.ClassDef):
                    if is_component(child.name):
                        hidden = _shown_sometimes(child, set(states(child.name)))
                        for method in _methods(child):
                            shut = method.name != "render" and is_panel(child.name)
                            todo.append((method, child.name, shut, hidden, {}))
                    continue
                if isinstance(child, ast.Call) and is_component(name := real.get(_call_name(child), _call_name(child))):
                    given = {k.arg: k.value for k in child.keywords}
                    if holder and not given.keys() & {"id", None} and is_shared(name):
                        _, before = held.setdefault(name, {}).get(holder, (raw, False))
                        held[name][holder] = (raw, before or shut)
                    now = f"{name}(id={given['id'].value!r})" if isinstance(given.get("id"), ast.Constant) else name
                    shut, inputs = shut or is_panel(name), None if follow is None else functions
                elif follow and isinstance(child, ast.Name) and child.id in follow:
                    todo.append((follow[child.id], now, shut, some, None))
                todo.append((child, now, shut, some, inputs))
    return [
        f"residual in {', '.join(sorted({str(p) for p, _ in panels.values()}))}: {' and '.join(sorted(panels))} hold the "
        f"same component, {name}. A page that shows both at once stops with an error. Keep it in one of them, or give the "
        f"second one a class and an id of its own: class Second{name}({name}): id = 'second_{name.lower()}'. "
        "It is fine when they are never on one page."
        for name, panels in sorted(held.items())
        if len(panels) > 1 and any(sometimes for _, sometimes in panels.values())
    ]


_FASTAPI_RESERVED_PATHS = frozenset({"/docs", "/redoc", "/openapi.json"})
_FASTAPI_DOCS_TEACH = (
    "FastAPI reserves /docs, /redoc, and /openapi.json for Swagger when "
    "build(openapi=True). Prefer a product path such as /about, or keep "
    "openapi off (the default)."
)


def scan_fastapi_docs_collision(
    paths: Iterable[str | Path],
    *,
    route_paths: Iterable[str] | None = None,
) -> list[str]:
    """Residual: surface URL collides with FastAPI OpenAPI defaults.

    Product hosts disable Swagger by default so ``routes/docs.py`` can own
    GET ``/docs``. The warn still teaches the collision and recommends
    ``/about`` when OpenAPI is opted in.
    """
    from ux_compose.routing.core import http_path

    found: set[str] = set()
    for raw in paths or []:
        p = Path(raw)
        if not p.exists() or not _is_routes_file(p):
            continue
        sp = _norm(p)
        if any(token in sp for token in _RENDER_CHROME_SKIP):
            continue
        parts = Path(sp).parts
        try:
            idx = parts.index("routes")
        except ValueError:
            continue
        segs = list(parts[idx + 1 :])
        if not segs:
            continue
        segs[-1] = Path(segs[-1]).stem
        url = http_path(*segs)
        if url in _FASTAPI_RESERVED_PATHS:
            found.add(url)
    for raw_path in route_paths or []:
        url = str(raw_path)
        if url in _FASTAPI_RESERVED_PATHS:
            found.add(url)
    return [
        f"residual: surface path {url} collides with FastAPI OpenAPI. {_FASTAPI_DOCS_TEACH}"
        for url in sorted(found)
    ]


def scan_store_precedence() -> list[str]:
    """Fail-loud when both store envs are set.

    Channel prefers ``REDIS_URL`` and ignores ``UXCOMPOSE_STATE_STORE``.
    Exporting both is a lie (sqlite looks like the session; it is not).
    """
    file_path = (os.environ.get("UXCOMPOSE_STATE_STORE") or "").strip()
    redis = (os.environ.get("REDIS_URL") or "").strip()
    if not file_path or not redis:
        return []
    return [
        "Store precedence violation: both UXCOMPOSE_STATE_STORE and REDIS_URL "
        "are set; Channel prefers Redis and ignores the sqlite path. Unset one."
    ]


def secret_readiness(env: Mapping[str, str] | None = None) -> str | None:
    """One line when Channel attach would refuse the secret config, else None.

    The rule is ux-behavior's ``attach_secret_problem``, the check ``attach()``
    itself runs (length from ux-channel). Nothing is decided here.
    """
    from ux_behavior.wire import attach_secret_problem

    problem = attach_secret_problem(env)
    return f"Channel secret refused: {problem}" if problem else None


def stdlib_shadows(root: str | Path) -> str | None:
    """One line naming every top-level app module that shadows a stdlib module, else None.

    The app root is first on ``sys.path`` (uvicorn ``--app-dir``), so a root
    ``secrets.py`` is the ``secrets`` every library in the process imports:
    ux-dom's CSP nonce got it and the library JS returned 404 (#131). Moving
    the root behind the stdlib would break the app's own import instead, so
    the name is the error. A module is any file ending in an
    ``importlib.machinery.all_suffixes()`` suffix (sourceless ``.pyc`` and
    extensions too); a package needs ``__init__.py``: a directory without one
    is a namespace portion, which never beats stdlib.
    """
    suffixes = sorted(importlib.machinery.all_suffixes(), key=len, reverse=True)
    shown = []
    for path in sorted(Path(root).iterdir()):
        suffix = next((s for s in suffixes if path.name.endswith(s)), None)
        if suffix and path.is_file():
            name, label = path.name[: -len(suffix)], path.name
        elif (path / "__init__.py").is_file():
            name, label = path.name, f"{path.name}/"
        else:
            continue
        if name in sys.stdlib_module_names:
            shown.append((label, name))
    if not shown:
        return None
    labels = ", ".join(f"`{label}`" for label, _ in shown)
    names = ", ".join(f"`{name}`" for _, name in shown)
    if len(shown) == 1:
        return f"app module {labels} shadows the Python standard library module {names}; rename it"
    return f"app modules {labels} shadow the Python standard library modules {names}; rename them"


def _app_root(path: str | Path) -> Path:
    """The directory on ``sys.path`` when ``path``'s modules run.

    The nearest directory holding ``app.py`` (serve and build put it first
    on ``sys.path``); without one, the first directory above ``path`` that is
    not a regular package. ``doctor routes`` checks the app root's names:
    ``routes/email.py`` is ``routes.email`` and shadows nothing.
    """
    path = Path(path).resolve()
    for parent in (path, *path.parents):
        if (parent / "app.py").is_file():
            return parent
    while (path / "__init__.py").is_file() and path.parent != path:
        path = path.parent
    return path


def is_hard(diagnostic: str) -> bool:
    """A ``doctor`` diagnostic that fails the run (the rest are teaching)."""
    low = diagnostic.lower()
    return any(
        key in low
        for key in ("violation", "dual-document risk", "incomplete stack", "the python standard library")
    )


def _row(mark: str, name: str, detail: str) -> str:
    return f"[{mark:4}] {name}: {detail}"


def _lines(path: Path) -> list[str]:
    if not path.is_file():
        return []
    return [ln.strip() for ln in path.read_text(encoding="utf-8").splitlines()]


def port_problem(host: str, port: int) -> str | None:
    """Why uvicorn cannot bind here. SO_REUSEADDR as in uvicorn, so TIME_WAIT does not count.

    Windows: SO_EXCLUSIVEADDRUSE, since SO_REUSEADDR there binds over a live listener.
    macOS binds 0.0.0.0 beside a 127.0.0.1 listener, which then answers localhost: probe both.
    A host name without an IPv4 address raises ``socket.gaierror``.
    """
    for addr in (host, "127.0.0.1") if host == "0.0.0.0" else (host,):
        with socket.socket(socket.AF_INET6 if ":" in addr else socket.AF_INET, socket.SOCK_STREAM) as s:
            s.setsockopt(socket.SOL_SOCKET, getattr(socket, "SO_EXCLUSIVEADDRUSE", socket.SO_REUSEADDR), 1)
            try:
                s.bind((addr, port))
            except socket.gaierror:
                raise
            except OSError as exc:
                if exc.errno == errno.EADDRINUSE:
                    return f"in use on {addr}:{port}"
                if addr == host:  # macOS lets a user bind 0.0.0.0:80 but not 127.0.0.1:80
                    return f"not free: cannot bind {addr}:{port} ({exc.strerror})"
    return None


def _port_row(host: str, port: int) -> str:
    try:
        problem = port_problem(host, port)
    except socket.gaierror:
        problem = f"cannot resolve host {host}"
    if problem is None:
        return _row("OK", f"port:{port}", f"free on {host}:{port}")
    return _row("WARN", f"port:{port}", problem.removeprefix("not free: "))


def _docker_regex(pattern: str) -> re.Pattern[str]:
    """moby/patternmatcher: ``**`` spans directories; ``*``/``?`` stay in one."""
    out, i = "", 0
    while i < len(pattern):
        c = pattern[i]
        if pattern.startswith("**", i):
            i += 2
            if pattern.startswith("/", i):
                i += 1
            out += ".*" if i == len(pattern) else "(.*/)?"
            continue
        if c == "*":
            out += "[^/]*"
        elif c == "?":
            out += "[^/]"
        elif c == "\\" and i + 1 < len(pattern):
            i += 1
            if pattern[i].isalnum():
                # Docker hands "\\d" etc. to Go regexp: a class or a syntax error.
                raise ValueError(pattern)
            out += re.escape(pattern[i])
        elif c == "[" and "]" in pattern[i + 1 :]:
            end = pattern.index("]", i + 1)
            out += "[" + pattern[i + 1 : end] + "]"
            i = end
        else:
            out += re.escape(c)
        i += 1
    return re.compile(out)


def _dockerignored(dockerignore: Path, path: str) -> bool:
    """Docker's ``.dockerignore`` reading: last matching line wins, ``!`` re-includes."""
    if not dockerignore.is_file():
        return False
    ignored = False
    for raw in dockerignore.read_text(encoding="utf-8").splitlines():
        if raw.startswith("#"):
            continue
        pattern = raw.strip()
        if not pattern:
            continue
        include = pattern.startswith("!")
        if include:
            pattern = pattern[1:].strip()
        pattern = posixpath.normpath(pattern).lstrip("/") or "/"
        parts = path.split("/")
        parents = ("/".join(parts[:n]) for n in range(len(parts), 0, -1))
        if any(_docker_regex(pattern).fullmatch(p) for p in parents):
            ignored = not include
    return ignored


def _dotenv_row(root: Path) -> str:
    if not (root / ".env").exists():
        return _row("OK", ".env", "absent")
    if (root / "Dockerfile").is_file():
        try:
            ignored = _dockerignored(root / ".dockerignore", ".env")
        except ValueError as exc:
            return _row(
                "FAIL",
                ".env",
                f"present; .dockerignore pattern {str(exc)!r} cannot be checked "
                "(backslash before a letter or digit)",
            )
        if not ignored:
            return _row("FAIL", ".env", "present and not in .dockerignore — docker build would copy it")
    return _row("WARN", ".env", "present — do not ship; set secrets on the host")


def scan_product_readiness(
    root: str | Path,
    *,
    env: Mapping[str, str] | None = None,
    port: int | None = None,
    host: str = "0.0.0.0",
) -> list[str]:
    """``doctor --prod`` rows: ``[OK  |WARN|FAIL] name: detail``.

    Static: reads files under ``root`` and ``env``; never imports the app.
    Separate from the ``scan_*`` laws, which stay the same with or without it.
    """
    from ux_behavior.wire import debug_requests_dev

    from ux_compose.scaffold import scan_requirements

    root = Path(root)
    source = os.environ if env is None else env
    if not (root / "app.py").is_file():
        return [
            _row(
                "FAIL",
                "product",
                f"no app.py in {root.resolve()} — run uxcompose create-app, or pass the app root",
            )
        ]
    rows = [_row("OK", "product", "app.py")]
    if shadow := stdlib_shadows(root):
        rows.append(_row("FAIL", "stdlib", shadow))
    for module in ("uvicorn", "fastapi"):
        if find_spec(module) is None:
            rows.append(
                _row(
                    "FAIL",
                    f"dep:{module}",
                    f"not importable in {sys.executable} — pip install -r requirements.txt",
                )
            )
        else:
            rows.append(_row("OK", f"dep:{module}", "importable"))
    req = root / "requirements.txt"
    if not req.is_file():
        rows.append(_row("FAIL", "requirements", "requirements.txt missing — deploys install from it"))
    elif (scan := scan_requirements(req)).problem:
        rows.append(_row("FAIL", "requirements", scan.problem))
    elif scan.unchecked:
        rows.append(_row("WARN", "requirements", "not checked: " + "; ".join(scan.unchecked)))
    else:
        rows.append(_row("OK", "requirements", "one line per distribution; brings ux-compose"))
    if refused := secret_readiness(source):
        rows.append(_row("FAIL", "secret", f"{refused} — set UX_CHANNEL_SECRET on the host"))
    else:
        rows.append(_row("OK", "secret", "Channel attach can boot"))
    if debug_requests_dev(source):
        name = "UX_CHANNEL_ENV" if source.get("UX_CHANNEL_ENV") else "DEBUG"
        rows.append(
            _row("FAIL", "DEBUG", f"{name}={source.get(name)!r} is dev mode — unset it for prod")
        )
    else:
        rows.append(_row("OK", "DEBUG", "prod mode"))
    rows.append(_dotenv_row(root))
    render = root / "render.yaml"
    if render.is_file():
        if "UX_CHANNEL_SECRET" in render.read_text(encoding="utf-8"):
            rows.append(_row("OK", "deploy:render", "render.yaml declares UX_CHANNEL_SECRET"))
        else:
            rows.append(_row("FAIL", "deploy:render", "render.yaml does not declare UX_CHANNEL_SECRET"))
    for unit in sorted((root / "deploy").glob("*.service")):
        rel = unit.relative_to(root).as_posix()
        ok = any(
            ln.startswith(("EnvironmentFile=", "Environment=UX_CHANNEL_SECRET="))
            for ln in _lines(unit)
        )
        if ok:
            detail = f"{rel} sets EnvironmentFile or Environment=UX_CHANNEL_SECRET"
        else:
            detail = f"{rel} sets neither EnvironmentFile nor Environment=UX_CHANNEL_SECRET"
        rows.append(_row("OK" if ok else "FAIL", "deploy:vps", detail))
    if port is not None:
        rows.append(_port_row(host, port))
    return rows


def scan_cek_host(app: Any) -> list[str]:
    """Fail-loud when cek=require and Channel is live but the Cap Host does not check its Caps.

    Product modules never import ``ux_channel``. ``_cek is None`` with a live
    Channel is treated as require (swallowed attach must not look healthy).
    """
    if app is None:
        return []
    channel = getattr(app, "_channel", None)
    if channel is None:
        return []
    if getattr(app, "_cek", None) == "off":
        return []
    if channel.registry.uses_cap_host():
        return []
    return [
        "Cap Host identity violation: cek=require, but this Channel checks its Caps without the "
        "Cap Host (cek-runtime). Install cek-host>=0.2.0 and boot ChannelConfig(cek='require')."
    ]


@dataclass
class DoctorResult:
    ok: bool = True
    level_available: int = 0
    diagnostics: List[str] = field(default_factory=list)
    capabilities: dict = field(default_factory=dict)
    teaching: List[str] = field(default_factory=list)
    surfaces: List[str] = field(default_factory=list)
    routes: List[str] = field(default_factory=list)

    def raise_if_failed(self):
        if not self.ok:
            raise IsolationViolation("\n".join(self.diagnostics))


def _detect_capabilities() -> dict:
    from ux_compose.dx.probe import probe
    pr = probe()
    return {
        "ux_dom": pr.has_dom,
        "ux_behavior": pr.has_behavior,
        "ux_motion": pr.has_motion,
        "ux_channel": pr.has_channel,
        "directory_routes": True,
    }


def _stack_diagnostics(caps: dict) -> list[str]:
    """Hard diagnostics when a pinned specialist is missing."""
    labels = (
        ("ux_dom", "ux-dom"),
        ("ux_behavior", "ux-behavior"),
        ("ux_channel", "ux-channel"),
        ("ux_motion", "ux-motion"),
    )
    missing = [label for key, label in labels if not caps.get(key)]
    if not missing:
        return []
    return [
        "incomplete stack: missing "
        + ", ".join(missing)
        + ". ux-compose hard-depends on ux-dom + ux-channel + ux-behavior + ux-motion "
        "(Python ≥3.14). Install the pinned specialists."
    ]


def _teaching_for_level(level: int, caps: dict) -> list[str]:
    lines = []
    stack_ok = all(
        caps.get(key)
        for key in ("ux_dom", "ux_behavior", "ux_channel", "ux_motion")
    )
    if not stack_ok:
        lines.append(
            "Complete install first: pip install -e \".[dev]\" (clone) or "
            "pip install -r requirements.txt (create-app). Python ≥3.14. "
            "That pulls ux-dom, ux-channel, ux-behavior, and ux-motion. "
            "Levels are additive after the stack is present — not an unlock ladder."
        )
    else:
        lines.append(
            f"Full stack present (L{level}). Levels are additive: "
            "Level 1 page units stay correct at L2/L3."
        )
    if caps.get("directory_routes"):
        lines.append(
            "Product path: uxcompose create-app + serve dev + build() "
            "(routes/ + stem match via DirectoryRoutes). "
            "App.mount is the page-unit scan step, not a second product."
        )
    lines.append((
            "One catalog: the package ux-components. Import a component, or "
            "uxcompose add copies it into components/ for the app to own."
        ))
    try:
        from ux_compose.attach_notes import format_report
        lines.extend(format_report())
    except Exception:
        pass
    return lines


def doctor(
    paths: Optional[Iterable[str | Path]] = None,
    *,
    fail: bool = True,
    bundle: Any = None,
    app: Any = None,
) -> DoctorResult:
    caps = _detect_capabilities()
    if caps.get("ux_motion"):
        level = 3
    elif caps.get("ux_channel"):
        level = 2
    elif caps.get("ux_behavior"):
        level = 1
    else:
        level = 0
    diagnostics: list[str] = []
    diagnostics.extend(_stack_diagnostics(caps))
    expanded: list[Path] = []
    roots: list[Path] = []
    if paths:
        for p in paths:
            pp = Path(p)
            if pp.is_dir():
                if (root := _app_root(pp)) not in roots:
                    roots.append(root)
                    if shadow := stdlib_shadows(root):
                        diagnostics.append(shadow)
                expanded.extend(_walk_py(pp, diagnostics))
            elif pp.suffix == ".py":
                expanded.append(pp)
        diagnostics.extend(scan_isolation(expanded))
        diagnostics.extend(scan_store_clone(expanded))
        diagnostics.extend(scan_dual_document(expanded))
        diagnostics.extend(scan_render_chrome(expanded))
        diagnostics.extend(scan_shared_content(expanded))
    teaching = _teaching_for_level(level, caps)
    surface_ids: list[str] = []
    route_paths: list[str] = []
    if bundle is not None:
        surfaces_map = getattr(bundle, "surfaces", None) or {}
        if isinstance(surfaces_map, dict):
            surface_ids = sorted(str(k) for k in surfaces_map.keys())
        table = getattr(bundle, "route_table", None) or []
        if isinstance(table, list):
            for rec in table:
                if isinstance(rec, dict) and rec.get("path"):
                    route_paths.append(str(rec["path"]))
        for e in getattr(bundle, "errors", None) or []:
            diagnostics.append(f"surface bundle: {e}")
        if not getattr(bundle, "sealed", True):
            diagnostics.append("surface bundle is not sealed — mount may be incomplete")
    diagnostics.extend(scan_fastapi_docs_collision(expanded, route_paths=route_paths))
    if app is None and bundle is not None:
        app = getattr(bundle, "compose_app", None) or getattr(bundle, "app", None)
    diagnostics.extend(scan_store_precedence())
    diagnostics.extend(scan_cek_host(app))
    hard = [d for d in diagnostics if is_hard(d)]
    result = DoctorResult(
        ok=len(hard) == 0,
        level_available=level,
        diagnostics=diagnostics,
        capabilities=caps,
        teaching=teaching,
        surfaces=surface_ids,
        routes=route_paths,
    )
    if fail and not result.ok:
        result.raise_if_failed()
    return result


def main(argv: Optional[List[str]] = None) -> int:
    import argparse
    parser = argparse.ArgumentParser(description="ux-compose doctor")
    parser.add_argument("paths", nargs="*")
    parser.add_argument("--no-fail", action="store_true")
    parser.add_argument(
        "--prod", action="store_true", help="also check product readiness (first path is the app root)"
    )
    parser.add_argument("--port", type=int, help="with --prod: warn when HOST:PORT cannot be bound")
    parser.add_argument("--host", help="with --port: the address the app binds (default 0.0.0.0)")
    args = parser.parse_args(argv)
    if args.port is not None and not args.prod:
        parser.error("--port needs --prod")
    if args.host is not None and args.port is None:
        parser.error("--host needs --port")
    res = doctor(args.paths or ["."], fail=False)
    print("ux-compose doctor — protective coach")
    print(f"  Progressive level available: L{res.level_available}")
    failed = False
    if res.diagnostics:
        failed = any(is_hard(d) for d in res.diagnostics)
        for d in res.diagnostics:
            print(f"    - {d}")
    else:
        print("  Isolation: OK — product autonomy and additive levels on a complete install.")
    if args.prod:
        rows = scan_product_readiness(
            (args.paths or ["."])[0], port=args.port, host=args.host or "0.0.0.0"
        )
        print("  Product readiness:")
        for row in rows:
            print(f"  {row}")
        failed = failed or any(row.startswith("[FAIL]") for row in rows)
    return 0 if args.no_fail or not failed else 1


if __name__ == "__main__":
    raise SystemExit(main())
