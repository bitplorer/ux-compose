"""Progressive scaffold — create-app [--level=N|auto] [--host=auto|fastapi|asgi].

Emits the locked product path:

- settings.py          environment SSoT (BASE_DIR, DEBUG, WebAssets)
- document.py          Document SSoT + .use(XElement, Csp, Channel.optional)
- app.py               composition root via build(host=, live=, level=, document=, cek=)
- routes/index.py      GET / alias so the app root is not 404
- routes/hello.py      page unit (module stem == class name)
- assets/css/input.css Tailwind tokens + @source
- requirements.txt     the running ux-compose commit; specialists come with it

Laws: Isolation (no ux_channel in product files). Progressive Superpower
(complete install first; Level 1 page units stay correct when Channel or
Motion attach).
"""
from __future__ import annotations

from functools import cache
from importlib import metadata
from pathlib import Path
from textwrap import dedent
from typing import NamedTuple
from urllib.parse import urlparse
from urllib.request import url2pathname
import json
import keyword
import re
import shlex
import subprocess
import sys

from ux_compose.doctor import DATA_NAMES, KEY_NAMES


APP_PY = dedent('''\
    """Progressive ux-compose app (level={level_repr}, host={host}).

    Composition root: host + live set only in build().
    Document SSoT lives in document.py.
    Environment in settings.py.
    """
    from __future__ import annotations

    from pathlib import Path

    from ux_compose.build import build
    from ux_compose import doctor
    {chrome_import}from document import document
    from settings import webassets

    PACKAGE = Path(__file__).resolve().parent


    def _mount_css(asgi):
        """Serve compiled CSS at /css/output.css. Returns asgi (maybe wrapped)."""
        if asgi is None or webassets is None:
            return asgi
        mount = getattr(webassets, "mount_css", None)
        if callable(mount):
            return mount(asgi)
        css_dir = getattr(getattr(webassets, "static", None), "css", None)
        if css_dir is None:
            return asgi
        from pathlib import Path as _P
        from starlette.staticfiles import StaticFiles

        _P(str(css_dir)).mkdir(parents=True, exist_ok=True)
        asgi.mount(
            "/css",
            StaticFiles(directory=str(css_dir), check_dir=False),
            name="css",
        )
        return asgi


    def main(*, use_htmx: bool = False):
        app, asgi, bundle = build(
            PACKAGE,
            name="{name}",
            host="{host}",
            live="auto",
            level={level_boot},
            base="routes",
            use_htmx=use_htmx,
            document=document,
            wrap={wrap_expr},
            cek="require",
        )
        asgi = _mount_css(asgi)
        return app, asgi, bundle


    if __name__ == "__main__":
        app, asgi, bundle = main()
        print("Level:", int(app.level), f"({{app.level.label}})")
        print("Host ASGI:", type(asgi).__name__ if asgi is not None else None)
        print("Surfaces:", list(bundle.surfaces.keys()) if bundle else [])
        print("Routes:", [r.get("path") for r in (bundle.route_table or [])] if bundle else [])
        if int(app.level) < 2:
            # Live apps keep state per visitor: a bare dispatch has none. Click in a browser.
            for op in app.dispatch("hello.inc"):
                print(" ", op)
        report = doctor([], fail=False, bundle=bundle, app=app)
        print("Doctor surfaces:", report.surfaces)
        print("Doctor routes:", report.routes)
        if asgi is not None:
            print("Path: uxcompose serve dev")

    # ASGI attribute for uvicorn app:asgi
    _app, asgi, _bundle = main()
''')


SETTINGS_PY = dedent('''\
    """Environment SSoT — paths, debug, app asset layout.

    Document emits ``<link href=\"/css/output.css\">``. This module owns the
    disk folders. Isolation Law: Channel stays behind compose wire/.
    """
    from __future__ import annotations

    from pathlib import Path

    from ux_behavior.wire import debug_requests_dev
    from ux_compose import WebAssets

    BASE_DIR = Path(__file__).resolve().parent
    # Same switch as Channel attach: UX_CHANNEL_ENV decides; without it,
    # DEBUG=1/true/yes/on is dev, unset is prod. uxcompose serve dev is dev.
    DEBUG = debug_requests_dev()

    # FastAPI Swagger / ReDoc / OpenAPI JSON. Off so routes/docs.py can own GET /docs.
    # Opt in: OPENAPI = True, or build(openapi=True).
    OPENAPI = False

    ASSETS_DIR = BASE_DIR / "assets"
    OUTPUT_CSS = "output.css"

    # dry_run=False creates assets/static/file/css (compiler output dir)
    webassets = WebAssets(base_dir=ASSETS_DIR, dry_run=False)
''')


