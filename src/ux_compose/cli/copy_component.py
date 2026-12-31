"""Copy a component's source into an app's components/ folder (shadcn-style ownable copy).

Mirrors ``ux_dom.ui.copy``: the library holds the source of truth; ``add``
drops an editable copy into the product tree. Isolation Law: this module
never imports ux_channel.
"""

from __future__ import annotations

import re
from importlib import import_module
from pathlib import Path
from typing import Optional

from ux_compose.dom import HAS_DOM, require_dom
from ux_compose.tailwind import discover_css_io


class KitCopyError(RuntimeError):
    pass


# ``ux_components.X`` imports become siblings.
_KIT_MODULE_IMPORT = re.compile(r"from ux_components\.([a-zA-Z0-9_]+) import")
_IMPORT_REWRITES = [
    (_KIT_MODULE_IMPORT, r"from .\1 import"),
    (re.compile(r"from ux_components import"), "from . import"),
]
# Widget helpers live in ``ux_compose.arrange``. Copies keep that library import.


def kit_catalog():
    """The installed kit's list. ux-compose does not depend on the kit, and downloads nothing."""
    try:
        return import_module("ux_components.catalog")
    except ModuleNotFoundError as exc:
        if exc.name != "ux_components":
            raise
        # The page, not a command: the kit's README has the line with its commit.
        raise KitCopyError(
            "The components are a package of their own, ux-components, and it is not installed. "
            "How to install it: https://github.com/bitplorer/ux-components"
        ) from None


def find_app_root(start: Optional[Path] = None) -> Path:
    """Walk up from cwd until ``app.py`` + ``routes/`` (create-app layout)."""
    cur = (start or Path.cwd()).resolve()
    for p in [cur, *cur.parents]:
        if (p / "app.py").is_file() and (p / "routes").is_dir():
            return p
        nested = p / "app"
        if (nested / "app.py").is_file() and (nested / "routes").is_dir():
            return nested
        if p == p.parent:
            break
    raise KitCopyError(
        "not inside a ux-compose app (expected app.py + routes/). "
        "Run from a tree created by uxcompose create-app."
    )


def _rewrite(text: str) -> str:
    for pat, repl in _IMPORT_REWRITES:
        text = pat.sub(repl, text)
    return text


def _sibling_stems(text: str) -> tuple[str, ...]:
    """Kit modules whose imports ``_rewrite`` turns into ``from .<stem>``."""
    seen: set[str] = set()
    stems: list[str] = []
    for match in _KIT_MODULE_IMPORT.finditer(text):
        stem = match.group(1)
        if stem in seen:
            continue
        seen.add(stem)
        stems.append(stem)
    return tuple(stems)


def _apply_ownable_banner(text: str, module: str, stem: str) -> str:
    banner = (
        f'"""Ownable copy of {module} — edit freely.\n\n'
        f"Copied by ``uxcompose add {stem}``. "
        f"Regenerate with ``uxcompose add {stem} --force``.\n"
    )
    if text.startswith('"""'):
        end = text.find('"""', 3)
        if end != -1:
            original = text[3:end].strip()
            rest = text[end + 3 :].lstrip("\n")
            return banner + "\n" + original + '\n"""\n\n' + rest
    return text


def _write_ownable_copy(src: Path, dest: Path, *, module: str, stem: str) -> None:
    dest.write_text(
        _apply_ownable_banner(_rewrite(src.read_text(encoding="utf-8")), module, stem),
        encoding="utf-8",
    )


def _copy_rewritten_siblings(
    text: str,
    *,
    kit_dir: Path,
    dest_dir: Path,
    force: bool,
    seen: set[str],
    written: dict[str, Path | None],
    parent_stem: str,
) -> None:
    """Copy kit modules that rewritten relative imports need (transitive)."""
    for stem in _sibling_stems(text):
        if stem in seen:
            continue
        seen.add(stem)
        src = kit_dir / f"{stem}.py"
        if not src.is_file():
            raise KitCopyError(
                f"rewrote import of ux_components.{stem} but "
                f"{src.name} is not a kit module"
            )
        original = src.read_text(encoding="utf-8")
        dest = dest_dir / f"{stem}.py"
        if not dest.exists() or force:
            _write_ownable_copy(
                src,
                dest,
                module=f"ux_components.{stem}",
                stem=parent_stem,
            )
            written[stem] = dest
        _copy_rewritten_siblings(
            original,
            kit_dir=kit_dir,
            dest_dir=dest_dir,
            force=force,
            seen=seen,
            written=written,
            parent_stem=parent_stem,
        )


def _ensure_pkg(path: Path) -> None:
    init = path / "__init__.py"
    if not init.exists():
        init.write_text(
            '"""App-local components (copied from ux_components — edit freely)."""\n',
            encoding="utf-8",
        )


def _page_unit_source(stem: str, cls: str) -> str:
    """Ownable routes/{stem}.py wrapping the copied card."""
    extra = ""
    if stem == "toast":
        extra = (
            "\n"
            "toast.push seals ``message=`` into the control Cap. Intent POST with\n"
            "``args={}`` is 401 (sealed-args mismatch) under Cap Host require.\n"
            "Replay html-unescaped ``data-channel-args`` with the minted\n"
            "``data-channel-cap``.\n"
        )
    return (
        f'"""GET /{stem} — page unit wrapping the copied {cls} card.\n\n'
        f"Generated by ``uxcompose add {stem} --page``. Edit freely.\n"
        f"{extra}"
        '"""\n'
        "from __future__ import annotations\n\n"
        f"from components.{stem} import {cls} as {cls}Card\n\n\n"
        f"class {cls}({cls}Card):\n"
        f'    id = "{stem}"\n'
    )


