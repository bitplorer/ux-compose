"""Product build — production CSS minify for app.py trees.

Ownership (OWNERSHIP law):
  - Compiler resolution lives HERE (``ux_compose.tailwind``).
    Finding / downloading / invoking the Tailwind CLI is product DX.
  - Render stays on ux-dom: className, ``<link>``, package static.
  - App folders live HERE (``ux_compose.assets.WebAssets``).
  - ``uxcompose build --check`` is the read-only verify: CSS freshness and
    every ``--package`` check (``doctor --prod``, import from the bundle alone).

Product path::

    uxcompose create-app myapp
    cd myapp
    uxcompose serve dev      # clocks on; sibling Tailwind --watch
    uxcompose build          # minify → assets/static/file/css/output.css
    uxcompose build --check  # the same checks, prod-ready, nothing written
    uxcompose serve prod     # clocks off; disk CSS
    uxcompose deploy --provider docker
"""
from __future__ import annotations

import os
import re
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

TAILWIND_TIMEOUT = 180.0


@dataclass
class BuildStep:
    name: str
    ok: bool
    detail: str


@dataclass
class ProductBuildReport:
    root: Path
    steps: list[BuildStep] = field(default_factory=list)
    output_css: Optional[Path] = None
    package_path: Optional[Path] = None
    archive_path: Optional[Path] = None
    warnings: list[str] = field(default_factory=list)
    check: bool = False

    @property
    def ok(self) -> bool:
        return all(s.ok for s in self.steps)

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "root": str(self.root),
            "output_css": str(self.output_css) if self.output_css else None,
            "package_path": str(self.package_path) if self.package_path else None,
            "archive_path": str(self.archive_path) if self.archive_path else None,
            "steps": [
                {"name": s.name, "ok": s.ok, "detail": s.detail} for s in self.steps
            ],
        }


def _product_root_hint(app_ref: Optional[str]) -> Optional[Path]:
    """Directory to search when ``--app`` looks like a filesystem path."""
    if not app_ref:
        return None
    loc, _, _attr = str(app_ref).rpartition(":")
    loc = loc.strip()
    if not loc:
        return None
    if "/" not in loc and "\\" not in loc and not loc.endswith(".py"):
        return None
    p = Path(loc)
    if loc.endswith(".py") or p.suffix == ".py":
        return p.parent
    if p.name == "app":
        return p.parent
    return p


def find_product_root(
    start: Optional[Path] = None, *, app_ref: Optional[str] = None
) -> Path:
    """Locate a product app root.

    The root is the directory holding ``app.py`` (uxcompose create-app).

    When cwd is not the app root, ``app_ref`` may be a path prefix
    (``myapp/app:asgi`` / ``myapp/app.py:asgi``) so the CLI can walk from
    that directory.
    """
    origins: list[Path] = []
    hint = _product_root_hint(app_ref)
    if hint is not None:
        origins.append(hint.resolve())
    cur = (start or Path.cwd()).resolve()
    if cur not in origins:
        origins.append(cur)

    seen: set[str] = set()
    for origin in origins:
        for p in [origin, *origin.parents]:
            key = str(p)
            if key in seen:
                continue
            seen.add(key)
            if (p / "app.py").is_file():
                return p
            if p == p.parent:
                break
    looked = ", ".join(str(o) for o in origins)
    extra = f" and --app {app_ref}" if app_ref else ""
    raise FileNotFoundError(
        "no product app found (expected app.py from uxcompose create-app).\n"
        f"Looked from: {looked}{extra}.\n"
        "cd into the app directory (the folder that contains app.py), "
        "or pass --app path/to/app:asgi so the CLI can find the root.\n"
        "An app/main.py tree is not a product app: start one with uxcompose create-app."
    )