DOCUMENT_PY = dedent('''\
    """Document SSoT — one HTML shell for every GET.

    Document.use(XElement(), Csp.auto(), Channel.optional()) is the full
    shell (CSP + Channel client tags). Channel is the ux_dom Document-plugin
    alias — never ux_channel.Channel. Isolation: this module never imports
    ux_channel.

    ux-channel bridges are opt-in: Channel.optional(bridge=True) loads
    ux-bridge.js. HTMX is opt-in via build(use_htmx=True). Component.render() stays a
    fragment (the morph payload) — never put the stylesheet link inside render().
    """
    from __future__ import annotations

    from ux_dom import Channel, Csp, Document, XElement
    from ux_dom.dom import link, meta, title

    from settings import OUTPUT_CSS

    _plugins = (XElement(), Csp.auto(), Channel.optional())
    document = Document(
        head=[
            meta(charset="utf-8"),
            meta(name="viewport", content="width=device-width, initial-scale=1"),
            title("Hello"),
            link(href=f"/css/{OUTPUT_CSS}", rel="stylesheet"),
        ],
        body=[],
        ensure_csrf_token=False,
    ).use(*[p for p in _plugins if p is not None])
''')


ROUTES_HELLO_PY = dedent('''\
    """The page /hello. A page has the name of its file: hello.py, Hello.

    render() returns the tags of this component alone. document.py puts the rest
    of the page around them, and after an action only this component is sent again.

    **bind(self.inc) makes a button run the action inc. The action works only from
    a button that this app painted. caps=() asks for no permission; pulse asks for
    one of its own, "pulse.refresh".
    """
    from __future__ import annotations

    from ux_compose import Component, MorphState, action, bind, notify, update_with
    from ux_compose import div, span, button


    class Hello(Component):
        id = "hello"
        n = MorphState(0)
        pulses = MorphState(0)

        def render(self):
            return div(
                span(self.n, className="text-2xl font-semibold tabular-nums"),
                button(
                    "+1",
                    type="button",
                    className="rounded-full bg-accent px-4 py-2 text-sm font-medium text-on-accent hover:bg-accent/90",
                    **bind(self.inc),
                ),
                span(self.pulses, className="text-2xl font-semibold tabular-nums"),
                button(
                    "pulse",
                    type="button",
                    className="rounded-full bg-accent px-4 py-2 text-sm font-medium text-on-accent hover:bg-accent/90",
                    **bind(self.pulse),
                ),
                id=self.id,
                className="flex items-center gap-3 rounded-2xl border border-line bg-surface p-6 shadow-sm",
            )

        @action(caps=())
        def inc(self):
            self.n += 1
            return update_with(self, extra_ops=[notify("incremented")])

        @action(caps=("pulse.refresh",))
        def pulse(self):
            self.pulses += 1
            return update_with(self, extra_ops=[notify("pulsed")])
''')


ROUTES_INDEX_PY = dedent('''\
    """Page unit — index.py → GET /. Keep /hello; the app root is not 404.

    Path law: index.py / route.py map to the folder prefix (here ``/``).
    Isolation: this module never imports ux_channel.
    """
    from __future__ import annotations

    from ux_compose import Component, a, div, p


    class Index(Component):
        id = "index"

        def render(self):
            href = "/hello"
            return div(
                p("Hello lives at /hello."),
                a("Open hello", href=href),
                id=self.id,
                className="flex flex-col gap-2 rounded-2xl border border-line bg-surface p-6 shadow-sm",
            )
''')


