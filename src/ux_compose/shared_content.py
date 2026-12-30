"""What ``uxcompose doctor`` says about one component in two panels. Read from the source; runs nothing of the app."""
from __future__ import annotations

import ast
from collections import defaultdict
from collections.abc import Iterable, Iterator
from functools import cache
from pathlib import Path
from typing import NamedTuple

_Method = ast.FunctionDef | ast.AsyncFunctionDef


def _name(node: ast.AST | None) -> str:
    """The name in ``name``, ``name(...)`` and ``module.name(...)``, else ""."""
    node = node.func if isinstance(node, ast.Call) else node
    return getattr(node, "attr", getattr(node, "id", ""))


def _of_self(node: ast.AST) -> str:
    """``x`` in ``self.x``, else ""."""
    return node.attr if isinstance(node, ast.Attribute) and _name(node.value) == "self" else ""


def _methods(cls: ast.ClassDef) -> Iterator[_Method]:
    return (item for item in cls.body if isinstance(item, _Method))


def _is_action(method: _Method) -> bool:
    return "action" in map(_name, method.decorator_list)


def _states(cls: ast.ClassDef) -> set[str]:
    found = set()
    for item in cls.body:
        if isinstance(item, (ast.Assign, ast.AnnAssign)) and _name(item.value) in ("MorphState", "RefState"):
            found.update(map(_name, item.targets if isinstance(item, ast.Assign) else [item.target]))
    return found


def _shown_sometimes(method: _Method, states: set[str]) -> set[ast.AST]:
    """What *method* reaches only for some values of the *states*."""
    names: set[str] = set()  # local names that hold a state

    def asks(node: ast.AST) -> bool:
        return any(_of_self(n) in states or (isinstance(n, ast.Name) and n.id in names) for n in ast.walk(node))

    found: set[ast.AST] = set()
    todo: list[ast.AST] = []
    for node in ast.walk(method):
        if isinstance(node, ast.Assign) and asks(node.value):
            names.update(map(_name, node.targets))
        elif isinstance(node, ast.If) and asks(node.test):
            todo += [*node.body, *node.orelse]
        elif isinstance(node, ast.IfExp) and asks(node.test):
            todo += [node.body, node.orelse]
        elif isinstance(node, ast.BoolOp) and asks(node.values[0]):
            todo += node.values[1:]
    while todo:
        if (node := todo.pop()) not in found:
            found.add(node)
            todo.extend(ast.iter_child_nodes(node))
    return found


class _Hidden(NamedTuple):
    """What a component shows only in some of its states."""

    parts: set[ast.AST]
    names: set[str]  # x of each self.x, a method or an input, that only such a part reaches


class _Classes:
    """The classes of all files, by name."""

    def __init__(self) -> None:
        self.files: dict[str, dict[Path, ast.ClassDef]] = defaultdict(dict)
        self.bases: dict[str, list[str]] = defaultdict(list)
        self.hidden = cache(self._hidden)

    def family(self, name: str) -> list[str]:
        """The class, then its bases."""
        found = [name]
        for one in found:
            found.extend(base for base in self.bases.get(one, ()) if base not in found)
        return found

    def nodes(self, name: str) -> list[ast.ClassDef]:
        return [cls for one in self.family(name) for cls in self.files.get(one, {}).values()]

    def has_unknown_base(self, name: str) -> bool:
        return any(one not in self.files and one != "Component" for one in self.family(name))

    def is_component(self, name: str) -> bool:
        return name in self.files and ("Component" in self.family(name) or self.has_unknown_base(name))

    def is_shared(self, name: str) -> bool:
        """It has state or actions, so its id stands on a page once. Two classes with that name: nobody can tell."""
        return all(len(self.files.get(one, ())) < 2 for one in self.family(name)) and any(
            _states(cls) or any(map(_is_action, _methods(cls))) for cls in self.nodes(name)
        )

    def inputs(self, name: str) -> list[str]:
        """The names of what the constructor takes by position."""
        constructors = (m for cls in self.nodes(name) for m in _methods(cls) if m.name == "__init__")
        return [arg.arg for m in constructors for arg in m.args.args[1:]]

    def _hidden(self, name: str) -> _Hidden:
        states = {state for cls in self.nodes(name) for state in _states(cls)}
        methods = [m for cls in self.nodes(name) for m in _methods(cls) if not _is_action(m)]
        parts = {node for m in methods for node in _shown_sometimes(m, states)}
        always = {_of_self(n) for m in methods if m.name == "render" for n in ast.walk(m) if n not in parts}
        names = {"content"} if self.has_unknown_base(name) else set()
        todo = list(parts)
        while todo:
            if (one := _of_self(todo.pop())) and one not in names | always:
                names.add(one)
                todo.extend(n for m in methods if m.name == one for n in ast.walk(m))
        return _Hidden(parts, names)