def run_product_build(
    *,
    cwd: Optional[Path] = None,
    skip_tailwind: bool = False,
    skip_import: bool = False,
    minify: bool = True,
    watch: bool = False,
    app_ref: str = "app:asgi",
    package: bool = False,
    archive: bool = False,
    out_dir: Optional[Path] = None,
    package_name: Optional[str] = None,
    check: bool = False,
) -> ProductBuildReport:
    """Run the product production build.

    Steps:
      1. Structure (app.py from uxcompose create-app)
      2. Tailwind minify/watch via ux_compose.tailwind
      3. Soft import of the ASGI entry (default app:asgi)
      4. Soft product doctor
      5. ``package``: the runnable bundle (``cli/package.py``), only when
         every step above passed

    ``check`` writes nothing: step 2 compiles to a temp file and compares it
    with ``output.css``; step 3 is left to step 5, which runs every
    ``--package`` check (``doctor --prod``, import from the bundle alone,
    ux-compose pin) on a copy in the system temp dir.

    ``minify`` and ``watch`` are XOR (same as argv_with_io: minify wins).
    """
    from ux_compose.tailwind import (
        TailwindIntegrityError,
        argv_with_io,
        discover_css_io,
        resolve_tailwind,
    )

    root = find_product_root(cwd, app_ref=app_ref)
    report = ProductBuildReport(root=root, check=check)

    app_py = root / "app.py"
    if app_py.is_file():
        report.steps.append(BuildStep("app.py", True, str(app_py.relative_to(root))))
    else:
        report.steps.append(
            BuildStep("structure", False, "expected app.py from uxcompose create-app")
        )
        return report

    from ux_compose.doctor import stdlib_shadows

    if shadow := stdlib_shadows(root):
        report.steps.append(BuildStep("stdlib", False, shadow))
        return report

    if skip_tailwind:
        report.steps.append(BuildStep("tailwind", True, "skipped"))
    else:
        io = discover_css_io(root)
        if io is None:
            report.steps.append(
                BuildStep(
                    "tailwind",
                    True,
                    "no assets/css/input.css — uxcompose create-app emits one; "
                    "CSS is soft-OK without it, not a production path",
                )
            )
        elif check:
            report.steps.append(_css_check(root, *io, minify=minify))
        else:
            input_css, output_css = io
            output_css.parent.mkdir(parents=True, exist_ok=True)
            try:
                hit = resolve_tailwind(cwd=root, ensure=True)
            except (TailwindIntegrityError, FileNotFoundError) as exc:
                report.steps.append(BuildStep("tailwind", False, str(exc)))
            else:
                use_minify = bool(minify) and not watch
                with tempfile.TemporaryDirectory(prefix="uxcompose-css-") as tmp:
                    cmd = argv_with_io(
                        hit.argv,
                        input_css=_css_entry(root, input_css, Path(tmp)),
                        output_css=output_css,
                        minify=use_minify,
                        watch=bool(watch) and not use_minify,
                    )
                    env = _tailwind_env(root)
                    if watch and not use_minify:
                        print(
                            f"tailwind --watch  ({hit.source})\n"
                            f"  in  {input_css.relative_to(root)}\n"
                            f"  out {output_css.relative_to(root)}\n"
                            "  Ctrl-C to stop",
                            flush=True,
                        )
                        proc = subprocess.run(cmd, cwd=str(root), env=env)
                        report.steps.append(
                            BuildStep(
                                "tailwind",
                                proc.returncode == 0,
                                f"{hit.source} watch exit {proc.returncode}",
                            )
                        )
                    else:
                        try:
                            proc = subprocess.run(
                                cmd,
                                cwd=str(root),
                                capture_output=True,
                                text=True,
                                encoding="utf-8",
                                errors="replace",
                                timeout=TAILWIND_TIMEOUT,
                                env=env,
                            )
                        except OSError as exc:
                            report.steps.append(
                                BuildStep("tailwind", False, f"{hit.source}: cannot run {hit.argv[0]}: {exc.strerror or exc}")
                            )
                        except subprocess.TimeoutExpired as exc:
                            report.steps.append(
                                BuildStep("tailwind", False, f"{hit.source}: did not finish within {exc.timeout:g}s")
                            )
                        else:
                            out = ((proc.stdout or "") + (proc.stderr or "")).strip()
                            ok = proc.returncode == 0
                            detail = f"{hit.source} exit {proc.returncode}"
                            if out:
                                detail += f" · {out[:200]}"
                            if ok and output_css.is_file():
                                detail += f" · wrote {output_css.relative_to(root)}"
                                report.output_css = output_css
                            report.steps.append(BuildStep("tailwind", ok, detail))

    if check or package or archive:
        # The package step imports a copy of the bundle alone (stricter, and it
        # writes nothing here), so the app's import side effects run once.
        pass
    elif skip_import:
        report.steps.append(BuildStep("import", True, "skipped"))
    else:
        if ":" not in app_ref:
            report.steps.append(
                BuildStep(
                    "import",
                    False,
                    f"ASGI path must be module:attr, got {app_ref!r}",
                )
            )
        else:
            mod_name, _, attr = _entry(app_ref).partition(":")
            code = (
                f"import importlib, sys\n"
                f"sys.path.insert(0, {str(root)!r})\n"
                f"m = importlib.import_module({mod_name!r})\n"
                f"obj = getattr(m, {attr!r}, None)\n"
                f"assert obj is not None, 'attr missing'\n"
                f"print(type(obj).__name__)\n"
            )
            env = {**os.environ, "PYTHONPATH": str(root), "PYTHONIOENCODING": "utf-8"}
            from ux_compose.cli import package as package_cli

            try:
                proc = subprocess.run(
                    [sys.executable, "-c", code],
                    cwd=str(root),
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=package_cli.IMPORT_TIMEOUT,
                    env=env,
                )
            except subprocess.TimeoutExpired as exc:
                late = f"did not finish within {exc.timeout:g}s; a blocking call at import time?"
                proc = subprocess.CompletedProcess(exc.cmd, 1, "", late)
            refusal = [
                line
                for line in (proc.stderr or "").splitlines()
                if line.startswith("[ATTACH_SECRET_REQUIRED]")
            ]
            if refusal:
                # One line, no traceback: ux-behavior's reason for refusing,
                # plus the local-build advice when dev mode would be accepted.
                from ux_compose.doctor import secret_readiness

                detail = secret_readiness(env) or refusal[0]
                if secret_readiness({**env, "DEBUG": "1"}) is None:
                    detail += " — for a local build, set DEBUG=1 or set UX_CHANNEL_SECRET"
            else:
                detail = (proc.stdout or proc.stderr or "").strip()[:200]
            report.steps.append(
                BuildStep(
                    f"import:{app_ref}",
                    proc.returncode == 0,
                    detail or f"exit {proc.returncode}",
                )
            )

    try:
        from ux_compose.doctor import doctor, is_hard

        doc = doctor([root], fail=False)
        ok_flag = bool(getattr(doc, "ok", True))
        detail = f"ok={ok_flag} surfaces={getattr(doc, 'surfaces', None)}"
        hard = [d for d in getattr(doc, "diagnostics", []) if is_hard(d)]
        if not ok_flag and hard:
            detail += f" · {hard[0][:300]}"
        report.steps.append(BuildStep("doctor", ok_flag, detail))
    except Exception as e:
        report.steps.append(BuildStep("doctor", False, f"doctor failed: {e}"))

    if check:
        _package_check_step(report, app_ref)
    elif package or archive:
        _package_step(report, out_dir, package_name, app_ref, archive)
    return report