INPUT_CSS = dedent('''\
    @import "tailwindcss";
    @source "../../**/*.{py,html,js}";

    /* Follows the device; "light" alone keeps it light. set_theme("dark") in an action changes it for one visitor. */
    :root { color-scheme: light dark; }
    :root[data-theme="light"] { color-scheme: light; }
    :root[data-theme="dark"] { color-scheme: dark; }

    /* light-dark(light, dark). Each name is a class: bg-surface, text-ink, border-line.
       ux-components uses the same names, and what is set here wins over its colors. */
    @theme {
      --color-page: light-dark(#f3efe6, #0c0a09);
      --color-surface: light-dark(#ffffff, #1c1917);
      --color-ink: light-dark(#1c1917, #f5f5f4);
      --color-line: light-dark(#e7e5e4, #3b3532);
      --color-accent: light-dark(#292524, #e7e5e4);
      --color-on-accent: light-dark(#fafaf9, #1c1917);
      --font-display: "Fraunces", Georgia, serif;
      --font-body: "Source Sans 3", system-ui, sans-serif;
    }

    @layer base {
      html { background: var(--color-page); color: var(--color-ink); }
      body { margin: 0; font-family: var(--font-body); }
    }

    @layer components {
    }
''')


# One ux-compose line and no specialist lines: ux-dom, ux-channel,
# ux-behavior and ux-motion arrive with the pins that ux-compose commit
# declares in its pyproject.toml, so the file cannot pin a specialist twice.
COMPOSE_GIT = "https://github.com/bitplorer/ux-compose.git"

REQUIREMENTS = dedent('''\
    {compose}
    cek-host>=0.2.0
    cek-surface>=0.2.0
    fastapi
    uvicorn[standard]
''')


SPECIALISTS = ("ux-dom", "ux-channel", "ux-behavior", "ux-motion")
KIT = "ux-components"  # pins its own ux-compose, so a file that names it names no other
# pip's requirements-file syntax (pip/_internal/req/req_file.py): comments are
# '#' at line start or after whitespace (not a URL fragment), a trailing '\\'
# continues the line, and a line's options start at its first '-' token.
_COMMENT = re.compile(r"(^|\s+)#.*$")
_EGG = re.compile(r"#egg=([A-Za-z0-9][A-Za-z0-9._-]*)")
# A GitHub repo URL (VCS over https or ssh, archive, tarball, codeload): a
# bitplorer/ux-* repo is that distribution whether or not it says #egg, as
# pip installs it all the same. Another owner's repo (a fork) is named only
# by building it.
_GITHUB_REPO = re.compile(
    r"(?:codeload\.github\.com|api\.github\.com/repos|github\.com)[/:]([A-Za-z0-9_.-]+)/"
    r"([A-Za-z0-9_.-]+?)(?:\.git)?(?=[/@#?;]|$)",
    re.IGNORECASE,
)
_FLAGS = {
    "-r": "-r", "--requirement": "-r", "-e": "-e", "--editable": "-e", "-c": "-c", "--constraint": "-c",
}


class RequirementsScan(NamedTuple):
    """``problem``: why pip or create-app's one-line rule refuses the file.

    ``unchecked``: what doctor cannot read: remote ``-r``/``-c`` files, and
    URL requirements with no name (pip learns it only by building them).
    ``names``: canonical distribution name -> ``file:line``.
    """

    problem: str | None
    unchecked: list[str]
    names: dict[str, str]


def _logical_lines(text: str):
    start, parts = 0, []
    for number, line in enumerate(text.splitlines(), 1):
        if line.endswith("\\") and not _COMMENT.match(line):
            start = start if parts else number
            parts.append(line.strip("\\"))
            continue
        if parts:
            yield start, "".join([*parts, line])
            parts = []
        else:
            yield number, line
    if parts:
        yield start, "".join(parts)


def _option_values(options: str) -> list[tuple[str, str]]:
    """(``-r``|``-e``|``-c``, value) pairs from a pip option line; other options are skipped."""
    tokens = shlex.split(options)
    found = []
    for i, token in enumerate(tokens):
        flag, eq, value = token.partition("=")
        if token.startswith("--") and eq and flag in _FLAGS:
            found.append((_FLAGS[flag], value))
        elif token in _FLAGS and i + 1 < len(tokens):
            found.append((_FLAGS[token], tokens[i + 1]))
        elif token[:2] in ("-r", "-e", "-c") and len(token) > 2 and not token.startswith("--"):
            found.append((token[:2], token[2:]))
    return found


class _Line(NamedTuple):
    """What pip merges lines of one distribution by: pin, URL, markers, extras."""

    specifier: str
    url: str | None
    marker: str | None
    extras: frozenset[str]