class _Step(NamedTuple):
    node: ast.AST
    holder: str  # who shows it
    sometimes: bool


def _places(tree: ast.Module, real: dict[str, str], classes: _Classes) -> Iterator[tuple[str, str, bool]]:
    """Each component that *tree* shows: its name, who holds it, and whether that one shows it only sometimes."""
    parts: set[ast.AST] = set()
    todo = [_Step(node, "", False) for node in tree.body if not isinstance(node, ast.ClassDef)]
    for cls in ast.walk(tree):
        if isinstance(cls, ast.ClassDef) and classes.is_component(cls.name):
            hidden = classes.hidden(cls.name)
            parts |= hidden.parts
            todo += [_Step(m, cls.name, m.name in hidden.names) for m in _methods(cls) if not _is_action(m)]
    while todo:
        node, holder, sometimes = todo.pop()
        sometimes = sometimes or node in parts
        name = real.get(_name(node), _name(node)) if isinstance(node, ast.Call) else ""
        if not classes.is_component(name):
            todo += [_Step(n, holder, sometimes) for n in ast.iter_child_nodes(node) if not isinstance(n, ast.ClassDef)]
            continue
        given = {k.arg: k.value for k in node.keywords}
        if holder and not given.keys() & {"id", None} and classes.is_shared(name):
            yield name, holder, sometimes
        label = f"{name}(id={given['id'].value!r})" if isinstance(given.get("id"), ast.Constant) else name
        inputs = [*zip(classes.inputs(name), node.args), *given.items()]
        todo += [_Step(value, label, sometimes or key in classes.hidden(name).names) for key, value in inputs]


def _on_one_page(places: dict[tuple[str, Path], bool]) -> set[tuple[str, Path]]:
    """The places that one page may show at once, with a panel among them. In doubt, none."""
    found: set[tuple[str, Path]] = set()
    panels = {place for place, sometimes in places.items() if sometimes}
    anywhere = {place for place in panels if "routes" not in place[1].parts}
    for page in {file for _, file in places}:
        here = {place for place in places if place[1] == page}
        # Two panels, or, in a file of routes/, a panel and what the page always shows.
        for group in ((here & panels) | anywhere, here if "routes" in page.parts else set()):
            if group & panels and len({holder for holder, _ in group}) > 1:
                found |= group
    return found


def scan_shared_content(paths: Iterable[str | Path]) -> list[str]:
    """Teach: a component belongs into one panel.

    A panel is a component that shows something only in some of its states. While it is
    closed the page works, so nobody sees the mistake. The component may come from
    ``render()``, from a method such as ``content()``, or from an input: ``Dialog(body=Login())``.

    In doubt it says nothing: two files of ``routes/`` are two pages, and a component without
    an ``id=`` is its class name. Not seen: a name that two files define, a component from a
    variable or a function, what comes after an early return, an input that the class keeps
    under another name, and an imported component while ux-components is not installed.
    """
    from ux_compose.doctor import components_dir  # it imports this file

    kit = components_dir()
    classes = _Classes()
    app = [Path(path) for path in paths]
    files = list(app)
    sources: dict[Path, tuple[ast.Module, dict[str, str]]] = {}
    for file in files:  # grows by the kit's own files that the app imports
        try:
            tree = ast.parse(file.read_text(encoding="utf-8"))
        except Exception:
            continue  # scan_isolation has said so
        real: dict[str, str] = {}  # what this file calls it -> its class name
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                real.update({a.asname or a.name: a.name for a in node.names})
                if kit and (node.module or "").split(".")[0] == "ux_components":
                    theirs = (kit / f"{a.name.lower()}.py" for a in node.names)
                    files.extend(f for f in theirs if f not in files)
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef):
                classes.files[node.name][file.resolve()] = node
                classes.bases[node.name] += [real.get(n, n) for n in map(_name, node.bases)]
        sources[file] = tree, real

    shown: dict[str, dict[tuple[str, Path], bool]] = defaultdict(dict)
    for file in app:
        for name, holder, sometimes in _places(*sources[file], classes) if file in sources else ():
            place = holder, file
            shown[name][place] = sometimes and place not in shown[name]  # twice in one class: one way or the other
    return [
        f"residual in {', '.join(sorted({str(file) for _, file in found}))}: "
        f"{' and '.join(sorted({holder for holder, _ in found}))} hold the same component, {name}. "
        "A page that shows both at once stops with an error. Keep it in one of them, or give the second one a class "
        f"and an id of its own: class Second{name}({name}): id = 'second_{name.lower()}'. "
        "It is fine when they are never on one page."
        for name, places in sorted(shown.items())
        if (found := _on_one_page(places))
    ]