def _tailwind_env(root: Path) -> dict[str, str]:
    env = os.environ.copy()
    env["PYTHONPATH"] = os.pathsep.join([str(root), env.get("PYTHONPATH", "")])
    return env


def _css_entry(root: Path, input_css: Path, folder: Path) -> Path:
    """``css_entry`` for an app that imports ux-components. One that copied from it has the classes in its own files."""
    from ux_compose.doctor import _walk_py
    from ux_compose.tailwind import css_entry

    uses = re.compile(rb"^\s*(?:from|import)\s[^#\n]*\bux_components\b", re.M)
    if any(uses.search(path.read_bytes()) for path in _walk_py(root)):
        return css_entry(input_css, folder)
    return input_css


def _css_check(root: Path, input_css: Path, output_css: Path, *, minify: bool) -> BuildStep:
    """Is ``output.css`` what ``uxcompose build`` would write now? Compiles to a temp file."""
    from ux_compose.tailwind import TailwindIntegrityError, argv_with_io, resolve_tailwind

    rel = output_css.relative_to(root).as_posix()
    if not output_css.is_file():
        return BuildStep("tailwind", False, f"{rel} missing — run uxcompose build")
    try:
        hit = resolve_tailwind(cwd=root, read_only=True)
    except (TailwindIntegrityError, FileNotFoundError) as exc:
        return BuildStep("tailwind", False, str(exc))
    if hit is None:
        return BuildStep(
            "tailwind",
            False,
            "no Tailwind CLI found, and --check does not download one — "
            "run uxcompose build once, or set UXCOMPOSE_TAILWIND",
        )
    with tempfile.TemporaryDirectory(prefix="uxcompose-check-") as tmp:
        fresh = Path(tmp) / output_css.name
        entry = _css_entry(root, input_css, Path(tmp))
        cmd = argv_with_io(hit.argv, input_css=entry, output_css=fresh, minify=minify)
        try:
            proc = subprocess.run(
                cmd, cwd=str(root), capture_output=True, text=True, encoding="utf-8", errors="replace",
                timeout=TAILWIND_TIMEOUT, env=_tailwind_env(root),
            )
        except OSError as exc:
            return BuildStep("tailwind", False, f"{hit.source}: cannot run {hit.argv[0]}: {exc.strerror or exc}")
        except subprocess.TimeoutExpired as exc:
            return BuildStep("tailwind", False, f"{hit.source}: did not finish within {exc.timeout:g}s")
        if proc.returncode != 0 or not fresh.is_file():
            out = ((proc.stdout or "") + (proc.stderr or "")).strip()
            return BuildStep("tailwind", False, f"{hit.source} exit {proc.returncode} · {out[:200]}")
        same = fresh.read_bytes() == output_css.read_bytes()
    if same:
        return BuildStep("tailwind", True, f"{rel} matches a fresh {hit.source} compile")
    return BuildStep(
        "tailwind", False, f"{rel} is stale: a fresh {hit.source} compile differs — run uxcompose build"
    )