def _local_name(path: Path) -> str | None:
    """A local checkout's ``[project].name``, else its folder name when that is a specialist."""
    import tomllib

    from packaging.utils import canonicalize_name

    try:
        project = tomllib.loads((path / "pyproject.toml").read_text(encoding="utf-8")).get("project", {})
    except (OSError, tomllib.TOMLDecodeError):
        project = {}
    if isinstance(name := project.get("name"), str):
        return canonicalize_name(name)
    folder = canonicalize_name(path.resolve().name)
    return folder if folder in SPECIALISTS else None


def _url_identity(url: str, base: Path) -> str | None:
    """The distribution a nameless URL or path installs, or None if only a build would say.

    ``#egg``, then a wheel filename, then a bitplorer repo, then an sdist
    filename (not a GitHub archive's, which is a ref, not a name), then a
    local directory's metadata. A trailing ``;marker`` is dropped first, so a
    marker never hides the target.
    """
    from packaging.utils import (
        InvalidSdistFilename, InvalidWheelFilename, canonicalize_name, parse_sdist_filename, parse_wheel_filename,
    )

    if egg := _EGG.search(url):
        return canonicalize_name(egg.group(1))
    url = url.split(";", 1)[0].strip()
    parts = urlparse(url)
    filename = parts.path.rstrip("/").rsplit("/", 1)[-1]
    if filename.endswith(".whl"):
        try:
            return parse_wheel_filename(filename)[0]
        except InvalidWheelFilename:
            pass
    repo = _GITHUB_REPO.search(url)
    if (
        repo
        and repo.group(1).lower() == "bitplorer"
        and (name := canonicalize_name(repo.group(2))) in (*SPECIALISTS, "ux-compose", KIT)
    ):
        return name
    if filename.endswith((".tar.gz", ".zip")) and (not repo or "/releases/download/" in parts.path):
        try:
            return parse_sdist_filename(filename)[0]
        except InvalidSdistFilename:
            pass
    if parts.scheme in ("", "file") and not repo and not url.startswith(("git+", "hg+", "svn+", "bzr+")):
        local = Path(url2pathname(parts.path)) if parts.scheme else Path(url)
        if not (target := base / local).is_file():
            return _local_name(target)
    return None


def _distribution(spec: str, base: Path) -> tuple[str | None, bool, _Line | None]:
    """(canonical name or None, parses, line): the distribution a requirement installs.

    Markers split as pip splits them (``req_install.parse_req_from_line``):
    at the first ``"; "`` of a bare URL line, else at the first ``;``, so
    ``name @ url;marker`` is ``name`` with that marker (packaging alone may
    read the marker into the URL). A declared name wins; a nameless URL or
    path is named by ``_url_identity``, whatever its marker. None: a URL
    pip names only by building it, or the app's own local code.
    """
    from packaging.markers import InvalidMarker, Marker
    from packaging.requirements import InvalidRequirement, Requirement
    from packaging.utils import canonicalize_name

    head, semi, marker = spec.partition("; " if "://" in spec.split(" ", 1)[0] else ";")
    try:
        req = Requirement(f"{head.strip()} ; {marker.strip()}" if semi else spec)
    except InvalidRequirement:
        pass
    else:
        marker_text = str(req.marker) if req.marker else None
        line = _Line(str(req.specifier), req.url, marker_text, frozenset(req.extras))
        return canonicalize_name(req.name), True, line
    target = head.strip()
    if not ("://" in target or "/" in target or target.startswith(".") or target.endswith((".whl", ".zip", ".tar.gz"))):
        return None, False, None
    try:
        marker_text = str(Marker(marker)) if semi and marker.strip() else None
    except InvalidMarker:
        return None, False, None
    return _url_identity(target, base), True, _Line("", target, marker_text, frozenset())


@cache
def _environments() -> tuple[dict[str, str], ...]:
    """Interpreters pip runs on, for marker overlap: CPython/PyPy 3.8-3.16 on
    linux/darwin/win32 and their common machines. Wider than the 3.14 floor so
    a split at an older version reads as the split it is. A marker true on no
    such interpreter (an exotic machine) overlaps nothing: that is the
    approximation.
    """
    from packaging.markers import default_environment

    platforms = (
        ("linux", "posix", "Linux", ("x86_64", "aarch64")),
        ("darwin", "posix", "Darwin", ("x86_64", "arm64")),
        ("win32", "nt", "Windows", ("AMD64", "ARM64")),
    )
    envs = []
    for minor in range(8, 17):
        for sys_platform, os_name, system, machines in platforms:
            for machine in machines:
                for impl, impl_name in (("cpython", "CPython"), ("pypy", "PyPy")):
                    envs.append({
                        **default_environment(), "python_version": f"3.{minor}",
                        "python_full_version": f"3.{minor}.0", "implementation_version": f"3.{minor}.0",
                        "sys_platform": sys_platform, "os_name": os_name, "platform_system": system,
                        "platform_machine": machine, "implementation_name": impl,
                        "platform_python_implementation": impl_name,
                    })
    return tuple(envs)