def _without_comments(css: str) -> str:
    """Each comment as spaces, so the places stay the same."""
    return re.sub(r"/\*.*?\*/", lambda comment: re.sub(r"[^\n]", " ", comment[0]), css, flags=re.S)


def _read_css(file: Path) -> str:
    try:
        return file.read_text(encoding="utf-8-sig", newline="")
    except UnicodeDecodeError as exc:
        raise KitCopyError(f"{file} is not UTF-8. Save it as UTF-8 in your editor, then run this again") from exc


def unset_names(app_root: Path) -> list[str]:
    """What the installed ``theme.css`` sets and the app's ``theme.css`` and ``input.css`` do not."""
    src = Path(kit_catalog().__file__).with_name("theme.css")
    io = discover_css_io(app_root)
    if io is None or not src.is_file():
        return []

    def names(*files: Path) -> set[str]:
        css = "".join(_without_comments(_read_css(file)) for file in files if file.is_file())
        return set(re.findall(r"(--[\w-]+)\s*:", css))

    return sorted(names(src) - names(io[0], io[0].with_name("theme.css")))


def _copy_theme(kit_dir: Path, app_root: Path) -> Path | None:
    """The colors that the classes name: a file beside ``input.css``, which imports it. An existing one is the app's."""
    src = kit_dir / "theme.css"
    if not src.is_file():
        return None
    io = discover_css_io(app_root)
    if io is None:
        raise KitCopyError(f"no assets/css/input.css in {app_root}, so the component would have no colors")
    input_css = io[0]
    dest = input_css.with_name("theme.css")
    if dest.is_file():
        _read_css(dest)  # raises before anything is written
    text = _read_css(input_css)  # without its byte order mark: an @import before one is invalid
    code = _without_comments(text)
    if not re.search(r"@import\s+[\"'](\./)?theme\.css", code):
        # Right below Tailwind, so whatever the app imports or sets after it wins.
        lines = re.finditer(r"^@import\s+[\"']tailwindcss[^;]*;", code, re.M)
        at = max((line.end() for line in lines), default=0)
        end = "\r\n" if "\r\n" in text else "\n"
        line = f'{end}@import "./theme.css";' if at else f'@import "./theme.css";{end}'
        input_css.write_text(text[:at] + line + text[at:], encoding="utf-8", newline="")
    try:
        with dest.open("x", encoding="utf-8") as out:  # "x" also refuses a link that points nowhere
            # No "default" any more: here the app decides, also over the package's.
            out.write(src.read_text(encoding="utf-8").replace("@theme default", "@theme"))
    except FileExistsError:
        return None
    return dest


def copy_component(
    name: str,
    *,
    root: Optional[Path] = None,
    force: bool = False,
    as_page: bool = False,
) -> dict[str, Path | None]:
    """Copy a kit module into ``components/`` of the current app.

    Markup is Tailwind on the class, and ``uxcompose build`` scans ``**/*.py``. The first copy also
    brings ``theme.css``, the colors that the classes name. ``as_page=True`` also writes ``routes/{stem}.py``.
    """
    catalog = kit_catalog()
    try:
        meta = catalog.resolve(name)
    except KeyError as exc:
        known = ", ".join(sorted({**catalog.CATALOG, **catalog.PORTS}))
        raise KitCopyError(
            f"unknown kit component {name!r}; choose from {known}"
        ) from exc

    app_root = find_app_root(root)
    stem = meta["stem"]
    cls = meta["name"]
    if not HAS_DOM:
        raise KitCopyError(f"{cls} requires ux-dom (Python ≥3.14)")
    require_dom()

    mod = import_module(meta["module"])
    src = Path(mod.__file__).resolve()  # type: ignore[arg-type]

    dest_dir = app_root / "components"
    if (dest_dir / f"{stem}.py").exists() and not force:
        raise KitCopyError(f"{dest_dir / f'{stem}.py'} exists (use --force)")
    theme = _copy_theme(src.parent, app_root)
    dest_dir.mkdir(parents=True, exist_ok=True)
    _ensure_pkg(dest_dir)

    dest = dest_dir / f"{stem}.py"
    original = src.read_text(encoding="utf-8")
    _write_ownable_copy(src, dest, module=meta["module"], stem=stem)

    written: dict[str, Path | None] = {"py": dest, "css": theme, "page": None, "base": None}
    _copy_rewritten_siblings(
        original,
        kit_dir=src.parent,
        dest_dir=dest_dir,
        force=force,
        seen={stem},
        written=written,
        parent_stem=stem,
    )

    if as_page or meta.get("page"):
        routes = app_root / "routes"
        routes.mkdir(parents=True, exist_ok=True)
        page = routes / f"{stem}.py"
        if page.exists() and not force:
            written["page"] = page  # leave the product page unit
        elif as_page:
            # Avoid `class Login(Login)` — alias the card.
            page.write_text(_page_unit_source(stem, cls), encoding="utf-8")
            written["page"] = page

    return written


__all__ = [
    "KitCopyError",
    "copy_component",
    "find_app_root",
    "kit_catalog",
    "unset_names",
]