def _entry(app_ref: str) -> str:
    """``module:attr`` for ``--app``: a file path (``C:\\apps\\shop\\app.py:asgi``) names its module; ``pkg.mod`` stays."""
    loc, _, attr = app_ref.rpartition(":")
    mod = Path(loc).stem if loc.endswith(".py") or "/" in loc or "\\" in loc else loc
    return f"{mod}:{attr}"


def _package_check_step(report: ProductBuildReport, app_ref: str) -> None:
    from ux_compose.cli.package import PackageError, check_bundle

    entry = _entry(app_ref)
    try:
        served, warnings = check_bundle(report.root, entry=entry)
        report.warnings.extend(warnings)
    except PackageError as exc:
        report.steps.append(BuildStep("package", False, str(exc)))
        return
    report.steps.append(
        BuildStep(
            "package",
            True,
            f"would pass: doctor --prod, import {entry}, ASGI startup, GET {', '.join(served)} "
            "from the bundle alone, the ux-compose pin",
        )
    )


def _package_step(
    report: ProductBuildReport,
    out_dir: Optional[Path],
    name: Optional[str],
    app_ref: str,
    archive: bool,
) -> None:
    from ux_compose.cli.package import PackageError, check_out, write_bundle

    root = report.root
    out = out_dir or root / "dist"
    name = root.name if name is None else name
    if not report.ok:
        detail = "skipped — earlier build steps failed"
        try:
            check_out(root, out, name)
        except PackageError as exc:  # say it now, not after the next fix
            detail += f"; and {exc}"
        report.steps.append(BuildStep("package", False, detail))
        return
    entry = _entry(app_ref)
    try:
        bundle = write_bundle(root, out_dir=out, name=name, entry=entry, archive=archive)
    except PackageError as exc:
        report.steps.append(BuildStep("package", False, str(exc)))
        return
    report.package_path, report.archive_path = bundle.path, bundle.archive
    report.warnings.extend(bundle.warnings)
    shown = bundle.path.relative_to(root) if bundle.path.is_relative_to(root) else bundle.path
    detail = (
        f"{shown.as_posix()} (run.sh {entry}; excluded: {', '.join(bundle.excluded) or 'none'}; "
        "secret detection is best-effort: keep secrets in the environment, not in the app tree)"
    )
    report.steps.append(BuildStep("package", True, detail))


def format_product_build_report(report: ProductBuildReport) -> str:
    lines = ["uxcompose build", f"root: {report.root}", "=" * 48]
    for s in report.steps:
        mark = "OK" if s.ok else "FAIL"
        lines.append(f"  [{mark:4}] {s.name}: {s.detail}")
    if report.output_css:
        lines.append(f"  css → {report.output_css}")
    if report.package_path:
        lines.append(f"  package → {report.package_path}")
    if report.archive_path:
        lines.append(f"  archive → {report.archive_path}")
    lines.extend(f"  {w}" for w in report.warnings)
    lines.append("=" * 48)
    lines.append("BUILD OK" if report.ok else "BUILD FAILED")
    if report.check:
        lines[-1] += " (--check: nothing written)"
    elif report.ok and report.package_path:
        from ux_compose.scaffold import cd_command

        lines += [
            "Run:",
            f"  {cd_command(report.package_path)}",
            "  pip install -r requirements.txt",
            "  # set UX_CHANNEL_SECRET in the environment (32+ chars)",
            "  ./run.sh   # Windows: see README.RUN.txt",
        ]
    elif report.ok:
        lines.append("Next: uxcompose serve prod")
        if report.output_css:
            lines.append(
                f"CSS linked as /css/output.css "
                f"(file {report.output_css.name} under assets/static/file/css)"
            )
    return "\n".join(lines)


__all__ = [
    "BuildStep",
    "ProductBuildReport",
    "find_product_root",
    "format_product_build_report",
    "run_product_build",
]