def _both_apply(a: str | None, b: str | None) -> bool:
    """Some interpreter in ``_environments`` installs both lines (no marker: always)."""
    from packaging.markers import Marker

    if a is None or b is None:
        marked = a or b
        return marked is None or any(Marker(marked).evaluate(env) for env in _environments())
    ma, mb = Marker(a), Marker(b)
    return any(ma.evaluate(env) and mb.evaluate(env) for env in _environments())


def _one_install(a: _Line | None, b: _Line | None) -> bool:
    """Two lines pip installs as one distribution, so not a second line.

    Markers no interpreter satisfies together (a platform or Python split),
    or the same pin, URL and marker asking for different extras (pip unions
    them). Overlapping markers can both apply, so they are two lines.
    """
    if a is None or b is None:
        return False
    if not _both_apply(a.marker, b.marker):
        return True
    return (a.specifier, a.url, a.marker) == (b.specifier, b.url, b.marker) and a.extras != b.extras


def scan_requirements(path: Path) -> RequirementsScan:
    """Read ``requirements.txt`` the way pip does and check create-app's rule.

    Rule: one line per distribution, ux-compose named or brought by
    ux-components, never both, no specialist pinned beside it (a second
    ux-dom line is the file pip and uv refuse). Every
    form is named by what it installs (``_distribution``), so a specialist
    wheel, sdist, repo URL or local checkout fails like a named pin. Lines
    pip installs as one (markers that never hold together, or extras of the
    same pin) are one. Options (``--index-url``, ``--hash``…) are not requirements; ``-e`` lines
    are; local ``-r`` includes are followed relative to the including file,
    and an include cycle (a file in its own include stack) fails as it does
    in pip; a diamond reads a shared file's lines once. A ``-c`` file is not read,
    but a missing one fails, as in pip.
    """
    names: dict[str, str] = {}
    lines: dict[str, list[_Line | None]] = {}
    unchecked: list[str] = []
    read: set[str] = set()  # file:line already counted; a diamond include reads one twice
    base = path.parent

    def scan(file: Path, chain: tuple[Path, ...]) -> str | None:
        chain = (*chain, file.resolve())
        rel = file.relative_to(base) if file.is_relative_to(base) else file
        for number, raw in _logical_lines(file.read_text(encoding="utf-8")):
            line = _COMMENT.sub("", raw).strip()
            if not line:
                continue
            loc = f"{rel}:{number}"
            if loc in read:
                continue
            read.add(loc)
            tokens = line.split(" ")
            first_option = next((k for k, t in enumerate(tokens) if t.startswith("-")), len(tokens))
            spec, options = " ".join(tokens[:first_option]), " ".join(tokens[first_option:])
            specs = [spec] if spec else []
            if not spec:
                try:
                    pairs = _option_values(options)
                except ValueError as exc:
                    return f"{loc}: cannot read options ({exc})"
                for flag, value in pairs:
                    if flag == "-e":
                        specs.append(value)
                        continue
                    verb = "constrains with" if flag == "-c" else "includes"
                    if "://" in value:
                        unchecked.append(f"{loc} {verb} {value}")
                        continue
                    target = file.parent / value
                    if not target.is_file():
                        return f"{loc}: {verb} {value}, which does not exist"
                    if flag == "-c":
                        continue
                    if target.resolve() in chain:
                        return f"{loc}: includes {value}, which includes this file again"
                    if problem := scan(target, chain):
                        return problem
            for item in specs:
                name, parses, line = _distribution(item, base)
                if not parses:
                    return f"{loc}: not a requirement: {item!r}"
                if name is None:
                    if "://" in item or item.startswith("git+"):  # a local path is the app's own code
                        unchecked.append(f"{loc} names no distribution ({item}); write 'name @ url' or add #egg=name")
                    continue
                if not all(_one_install(line, seen) for seen in lines.get(name, [])):
                    return f"{name} is listed twice ({names[name]}, {loc}); one line per distribution"
                names.setdefault(name, loc)
                lines.setdefault(name, []).append(line)
        return None

    problem = scan(path, ())
    if problem is None and "ux-compose" not in names and KIT not in names:
        problem = f"{path.name} does not name ux-compose"
    if problem is None and "ux-compose" in names and KIT in names:
        problem = (
            f"ux-compose ({names['ux-compose']}) beside {KIT} ({names[KIT]}); {KIT} brings the "
            f"ux-compose it was tested with, so remove the ux-compose line and write {KIT}[serve]"
        )
    pinned = [f"{name} ({names[name]})" for name in SPECIALISTS if name in names]
    if problem is None and pinned:
        problem = (
            f"{', '.join(pinned)} pinned beside ux-compose; "
            "specialists come with the ux-compose line"
        )
    return RequirementsScan(problem, unchecked, names)


def cd_command(path: Path) -> str:
    """The ``cd`` line to print: sh and PowerShell both take it, and neither expands the path."""
    text = str(path)
    if sys.platform != "win32":
        return f"cd {shlex.quote(text)}"
    cd = "cd -LiteralPath" if "[" in text else "cd"  # PowerShell: a plain cd reads [1] as a wildcard
    if re.search("[$`\u2018-\u201e]", text):  # PowerShell also reads curly quotes as quotes
        return f"{cd} '" + re.sub("(['\u2018-\u201b])", r"\1\1", text) + "'"
    return f'{cd} "{text}"'


class ComposeRefError(RuntimeError):
    """create-app cannot tell which ux-compose the requirements should pin."""


def _git(checkout: Path, *args: str) -> str | None:
    try:
        out = subprocess.run(
            ["git", "-C", str(checkout), *args],
            capture_output=True,
            text=True,
            check=True,
        )
    except (OSError, subprocess.CalledProcessError):
        return None
    return out.stdout.strip()


_SUPPORTED_INSTALLS = (
    "create-app supports two ux-compose installs: git at a commit "
    f'(pip install "ux-compose @ git+{COMPOSE_GIT}@<sha>") or an editable git '
    "checkout (pip install -e <checkout>). Install one, then rerun."
)


_WITH_SERVE = "ux-compose[serve]"  # `uxcompose serve dev` needs the extra


def compose_requirement() -> tuple[str, str | None]:
    """The requirement line for the running ux-compose, and a note to print.

    - VCS install: the ``direct_url.json`` commit (PEP 610).
    - Editable or local-directory install: that checkout's ``HEAD``.
    - Remote archive: its URL.

    No ux-* package is on an index, so a record without ``direct_url.json``
    (an index install, or ``PYTHONPATH=src`` finding a stale egg-info) and
    everything else raise ``ComposeRefError``.
    """
    # PYTHONPATH=src also finds the checkout's egg-info, which has no
    # direct_url.json; the installed record is the one that says where from.
    raw = next(
        (
            text
            for d in metadata.distributions(name="ux-compose")
            if (text := d.read_text("direct_url.json"))
        ),
        None,
    )
    if raw is None:
        raise ComposeRefError(
            "create-app: ux-compose has no install record (direct_url.json), so "
            "requirements.txt has nothing to pin. " + _SUPPORTED_INSTALLS
        )
    info = json.loads(raw)
    url = info.get("url", "")
    vcs = info.get("vcs_info") or {}
    if vcs.get("commit_id"):
        line = f"{_WITH_SERVE} @ {vcs['vcs']}+{url}@{vcs['commit_id']}"
        if info.get("subdirectory"):
            line += f"#subdirectory={info['subdirectory']}"
        return line, None
    if "dir_info" in info and url.startswith("file:"):
        checkout = Path(url2pathname(urlparse(url).path))
        sha = _git(checkout, "rev-parse", "HEAD")
        if sha:
            dirty = bool(_git(checkout, "status", "--porcelain", "--untracked-files=no"))
            note = (
                f"create-app: ux-compose is a local checkout ({checkout}); "
                f"requirements.txt pins its HEAD {sha}"
                + (" (uncommitted changes are not in it)" if dirty else "")
                + ". Push that commit before you install from requirements.txt."
            )
            # Warn, not refuse: scaffolding from an unpushed checkout is the
            # normal dev and CI loop, and the file resolves once HEAD is pushed.
            if not _git(checkout, "branch", "-r", "--contains", sha):
                note = (
                    f"WARNING: create-app: {sha} is on no remote branch, so "
                    "requirements.txt will not resolve anywhere until you push it.\n"
                    + note
                )
            return f"{_WITH_SERVE} @ git+{COMPOSE_GIT}@{sha}", note
    if "archive_info" in info and not url.startswith("file:"):
        return f"{_WITH_SERVE} @ {url}", None
    raise ComposeRefError(
        f"create-app: ux-compose was installed from {url} with no commit, so "
        "requirements.txt has nothing to pin. " + _SUPPORTED_INSTALLS
    )


# The .gitignore of a new app, and every ignore file `uxcompose deploy` writes. `**/`: Docker needs it for a subfolder.
GITIGNORE = "\n".join(
    [
        "# keys and settings of this machine",
        *(f"**/{name}" for name in KEY_NAMES),
        "",
        "# what people typed, their emails and password hashes",
        *(f"**/{name}" for name in DATA_NAMES),
        "",
        *(f"**/{name}" for name in (".venv", ".git", "__pycache__", "*.pyc", ".pytest_cache", "*.egg-info")),
        "",
    ]
)


README = dedent('''\
    # {name}

    Progressive ux-compose app (level={level_repr}, host={host}).

    ## Mental model

    - `settings.py` — environment (BASE_DIR, DEBUG, WebAssets on ux-compose)
    - `document.py` — Document SSoT + `.use(XElement, Csp, Channel.optional)`
    - `app.py` — composition root: `build(host=, live=, level=, document=, wrap=, cek=)`
    - `routes/index.py` — GET `/` (index alias; keep `/hello`)
    - `routes/hello.py` — page unit (`render()` is a fragment; host wraps Document)
    - `assets/css/input.css` — Tailwind tokens; compile with `uxcompose build`

    ## Composition root

    ```python
    from ux_compose.build import build
    {readme_chrome_import}from document import document
    app, asgi, bundle = build(
        Path(__file__).parent,
        host="{host}",   # auto | fastapi | asgi
        live="auto",     # auto | channel | null
        level={level_repr_py},
        document=document,
        wrap={wrap_expr},
        cek="require",   # product Cap Host via App.use_cek (waits for a Channel)
    )
    ```

    Without a Channel (`level=1` or `live="null"`) pages render, but a click on
    a button does nothing. `build()` logs a warning for each component.

    Host is set **only** in `build(host=...)` — swap without rewriting page units.

    Brand bar (optional): `wrap=brand_wrap(document, brand="Acme")`
    from `ux_compose.brand`. Keep `render()` a fragment — never put nav brand
    inside `routes/*.py`.

    ## Product path

    One Product. Python ≥ 3.14 with the pinned specialist stack.
    `pip install -r requirements.txt` is enough.

    Isolation: never import `ux_channel`.

    ```bash
    pip install -r requirements.txt
    uxcompose serve dev
    uxcompose build
    uxcompose serve prod
    uxcompose deploy --provider docker
    uxcompose doctor .
    ```

    `uxcompose serve dev` sets dev mode (`DEBUG=1`) and one channel secret
    for its workers. Unset `DEBUG` is prod: `uxcompose build`, `serve prod`
    and deploys need `UX_CHANNEL_SECRET` (≥32 chars, never commit it), or
    `DEBUG=1` for a local build.

    `uxcompose build` finds and runs the Tailwind CLI (`ux_compose.tailwind`).
    Output: `assets/static/file/css/output.css`, linked as `/css/output.css`.

    ## Laws

    - Isolation: product modules never import `ux_channel` or CEK
    - Cap Law: protected actions fail closed (`strict_caps=True` is the default)
    - HTMX is opt-in (`use_htmx=True` in main)
    - Progressive Superpower: complete install first; this Level 1 page unit
      stays correct at L2/L3 (levels are additive)
''')


class ReservedDestError(ValueError):
    """create-app dest basename collides with a stdlib module or keyword."""


_DEST_SUGGEST = "fullsite, app, or web"
# CPython omits ``test`` from ``sys.stdlib_module_names`` (the regression
# package is optional), but ``import test.routes`` still shadows it.
_ALWAYS_RESERVED = frozenset({"test"})


def _dest_basename(dest: str | Path) -> str:
    return Path(dest).name


def reserved_dest_reason(basename: str) -> str | None:
    """Return a teaching message when ``basename`` would shadow stdlib / keywords."""
    name = (basename or "").strip()
    if not name:
        return None
    key = name.lower()
    stdlib = {m.lower() for m in getattr(sys, "stdlib_module_names", ())}
    reserved = key in _ALWAYS_RESERVED or key in stdlib
    reserved = reserved or keyword.iskeyword(name) or keyword.iskeyword(key)
    if reserved:
        return (
            f"create-app destination {name!r} is a reserved Python name "
            f"(stdlib module or keyword). Importing {name}.routes would hit "
            f"the standard library. Use a different folder, for example {_DEST_SUGGEST}."
        )
    return None


def create_app(
    dest: str | Path,
    *,
    name: str = "myapp",
    level: int | str = "auto",
    host: str = "auto",
    brand: str | None = None,
) -> Path:
    """Create a progressive app with locked product path.

    host: ``auto`` | ``fastapi`` | ``asgi`` — gateway at composition root only.
    level: ``auto``, or 1 (offline), 2 (Channel), 3 (Channel and Motion).
    brand: optional GET-only nav label via ``brand_wrap`` (Document path).
      ``None`` keeps ``wrap=document``. Never embeds the brand bar in ``render()``.
    """
    reason = reserved_dest_reason(_dest_basename(dest))
    if reason:
        raise ReservedDestError(reason)

    compose, note = compose_requirement()
    if note:
        print(note, file=sys.stderr)

    host_l = (host or "auto").lower()
    if host_l not in ("auto", "fastapi", "asgi"):
        raise ValueError(f"unknown host {host!r}: use auto|fastapi|asgi")

    if isinstance(level, str) and level.lower() == "auto":
        level_repr = "auto"
        level_boot = '"auto"'
        level_repr_py = '"auto"'
    else:
        lv = int(level)
        if lv not in (1, 2, 3):
            raise ValueError(f"unknown level {level!r}: use auto|1|2|3")
        level_repr = str(lv)
        level_boot = str(lv)
        level_repr_py = str(lv)

    root = Path(dest)
    root.mkdir(parents=True, exist_ok=True)

    brand_label = str(brand).strip() if brand else ""
    if brand_label:
        chrome_import = "from ux_compose.brand import brand_wrap\n"
        wrap_expr = f"brand_wrap(document, brand={brand_label!r})"
        readme_chrome_import = "from ux_compose.brand import brand_wrap\n"
    else:
        chrome_import = ""
        wrap_expr = "document"
        readme_chrome_import = ""

    (root / "app.py").write_text(
        APP_PY.format(
            name=name,
            level_repr=level_repr,
            level_boot=level_boot,
            host=host_l,
            chrome_import=chrome_import,
            wrap_expr=wrap_expr,
        ),
        encoding="utf-8",
    )
    (root / "settings.py").write_text(SETTINGS_PY, encoding="utf-8")
    (root / "document.py").write_text(DOCUMENT_PY, encoding="utf-8")
    (root / "README.md").write_text(
        README.format(
            name=name,
            level_repr=level_repr,
            level_repr_py=level_repr_py,
            host=host_l,
            wrap_expr=wrap_expr,
            readme_chrome_import=readme_chrome_import,
        ),
        encoding="utf-8",
    )
    (root / "requirements.txt").write_text(
        REQUIREMENTS.format(compose=compose), encoding="utf-8"
    )

    if not (root / ".gitignore").exists():
        (root / ".gitignore").write_text(GITIGNORE, encoding="utf-8")

    routes = root / "routes"
    routes.mkdir(exist_ok=True)
    (routes / "__init__.py").write_text("", encoding="utf-8")
    (routes / "index.py").write_text(ROUTES_INDEX_PY, encoding="utf-8")
    (routes / "hello.py").write_text(ROUTES_HELLO_PY, encoding="utf-8")

    css_dir = root / "assets" / "css"
    css_dir.mkdir(parents=True, exist_ok=True)
    (css_dir / "input.css").write_text(INPUT_CSS, encoding="utf-8")
    from ux_compose.assets import WebAssets

    WebAssets.from_app_root(root, dry_run=False)

    return root


__all__ = [
    "ComposeRefError",
    "ReservedDestError",
    "RequirementsScan",
    "SPECIALISTS",
    "compose_requirement",
    "create_app",
    "reserved_dest_reason",
    "scan_requirements",
]
