"""``uxcompose build --package`` / ``--archive``: the runnable bundle."""
from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
import tarfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

import pytest

from ux_compose.cli import main
from ux_compose.cli.deploy import _DOCKERFILE
from ux_compose.scaffold import create_app

SECRET = "explicit-secret-0123456789abcdef"
SOURCE = {
    "app.py",
    "settings.py",
    "requirements.txt",
    "README.md",
    "routes/__init__.py",
    "routes/hello.py",
    "routes/index.py",
    "assets/css/input.css",
    "components/__init__.py",
    "components/login.py",
}
GENERATED = {"run.sh", "README.RUN.txt", "MANIFEST.json"}


def _can_symlink() -> bool:
    import tempfile

    with tempfile.TemporaryDirectory() as tmp:
        try:
            (Path(tmp) / "link").symlink_to(tmp, target_is_directory=True)
        except OSError:
            return False
    return True


needs_symlinks = pytest.mark.skipif(
    not _can_symlink(), reason="this account cannot create symlinks (Windows without Developer Mode: WinError 1314)"
)
windows_only = pytest.mark.skipif(sys.platform != "win32", reason="NTFS junctions exist only on Windows")


def _junction(link: Path, target: Path) -> None:
    import _winapi

    _winapi.CreateJunction(str(target), str(link))


@pytest.fixture(autouse=True)
def _prod_env(monkeypatch):
    for name in ("DEBUG", "UX_BEHAVIOR_SECRET", "REDIS_URL", "UX_CHANNEL_STATE_FILE", "SOURCE_DATE_EPOCH"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("UX_CHANNEL_SECRET", SECRET)


@pytest.fixture(autouse=True)
def _stub_smoke_import(request, monkeypatch):
    """The real import from the bundle alone costs ~1s a build. File-set and --out tests stub it;
    ``real_smoke_import`` tests, test_build_check.py and tests/integration run it."""
    if request.node.get_closest_marker("real_smoke_import") is None:
        import ux_compose.cli.package as package

        monkeypatch.setattr(package, "_smoke_import", lambda bundle, entry: None)


@pytest.fixture
def app(tmp_path, monkeypatch):
    root = create_app(tmp_path / "demo", name="demo")
    monkeypatch.chdir(root)
    (root / "settings.py").write_text("from pathlib import Path\n", encoding="utf-8")
    (root / "app.py").write_text((root / "app.py").read_text(encoding="utf-8") + "\nimport settings\n", encoding="utf-8")
    (root / "components").mkdir()
    for name in ("__init__.py", "login.py"):
        (root / "components" / name).write_text("# the app's own\n", encoding="utf-8")
    return root


def _package(*extra: str) -> int:
    return main(["build", "--skip-tailwind", "--package", *extra])


def _tree(root: Path) -> set[str]:
    return {p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file()}


def test_flags_are_on_build_help(capsys):
    with pytest.raises(SystemExit):
        main(["build", "--help"])
    out = capsys.readouterr().out
    for flag in ("--package", "--archive", "--out", "--name"):
        assert flag in out


def _excluded(out: str) -> list[str]:
    return out.split("excluded: ", 1)[1].split("; ", 1)[0].split(", ")


def test_file_set_is_an_allowlist_and_lists_every_exclusion(app, capsys):
    planted = {
        ".env": "SECRET=1",
        ".env.local": "SECRET=1",
        "id_rsa": "k",
        ".netrc": "machine x",
        "notes.txt": "n",
        "pyproject.toml": "[x]",
        "routes/notes.bin": "b",
        "assets/data.sqlite": "d",
        "components/stale.pyc": "x",
        "routes/__pycache__/hello.cpython-314.pyc": "x",
        "assets/node_modules/x.js": "x",
        "tests/fixture.json": "{}",
    }
    for rel, text in planted.items():
        (app / rel).parent.mkdir(parents=True, exist_ok=True)
        (app / rel).write_text(text, encoding="utf-8")

    assert _package() == 0
    out = capsys.readouterr().out
    bundle = app / "dist" / "demo"
    assert _tree(bundle) == SOURCE | GENERATED
    assert "[OK  ] package: dist/demo" in out
    assert "secret detection is best-effort: keep secrets in the environment, not in the app tree" in out
    assert set(_excluded(out)) == {
        ".env",
        ".env.local",
        ".gitignore",
        ".netrc",
        "id_rsa",
        "notes.txt",
        "pyproject.toml",
        "tests/fixture.json",
        "routes/notes.bin",
        "routes/__pycache__/",
        "assets/data.sqlite",
        "assets/node_modules/",
        "components/stale.pyc",
    }


@pytest.mark.parametrize(
    "rel, text",
    [
        ("routes/.env", "SECRET=1"),
        ("deploy/id_rsa", "k"),
        ("deploy/id_ed25519.pub.txt", "k"),
        ("deploy/cert.p12", "k"),
        ("assets/site.pfx", "k"),
        ("deploy/.netrc", "machine x"),
        ("assets/.npmrc", "//registry/:_authToken=x"),
        ("components/tls.key", "k"),
        ("assets/sa.json", '{"type": "service_account", "private_key": "x"}'),
        ("deploy/notes.txt", "-----BEGIN OPENSSH PRIVATE KEY-----"),
        ("settings_key.py", "K = '-----BEGIN RSA PRIVATE KEY-----'"),
    ],
)
def test_refuses_key_shaped_files_in_allowed_dirs(app, capsys, rel, text):
    (app / rel).parent.mkdir(parents=True, exist_ok=True)
    (app / rel).write_text(text, encoding="utf-8")
    assert _package() == 1
    out = capsys.readouterr().out
    assert f"[FAIL] package: refusing to bundle: {rel} (" in out
    assert not (app / "dist").exists()


@needs_symlinks
def test_refuses_every_symlink_in_the_tree(app, tmp_path, capsys):
    """The bundle copies regular files only; no link target is classified."""
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "creds.json").write_text('{"token": "x"}', encoding="utf-8")
    (app / ".env").write_text("SECRET=1", encoding="utf-8")
    (app / "routes" / "env.txt").symlink_to("../.env")
    (app / "routes" / "creds.json").symlink_to(outside / "creds.json")
    (app / "assets" / "css" / "alias.css").symlink_to("input.css")
    (app / "assets" / "css2").symlink_to("css", target_is_directory=True)
    (app / "shared").symlink_to(outside, target_is_directory=True)
    assert _package() == 1
    out = capsys.readouterr().out
    assert (
        "[FAIL] package: refusing to bundle: assets/css/alias.css (symlink), assets/css2 (symlink), "
        "routes/creds.json (symlink), routes/env.txt (symlink), shared (symlink)"
    ) in out
    assert not (app / "dist").exists()


@windows_only
def test_refuses_a_junction_like_a_symlink(app, tmp_path, capsys):
    """A junction is not a symlink to is_symlink(), but it reaches outside the app all the same."""
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "leak.py").write_text("SECRET = 'outside the app'\n", encoding="utf-8")
    _junction(app / "routes" / "shared", outside)
    assert _package() == 1
    assert "[FAIL] package: refusing to bundle: routes/shared (junction)" in capsys.readouterr().out
    assert not (app / "dist").exists()


@windows_only
def test_a_junction_inside_a_bundle_is_a_change_and_is_not_walked(app, tmp_path, monkeypatch):
    """bundle_changes names a planted junction and never walks into it."""
    import importlib

    doctor = importlib.import_module("ux_compose.doctor")  # the package attribute is the doctor() function
    assert _package() == 0
    bundle = app / "dist" / "demo"
    assert doctor.bundle_changes(bundle) == []
    (tmp_path / "outside" / "sub").mkdir(parents=True)
    (tmp_path / "outside" / "sub" / "x.py").write_text("X = 1\n", encoding="utf-8")
    _junction(bundle / "routes" / "elsewhere", tmp_path / "outside")
    seen: list[Path] = []
    real_is_venv = doctor.is_venv
    monkeypatch.setattr(doctor, "is_venv", lambda p: seen.append(Path(p)) or real_is_venv(p))
    assert doctor.bundle_changes(bundle) == ["routes/elsewhere/"]
    assert not [p for p in seen if p.is_relative_to(bundle / "routes" / "elsewhere")]


@windows_only
def test_doctor_does_not_walk_a_junction(app, tmp_path):
    """A junction pointing up the tree made the doctor walk loop (the app scanned ~40 times over)."""
    from ux_compose.doctor import _walk_py

    _junction(app / "routes" / "loop", app)
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "far.py").write_text("X = 1\n", encoding="utf-8")
    _junction(app / "routes" / "far", outside)
    found = _walk_py(app)
    assert len(found) == len(set(p.resolve() for p in found))
    assert not [p for p in found if "loop" in p.parts or "far" in p.parts]


@windows_only
def test_out_holding_a_junction_to_a_bundle_is_not_ours(app, tmp_path, capsys):
    """A junction in --out to a real bundle elsewhere is not a bundle this tool wrote there."""
    assert _package("--out", str(tmp_path / "real")) == 0
    out = tmp_path / "out"
    out.mkdir()
    _junction(out / "other", tmp_path / "real" / "demo")
    assert _package("--out", str(out)) == 1
    assert "not a dedicated bundle directory (it holds other)" in capsys.readouterr().out


@windows_only
def test_a_bundle_name_that_is_a_junction_is_not_ours(app, tmp_path, capsys):
    """--out/<name> as a junction is foreign, even when it reaches a bundle someone edited."""
    assert _package("--out", str(tmp_path / "real")) == 0
    (tmp_path / "real" / "demo" / "notes.txt").write_text("mine", encoding="utf-8")
    out = tmp_path / "out"
    out.mkdir()
    _junction(out / "demo", tmp_path / "real" / "demo")
    assert _package("--out", str(out)) == 1
    printed = capsys.readouterr().out
    assert "not a dedicated bundle directory (it holds demo)" in printed
    assert "not written by uxcompose" not in printed
    assert (tmp_path / "real" / "demo" / "notes.txt").read_text(encoding="utf-8") == "mine"


@windows_only
def test_a_bundle_swapped_for_a_junction_mid_build_is_not_replaced(app, tmp_path, capsys, monkeypatch):
    """The last check before the rename refuses a junction that appeared after check_out."""
    import ux_compose.cli.package as package

    assert _package() == 0
    assert _package("--out", str(tmp_path / "real")) == 0
    dest = app / "dist" / "demo"
    real_check = package._check_staged

    def swap(staged, entry, warnings):
        resolved = real_check(staged, entry, warnings)
        dest.rename(tmp_path / "moved")
        _junction(dest, tmp_path / "real" / "demo")
        return resolved

    monkeypatch.setattr(package, "_check_staged", swap)
    assert _package() == 1
    assert "changed during the build and is no longer a bundle this tool wrote" in capsys.readouterr().out
    assert dest.is_junction()
    assert (tmp_path / "real" / "demo" / "MANIFEST.json").is_file()


def _new_version(app: Path) -> None:
    _write(app, {"routes/new.py": ""})


def _assert_pair(out: Path) -> None:
    """The folder and the archive are the same build, and nothing else is there."""
    assert {p.name for p in out.iterdir()} == {"demo", "demo.tar.gz"}
    with tarfile.open(out / "demo.tar.gz") as tf:
        packed = {m.name: tf.extractfile(m).read() for m in tf.getmembers() if m.isfile()}
    assert packed == {rel: data for rel, data in _snapshot(out).items() if rel != "demo.tar.gz"}


# The renames of the swap, in order, by (source folder, name).
_STEPS = [("dist", "demo"), ("dist", "demo.tar.gz"), ("new", "demo"), ("new", "demo.tar.gz")]


@pytest.mark.parametrize("step", [*_STEPS, (".uxcompose-demo", "new")], ids="/".join)  # the last one commits
def test_a_lock_that_stays_is_one_line_and_keeps_the_old_pair(app, capsys, monkeypatch, step):
    """Windows refuses to move a bundle that is still running, or an archive a scanner holds."""
    import ux_compose.cli.package as package

    assert _package("--archive") == 0
    out = app / "dist"
    before = _snapshot(out)
    _new_version(app)
    real, calls = os.replace, []

    def locked(src, dst):
        src = Path(src)
        if (src.parent.name, src.name) == step and len(calls) < 5:
            calls.append(src)
            raise PermissionError(13, "in use", str(src))
        return real(src, dst)

    monkeypatch.setattr(package.os, "replace", locked)
    monkeypatch.setattr(package.time, "sleep", lambda s: None)
    capsys.readouterr()
    assert _package("--archive") == 1
    assert f"[FAIL] package: {calls[0]} is locked (in use); the old bundle may still be running" in capsys.readouterr().out
    assert len(calls) == 5
    assert _snapshot(out) == before
    _assert_pair(out)


@pytest.mark.parametrize("when", ["before", "after"])
def test_ctrl_c_at_any_rename_keeps_the_old_pair(app, monkeypatch, when):
    import ux_compose.cli.package as package

    assert _package("--archive") == 0
    out = app / "dist"
    before = _snapshot(out)
    _new_version(app)
    real = os.replace
    for at in range(1, len(_STEPS) + 1):
        calls = []

        def interrupted(src, dst):
            calls.append(src)
            if len(calls) == at and when == "before":
                raise KeyboardInterrupt
            real(src, dst)
            if len(calls) == at:
                raise KeyboardInterrupt

        monkeypatch.setattr(package.os, "replace", interrupted)
        with pytest.raises(KeyboardInterrupt):
            _package("--archive")
        assert _snapshot(out) == before, at
        _assert_pair(out)


_KILLED = """
import os, sys
import ux_compose.cli.package as package
from ux_compose.cli import main

package._smoke_import = lambda bundle, entry: None
real, left = os.replace, [int(sys.argv[1])]

def replace(src, dst):
    if not left[0]:
        os._exit(9)
    real(src, dst)
    left[0] -= 1
    if not left[0]:
        os._exit(9)

if left[0]:
    package.os.replace = replace
else:  # while the archive is being compressed
    package.tarfile.TarFile.addfile = lambda *a, **kw: os._exit(9)
main(["build", "--skip-tailwind", "--archive"])
"""


@pytest.mark.parametrize("renames", range(len(_STEPS) + 1))
def test_the_next_build_undoes_a_killed_one(app, capsys, renames):
    """A real process, killed after that many renames (0: while compressing). No cleanup of its own runs."""
    assert _package("--archive") == 0
    out = app / "dist"
    before = _snapshot(out)
    _new_version(app)
    killed = subprocess.run([sys.executable, "-c", _KILLED, str(renames)], cwd=app, check=False, capture_output=True, text=True)
    assert killed.returncode == 9, killed.stderr
    if not renames:  # nothing live was touched
        assert {rel: data for rel, data in _snapshot(out).items() if not rel.startswith(".uxcompose-")} == before
    # The next build is refused before its swap, so what is left is the recovery alone.
    requirements = (app / "requirements.txt").read_bytes()
    (app / "requirements.txt").unlink()
    assert _package("--archive") == 1
    assert "requirements.txt missing" in capsys.readouterr().out
    assert _snapshot(out) == before
    _assert_pair(out)
    (app / "requirements.txt").write_bytes(requirements)
    assert _package("--archive") == 0
    _assert_pair(out)
    assert (out / "demo" / "routes" / "new.py").is_file()


def test_a_blocked_restore_says_where_the_old_bundle_is(app, capsys, monkeypatch):
    """The new archive cannot go in, and then the new folder cannot come out."""
    import ux_compose.cli.package as package

    assert _package("--archive") == 0
    out = app / "dist"
    before = _snapshot(out)
    _new_version(app)
    real, live = os.replace, []

    def locked(src, dst):
        if Path(dst) == out / "demo.tar.gz" or (live and Path(src) == out / "demo"):
            raise PermissionError(13, "in use", str(src))
        real(src, dst)
        if Path(dst) == out / "demo":
            live.append(dst)

    capsys.readouterr()
    with monkeypatch.context() as patched:
        patched.setattr(package.os, "replace", locked)
        patched.setattr(package.time, "sleep", lambda s: None)
        assert _package("--archive") == 1
    said = capsys.readouterr().out
    old = out / ".uxcompose-demo" / "old"
    assert "demo.tar.gz is locked (in use)" in said
    assert f"The previous bundle is kept in {old}; the next build puts it back" in said
    assert _snapshot(old) == before
    (app / "requirements.txt").rename(app / "aside.txt")
    assert _package("--archive") == 1  # refused, after the recovery
    assert _snapshot(out) == before
    (app / "aside.txt").rename(app / "requirements.txt")
    assert _package("--archive") == 0
    _assert_pair(out)


class _Killed(BaseException):
    """Nothing in the package code catches it, so nothing cleans up after it."""


def _pair(at: Path, version: str, archive: bool) -> None:
    (at / "demo").mkdir(parents=True)
    (at / "demo" / "a.txt").write_text(version, encoding="utf-8")
    if archive:
        (at / "demo.tar.gz").write_text(version, encoding="utf-8")


@pytest.mark.parametrize("stray", [False, True], ids=["clean", "stray"])
@pytest.mark.parametrize(("had", "makes"), [("pair", True), ("pair", False), ("folder", True), ("nothing", True)])
def test_a_kill_at_any_file_operation_ends_with_a_whole_pair(tmp_path, monkeypatch, had, makes, stray):
    """Swap, killed before every file operation; then its recovery, killed before every one; then a recovery that ends."""
    import ux_compose.cli.package as package

    left = [0]
    folders: list[Path] = []

    def counted(real):
        def call(*args, **kwargs):
            if not left[0]:
                raise _Killed
            left[0] -= 1
            done = real(*args, **kwargs)
            if stray:  # Finder writes one into any folder, at any time
                for folder in folders:
                    if folder.is_dir():
                        (folder / ".DS_Store").write_bytes(b"x")
            return done

        return call

    def killed(step, at: int) -> bool:
        with monkeypatch.context() as patched:
            for op in ("replace", "mkdir", "unlink", "rmdir"):
                patched.setattr(os, op, counted(getattr(os, op)))
            left[0] = at
            try:
                step()
            except _Killed:
                return True
        return False

    def run(kills: tuple[int, int]) -> tuple[bool, bool]:
        out = tmp_path / "-".join(map(str, kills))
        out.mkdir()
        if had != "nothing":
            _pair(out, "old", had == "pair")
        work = out / ".uxcompose-demo"
        _pair(work / "new", "new", makes)
        folders[:] = [work / part for part in ("new", "old", "done", "undone")]
        cut = killed(lambda: package._swap(out, "demo"), kills[0])
        cut_again = killed(lambda: package._settle(out, "demo"), kills[1])
        package._settle(out, "demo")
        found = {p.relative_to(out).as_posix(): p.read_text(encoding="utf-8") for p in out.rglob("*") if p.is_file()}
        old = {"nothing": {}, "folder": {"demo/a.txt": "old"}, "pair": {"demo/a.txt": "old", "demo.tar.gz": "old"}}[had]
        new = {"demo/a.txt": "new", **({"demo.tar.gz": "new"} if makes else {})}
        assert found == (old if cut else new), kills
        assert not work.exists(), kills
        return cut, cut_again

    first = 0
    while True:
        second = 0
        while (ended := run((first, second)))[1]:
            second += 1
        if not ended[0]:
            break
        first += 1
    assert first >= 4  # it did kill the swap


def test_a_stray_file_does_not_undo_a_finished_build(app, monkeypatch):
    """macOS writes .DS_Store into any folder: the commit was an rmdir, which that file blocks."""
    import ux_compose.cli.package as package

    assert _package("--archive") == 0
    _new_version(app)
    out, real = app / "dist", os.replace

    def replace(src, dst):
        real(src, dst)
        if Path(dst) == out / "demo.tar.gz":  # the last rename before the commit
            (Path(src).parent / ".DS_Store").write_bytes(b"x")

    monkeypatch.setattr(package.os, "replace", replace)
    assert _package("--archive") == 0
    _assert_pair(out)
    assert (out / "demo" / "routes" / "new.py").is_file()


def test_a_stray_file_does_not_block_the_undo_or_later_builds(app, capsys, monkeypatch):
    import ux_compose.cli.package as package

    assert _package("--archive") == 0
    out = app / "dist"
    before = _snapshot(out)
    _new_version(app)
    real = os.replace

    def replace(src, dst):
        if Path(src) == out / ".uxcompose-demo" / "new" / "demo.tar.gz":
            (out / ".uxcompose-demo" / "old" / ".DS_Store").write_bytes(b"x")
            raise PermissionError(13, "in use", str(src))
        real(src, dst)

    with monkeypatch.context() as patched:
        patched.setattr(package.os, "replace", replace)
        patched.setattr(package.time, "sleep", lambda s: None)
        assert _package("--archive") == 1
    assert "demo.tar.gz is locked (in use)" in capsys.readouterr().out
    assert _snapshot(out) == before
    assert _package("--archive") == 0
    _assert_pair(out)


@pytest.mark.parametrize("kind", [pytest.param("symlink", marks=needs_symlinks), pytest.param("junction", marks=windows_only)])
@pytest.mark.parametrize("planted", ["new", "old", "old/demo", "undone"])
def test_a_link_planted_in_the_work_folder_moves_nothing(app, tmp_path, capsys, kind, planted):
    """A cloned repo can carry dist/.uxcompose-demo/ with a link: the undo moved folders through it."""
    assert _package() == 0
    out, elsewhere = app / "dist", tmp_path / "elsewhere"
    _write(elsewhere, {"demo/mine.txt": "mine"})
    work = out / ".uxcompose-demo"
    for part in ("new", "old"):
        if part != planted:
            (work / part).mkdir(parents=True)
    link = work / planted
    if kind == "junction":
        _junction(link, elsewhere)
    else:
        link.symlink_to(elsewhere, target_is_directory=True)
    before, theirs = _tree(out / "demo"), _tree(elsewhere)
    capsys.readouterr()
    assert _package() == 1
    assert f"[FAIL] package: {link} is a link, which uxcompose never makes; delete it" in capsys.readouterr().out
    assert _tree(out / "demo") == before
    assert _tree(elsewhere) == theirs == {"demo/mine.txt"}


@needs_symlinks
def test_an_archive_link_without_its_target_moves_with_its_bundle(tmp_path):
    import ux_compose.cli.package as package

    _pair(tmp_path, "old", False)
    live, work = tmp_path / "demo.tar.gz", tmp_path / ".uxcompose-demo"
    live.symlink_to(tmp_path / "gone.tar.gz")
    _pair(work / "new", "new", False)
    package._swap(tmp_path, "demo")
    assert not live.is_symlink()  # it belonged to the replaced bundle
    (work / "done").rename(work / "new")  # as if killed right before the commit
    package._settle(tmp_path, "demo")
    assert live.is_symlink()
    assert (tmp_path / "demo" / "a.txt").read_text(encoding="utf-8") == "old"


@needs_symlinks
def test_a_live_archive_that_is_a_link_is_put_back(app, tmp_path, monkeypatch):
    """The owner may link the archive elsewhere: the undo moves the link itself, so it is not refused."""
    import ux_compose.cli.package as package

    assert _package("--archive") == 0
    live, real = app / "dist" / "demo.tar.gz", os.replace
    live.replace(tmp_path / "kept.tar.gz")
    live.symlink_to(tmp_path / "kept.tar.gz")

    def replace(src, dst):
        if Path(src).parent.name == "new":
            raise PermissionError(13, "in use", str(src))
        real(src, dst)

    monkeypatch.setattr(package.os, "replace", replace)
    monkeypatch.setattr(package.time, "sleep", lambda s: None)
    assert _package("--archive") == 1
    assert live.is_symlink() and live.is_file()
    assert (app / "dist" / "demo" / "MANIFEST.json").is_file()


def test_a_leftover_temp_archive_does_not_block_a_build(app):
    assert _package("--archive") == 0
    (app / "dist" / ".uxcompose-f0r_e4gj").write_bytes(b"half an archive")
    assert _package("--archive") == 0


def test_a_work_folder_name_under_routes_is_still_checked(app, capsys):
    """routes/ is served whatever the folder is called; no build writes its work folder there."""
    bad = app / "routes" / ".uxcompose-x" / "page.py"
    bad.parent.mkdir()
    bad.write_text("import ux_channel\n", encoding="utf-8")
    assert main(["doctor", "."]) == 1
    assert "page.py" in capsys.readouterr().out
    assert _package() == 1


def test_a_leftover_work_folder_is_not_app_source(app, capsys):
    """Neither for doctor nor for a bundle written to another --out."""
    _write(app, {"dist/.uxcompose-dead/new/demo/document.py": "from ux_dom import Document\n\ndocument = Document(head=[], body=[])\n"})
    assert _package("--out", "dist2") == 0
    assert "dist/.uxcompose-dead/" in _excluded(capsys.readouterr().out)
    assert _tree(app / "dist2" / "demo") == SOURCE | GENERATED


def test_a_lock_file_that_cannot_be_opened_is_not_another_build(app, capsys):
    """Waiting does not help, so the message does not say to wait."""
    (app / "dist" / ".uxcompose-.lock").mkdir(parents=True)
    assert _package() == 1
    said = capsys.readouterr().out
    assert f"[FAIL] package: cannot open the lock file {app / 'dist' / '.uxcompose-.lock'} (" in said
    assert "another uxcompose build" not in said


def test_a_disk_without_locks_is_not_another_build(app, capsys, monkeypatch):
    import errno

    def refuse(*args):
        raise OSError(errno.ENOLCK, "No locks available")

    if sys.platform == "win32":
        import msvcrt

        monkeypatch.setattr(msvcrt, "locking", refuse)
    else:
        import fcntl

        monkeypatch.setattr(fcntl, "flock", refuse)
    assert _package() == 1
    said = capsys.readouterr().out
    assert f"[FAIL] package: cannot lock {app / 'dist'} (No locks available)\n" in said


@pytest.mark.parametrize("name", ["x.tar.gz", "X.TAR.GZ", "demo.", "demo.."])
def test_a_name_that_is_another_file_is_refused(app, capsys, name):
    """x.tar.gz is the archive of x, and Windows writes demo. as demo."""
    assert _package("--name", name) == 1
    assert f"[FAIL] package: --name {name!r} must be one plain path segment" in capsys.readouterr().out
    assert not (app / "dist").exists()


def test_a_bundle_folder_named_like_the_archive_is_kept(app, capsys):
    """An earlier version could write a bundle folder called x.tar.gz."""
    assert _package("--name", "x") == 0
    kept = app / "dist" / "x.tar.gz"
    (app / "dist" / "x").rename(kept)
    capsys.readouterr()
    assert _package("--archive", "--name", "x") == 1
    assert "x.tar.gz is a folder, not the archive of x" in capsys.readouterr().out
    assert (kept / "MANIFEST.json").is_file()


def test_a_second_build_into_the_same_out_is_refused(app, capsys, monkeypatch):
    """Otherwise the first to fail could put back an older bundle over the one the other just finished."""
    import ux_compose.cli.package as package

    real, second = package._check_staged, []

    def meanwhile(staged, entry, warnings):
        if not second:
            second.append(None)
            second[:] = _package("--archive"), _package("--archive")
        return real(staged, entry, warnings)

    monkeypatch.setattr(package, "_check_staged", meanwhile)
    assert _package("--archive") == 0
    assert second == [1, 1]
    said = capsys.readouterr().out
    assert f"[FAIL] package: cannot lock {app / 'dist'} (" in said
    assert "another uxcompose build is writing there" in said
    assert said.count("another uxcompose build") == 2
    _assert_pair(app / "dist")
    assert _package("--archive") == 0  # released


@windows_only
def test_a_running_bundle_is_not_replaced(app, capsys):
    """The real lock: a process whose cwd is the old bundle."""
    assert _package() == 0
    before = _snapshot(app / "dist")
    proc = subprocess.Popen([sys.executable, "-c", "input()"], cwd=app / "dist" / "demo", stdin=subprocess.PIPE)
    try:
        assert _package() == 1
    finally:
        proc.communicate(b"\n")
    assert f"{app / 'dist' / 'demo'} is locked (" in capsys.readouterr().out
    assert _snapshot(app / "dist") == before
    assert _package() == 0


def test_a_read_only_source_file_does_not_block_the_next_build(app):
    """Windows cannot delete a read-only file: the bundle's copy is writable, the source keeps its mode."""
    source = app / "settings.py"
    source.chmod(0o444)
    mode = source.stat().st_mode
    for _ in range(2):
        assert _package() == 0
        assert (app / "dist" / "demo" / "settings.py").stat().st_mode & 0o200
    assert source.stat().st_mode == mode
    assert [p.name for p in (app / "dist").iterdir()] == ["demo"]


def test_an_old_bundle_that_cannot_be_deleted_is_a_warning(app, capsys, monkeypatch):
    import ux_compose.cli.package as package

    assert _package() == 0
    monkeypatch.setattr(package.shutil, "rmtree", lambda path, ignore_errors: None)
    assert _package() == 0
    assert "WARNING: could not delete the replaced bundle" in capsys.readouterr().out


@pytest.mark.parametrize("locked", ["demo", "demo.tar.gz"])
def test_a_briefly_locked_rename_is_retried(app, monkeypatch, locked):
    """Windows: a scanner or indexer holding a fresh file makes the rename raise PermissionError for a moment."""
    import ux_compose.cli.package as package

    real, calls = os.replace, []

    def flaky(src, dst):
        if Path(dst).name == locked:
            calls.append(src)
            if len(calls) == 1:
                raise PermissionError(13, "The process cannot access the file", str(src))
        return real(src, dst)

    monkeypatch.setattr(package.os, "replace", flaky)
    assert _package("--archive") == 0
    assert len(calls) == 2
    assert {p.name for p in (app / "dist").iterdir()} == {"demo", "demo.tar.gz"}


def test_package_hint_is_one_command_per_line(app, capsys):
    assert _package() == 0
    out = capsys.readouterr().out
    assert "&&" not in out and "UX_CHANNEL_SECRET=" not in out
    assert "  pip install -r requirements.txt\n" in out
    assert out.rstrip().endswith("  ./run.sh   # Windows: see README.RUN.txt")
    hint = out[out.index("Run:\n") + 5 :]
    assert subprocess.run(["sh", "-n"], input=hint.encode(), check=False).returncode == 0
    readme = (app / "dist" / "demo" / "README.RUN.txt").read_text(encoding="utf-8")
    assert "\n  uvicorn app:app --app-dir . --reset-contextvars --port 8080\n" in readme


@pytest.mark.parametrize("folder", ["my app", "it's", "$(exit 3) `x`", "a 'b' $HOME", "“q” $x ‘y’", "a[1]", "$x [1]"])
def test_a_printed_path_is_pasteable_and_never_expands(tmp_path, folder):
    from ux_compose.scaffold import cd_command

    (tmp_path / folder).mkdir()
    (tmp_path / folder / "here.txt").write_text("found", encoding="utf-8")
    cd = f"{cd_command(tmp_path / folder)}\n"
    shells = [["sh", "-c", cd + "cat here.txt"]]
    if sys.platform == "win32":
        if "'" in folder and "$" in folder or "‘" in folder or "[" in folder:
            shells = []  # written for PowerShell: sh has no doubled quote and no -LiteralPath
        shells.append(["powershell", "-NoProfile", "-Command", cd + "Get-Content here.txt"])
    for argv in shells:
        proc = subprocess.run(argv, check=False, capture_output=True, text=True, encoding="utf-8", errors="replace")
        assert proc.stdout.strip() == "found", (argv, proc.stderr)


def _write(root: Path, files: dict[str, str]) -> None:
    for rel, text in files.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(text, encoding="utf-8")


@pytest.mark.real_smoke_import
def test_ships_every_python_module_and_imports_from_the_bundle(app, capsys):
    """lib/, a nested package and relative imports: the bundle imports alone."""
    _write(
        app,
        {
            "lib/__init__.py": "from .sub import deep\nVALUE = deep.VALUE\n",
            "lib/sub/__init__.py": "",
            "lib/sub/deep.py": "from ..helpers import double\nVALUE = double(21)\n",
            "lib/helpers.py": "def double(x):\n    return 2 * x\n",
            "util.py": "NAME = 'util'\n",
        },
    )
    settings = app / "settings.py"
    settings.write_text(
        settings.read_text(encoding="utf-8") + "\nfrom lib import VALUE\nfrom util import NAME\nassert VALUE == 42\n",
        encoding="utf-8",
    )
    assert _package() == 0
    out = capsys.readouterr().out
    assert "[OK  ] package: dist/demo" in out
    bundle = app / "dist" / "demo"
    assert {"lib/__init__.py", "lib/sub/__init__.py", "lib/sub/deep.py", "lib/helpers.py", "util.py"} <= _tree(bundle)


@pytest.mark.real_smoke_import
def test_refuses_a_bundle_that_cannot_import_alone(app, capsys):
    """The smoke import runs with -I from the bundle dir: no source root on sys.path."""
    _write(app, {"lib/__init__.py": "", "lib/data.yaml": "x: 1\n"})
    settings = app / "settings.py"
    settings.write_text(
        settings.read_text(encoding="utf-8")
        + "\nDATA = (Path(__file__).resolve().parent / 'lib' / 'data.yaml').read_text()\n",
        encoding="utf-8",
    )
    assert _package() == 1
    out = capsys.readouterr().out
    assert "[FAIL] package: import app:app from the bundle alone failed: FileNotFoundError: " in out
    assert f"No such file or directory: {str(Path('lib/data.yaml'))!r}" in out  # the bundle copy's path is cut
    assert not (app / "dist").exists()


@pytest.mark.real_smoke_import
def test_import_failure_reason_survives_undecodable_output(app, capsys):
    """Bytes the locale cannot decode killed the pipe reader, and the app's reason with it."""
    (app / "settings.py").write_text(
        "import os\nos.write(2, bytes([0x81, 0xFF, 10]))\nraise RuntimeError('café →')\n", encoding="utf-8"
    )
    assert _package() == 1
    assert "from the bundle alone failed: RuntimeError: café →" in capsys.readouterr().out


@pytest.mark.parametrize(
    "stray",
    [
        ("routes/pyvenv.cfg", "home = /usr/bin"),
        ("routes/MANIFEST.json", '{"generator": "uxcompose build --package", "files": []}'),
    ],
)
def test_a_stray_venv_or_bundle_marker_does_not_hide_a_source_dir(app, capsys, stray):
    _write(app, {stray[0]: stray[1]})
    assert _package() == 0
    out = capsys.readouterr().out
    assert "routes/" not in _excluded(out)
    tree = _tree(app / "dist" / "demo")
    assert "routes/hello.py" in tree
    assert (stray[0] in _excluded(out)) != (stray[0] in tree)  # an ordinary file: shipped or listed


def test_replaces_a_bundle_that_ran_but_not_one_holding_user_files(app, tmp_path, capsys):
    out_dir = str(tmp_path / "out")
    assert _package("--out", out_dir) == 0
    bundle = tmp_path / "out" / "demo"
    (bundle / "__pycache__").mkdir()
    (bundle / "__pycache__" / "app.cpython-314.pyc").write_bytes(b"x")
    (bundle / "assets" / "static" / "file" / "js").mkdir(parents=True)
    assert _package("--out", out_dir) == 0
    (bundle / ".env").write_text("SECRET=1", encoding="utf-8")
    assert _package("--out", out_dir) == 1
    out = capsys.readouterr().out
    assert f"{bundle.as_posix()} holds .env: not written by uxcompose, so it is not replaced" in out
    assert (bundle / ".env").read_text(encoding="utf-8") == "SECRET=1"
    (bundle / ".env").unlink()
    (bundle / "routes" / "hello.py").write_text("# edited", encoding="utf-8")
    assert _package("--out", out_dir) == 1
    assert (bundle / "routes" / "hello.py").read_text(encoding="utf-8") == "# edited"


def test_rebuilt_from_scratch(app):
    assert _package() == 0
    (app / "routes" / "hello.py").write_text("# v2\n" + (app / "routes" / "hello.py").read_text(encoding="utf-8"), encoding="utf-8")
    (app / "util.py").write_text("X = 1\n", encoding="utf-8")
    assert _package() == 0
    bundle = app / "dist" / "demo"
    assert (bundle / "routes" / "hello.py").read_text(encoding="utf-8").startswith("# v2\n")
    (app / "util.py").unlink()
    assert _package() == 0
    assert not (bundle / "util.py").exists()


def test_an_edited_bundle_inside_the_app_is_source_again(app, capsys):
    """Not a pristine bundle: doctor scans it, and the dual Document fails the build."""
    (app / "document.py").write_text("from ux_dom import Document\n\ndocument = Document(head=[], body=[])\n", encoding="utf-8")
    assert _package() == 0
    (app / "dist" / "demo" / "notes.txt").write_text("mine", encoding="utf-8")
    assert _package() == 1
    out = capsys.readouterr().out
    assert "[FAIL] doctor: ok=False" in out
    assert "dual-Document" in out
    assert (app / "dist" / "demo" / "notes.txt").read_text(encoding="utf-8") == "mine"


def test_package_without_archive_drops_an_older_archive(app):
    assert main(["build", "--skip-tailwind", "--archive"]) == 0
    assert _package() == 0
    assert not (app / "dist" / "demo.tar.gz").exists()


def test_out_and_name(app, tmp_path):
    assert _package("--out", str(tmp_path / "out"), "--name", "shop") == 0
    assert (tmp_path / "out" / "shop" / "app.py").is_file()
    assert not (app / "dist").exists()


def test_run_sh(app):
    assert _package() == 0
    run_sh = app / "dist" / "demo" / "run.sh"
    assert os.access(run_sh, os.X_OK)
    for rel in GENERATED:  # LF on every OS: sh rejects "\r", and the archive is the same bytes everywhere
        assert b"\r" not in (run_sh.parent / rel).read_bytes(), rel
    text = run_sh.read_text(encoding="utf-8")
    assert 'exec uvicorn app:app --app-dir . --reset-contextvars --host "$HOST" --port "$PORT"' in text
    assert "secret_readiness" in text
    assert "PYTHONPATH" not in text
    assert subprocess.run(["sh", "-n", str(run_sh)], check=False).returncode == 0


@pytest.mark.skipif(sys.platform == "win32", reason="run.sh runs python3 under a POSIX sh; the bundle ships no Windows launcher")
def test_run_sh_refuses_missing_secret_in_one_line(app):
    assert _package() == 0
    env = {k: v for k, v in os.environ.items() if k not in ("UX_CHANNEL_SECRET", "DEBUG")}
    env["PATH"] = f"{Path(sys.executable).parent}{os.pathsep}{env['PATH']}"
    proc = subprocess.run(
        ["sh", str(app / "dist" / "demo" / "run.sh")], check=False, env=env, capture_output=True, text=True, timeout=60
    )
    assert proc.returncode == 1
    assert proc.stderr.startswith("Channel secret refused: attach() requires UX_CHANNEL_SECRET")
    assert len(proc.stderr.strip().splitlines()) == 1
    assert "Traceback" not in proc.stderr


def test_manifest(app):
    assert _package() == 0
    bundle = app / "dist" / "demo"
    raw = (bundle / "MANIFEST.json").read_text(encoding="utf-8")
    manifest = json.loads(raw)

    def strings(node):
        if isinstance(node, dict):
            for k, v in node.items():
                yield k
                yield from strings(v)
        elif isinstance(node, list):
            for v in node:
                yield from strings(v)
        elif isinstance(node, str):
            yield node

    absolute = [s for s in strings(manifest) if s.startswith("/") or re.match(r"^[A-Za-z]:[\\/]", s)]
    assert absolute == []
    assert "source_root" not in manifest
    for rel in GENERATED:
        assert str(app) not in (bundle / rel).read_text(encoding="utf-8")

    assert manifest["generator"] == "uxcompose build --package"
    assert manifest["entrypoint"] == "app:app"
    assert manifest["static_model"] == "single_copy_from_site_packages"
    assert {f["path"] for f in manifest["files"]} == SOURCE
    for f in manifest["files"]:
        data = (bundle / f["path"]).read_bytes()
        assert f["sha256"] == hashlib.sha256(data).hexdigest()
        assert f["bytes"] == len(data)
    resolved = manifest["resolved"]
    assert set(resolved) == {"ux-compose", "ux-dom", "ux-channel", "ux-behavior", "ux-motion"}
    for dist, info in resolved.items():
        assert re.fullmatch(r"[0-9a-f]{40}", info["vcs_commit"]), (dist, info)
        assert info["version"], dist
    line = (bundle / "requirements.txt").read_text(encoding="utf-8").splitlines()[0]
    assert line.endswith("@" + resolved["ux-compose"]["vcs_commit"])


def test_archive_is_one_root_and_byte_identical(app, tmp_path):
    assert main(["build", "--skip-tailwind", "--archive"]) == 0
    tar_path = app / "dist" / "demo.tar.gz"
    first = tar_path.read_bytes()
    with tarfile.open(tar_path) as tf:
        members = tf.getmembers()
    files = {m.name for m in members if m.isfile()}
    assert files == {f"demo/{rel}" for rel in _tree(app / "dist" / "demo")}
    assert {m.name.split("/", 1)[0] for m in members} == {"demo"}
    assert [m.name for m in members] == sorted(m.name for m in members)
    assert {(m.mtime, m.uid, m.gid, m.uname, m.gname) for m in members} == {(0, 0, 0, "", "")}
    for m in members:  # explicit, not the build machine's mode bits (on Windows every file passes X_OK)
        assert m.mode == (0o755 if m.isdir() or m.name == "demo/run.sh" else 0o644), m.name

    # Touch the sources: a second archive is still byte-identical.
    os.utime(app / "app.py", (1, 1))
    assert main(["build", "--skip-tailwind", "--archive"]) == 0
    assert tar_path.read_bytes() == first


@pytest.mark.skipif(sys.platform == "win32", reason="Windows has no exec bit: only run.sh is executable there")
def test_archive_keeps_the_exec_bit_the_folder_bundle_has(app):
    """POSIX: an executable deploy script is executable in the folder bundle and in the archive alike."""
    script = app / "deploy" / "start.sh"
    script.parent.mkdir()
    script.write_text("#!/bin/sh\necho start\n", encoding="utf-8")
    script.chmod(0o755)
    assert main(["build", "--skip-tailwind", "--archive"]) == 0
    assert os.access(app / "dist" / "demo" / "deploy" / "start.sh", os.X_OK)
    with tarfile.open(app / "dist" / "demo.tar.gz") as tf:
        modes = {m.name: m.mode for m in tf.getmembers()}
    assert modes["demo/deploy/start.sh"] == 0o755
    assert modes["demo/app.py"] == 0o644


def test_archive_mtime_from_source_date_epoch(app, monkeypatch):
    monkeypatch.setenv("SOURCE_DATE_EPOCH", "1700000000")
    assert main(["build", "--skip-tailwind", "--archive"]) == 0
    with tarfile.open(app / "dist" / "demo.tar.gz") as tf:
        assert {m.mtime for m in tf.getmembers()} == {1700000000}


def test_deploy_files_copied_only_if_present(app):
    assert main(["deploy", "-p", "docker"]) == 0
    assert main(["deploy", "-p", "render"]) == 0
    assert _package() == 0
    bundle = app / "dist" / "demo"
    assert (bundle / "Dockerfile").read_text(encoding="utf-8") == _DOCKERFILE
    assert {"Dockerfile", ".dockerignore", "render.yaml"} <= _tree(bundle)
    assert not (bundle / "fly.toml").exists()


@pytest.mark.real_smoke_import
def test_refuses_a_failing_build(app, capsys):
    assert main(["build", "--skip-tailwind", "--package", "--app", "nope:app"]) == 1
    out = capsys.readouterr().out
    assert "[FAIL] package: import nope:app from the bundle alone failed: ModuleNotFoundError" in out
    assert "import:" not in out  # --package imports the bundle copy only, not the source too
    assert not (app / "dist").exists()


def test_refuses_missing_requirements(app, capsys):
    (app / "requirements.txt").unlink()
    assert _package() == 1
    out = capsys.readouterr().out
    assert "[FAIL] package: doctor --prod: [FAIL] requirements: requirements.txt missing" in out
    assert not (app / "dist" / "demo").exists()


def test_refuses_unresolvable_requirements(app, capsys):
    req = app / "requirements.txt"
    req.write_text(req.read_text(encoding="utf-8") + "ux-dom>=0.1.0\n", encoding="utf-8")
    assert _package() == 1
    out = capsys.readouterr().out
    assert "[FAIL] package: doctor --prod: [FAIL] requirements: ux-dom (requirements.txt:6) pinned beside ux-compose" in out
    assert not (app / "dist" / "demo").exists()


def test_refuses_a_compose_pin_this_build_did_not_run(app, capsys):
    req = app / "requirements.txt"
    lines = req.read_text(encoding="utf-8").splitlines()
    lines[0] = re.sub(r"@[0-9a-f]{40}$", "@" + "0" * 40, lines[0])
    req.write_text("\n".join(lines) + "\n", encoding="utf-8")
    assert _package() == 1
    out = capsys.readouterr().out
    assert "[FAIL] package: requirements.txt pins " in out
    assert "this build runs" in out
    assert not (app / "dist" / "demo").exists()


_KIT = "ux-components[serve] @ git+https://github.com/bitplorer/ux-components.git@"


@pytest.mark.parametrize(
    "line, installed, brings, ok",
    [
        (_KIT + "a" * 40, "a", None, True),
        (_KIT + "a" * 40, "b", None, False),
        (_KIT + "a" * 40, "a", "c" * 40, False),
        (_KIT + "a" * 40, None, None, False),
        # Lines that hold the right commit and can install something else, or nothing.
        (f"{_KIT}{'a' * 40} ; sys_platform == 'win32'\n{_KIT}{'b' * 40} ; sys_platform != 'win32'", "a", None, False),
        (f"{_KIT}{'a' * 40} ; python_version < '3'", "a", None, False),
        (f"{_KIT}main#{'a' * 40}", "a", None, False),
        (_KIT.replace("[serve]", "") + "a" * 40, "a", None, False),
    ],
)
def test_an_app_that_pins_the_kit_ships_what_this_build_ran(app, tmp_path, capsys, monkeypatch, line, installed, brings, ok):
    """``ux-components`` brings its ux-compose, so its line stands for both."""
    req = app / "requirements.txt"
    ours, *rest = req.read_text(encoding="utf-8").splitlines()
    req.write_text("\n".join([line, *rest]) + "\n", encoding="utf-8")
    if installed:
        record = tmp_path / "site" / "ux_components-0.1.0.dist-info"
        record.mkdir(parents=True)
        commit = brings or ours.rpartition("@")[2]
        (record / "METADATA").write_text(
            f"Metadata-Version: 2.1\nName: ux-components\nVersion: 0.1.0\nRequires-Dist: ux-compose @ git+https://x/c.git@{commit}\n",
            encoding="utf-8",
        )
        origin = {"url": "https://github.com/bitplorer/ux-components.git", "vcs_info": {"commit_id": installed * 40}}
        (record / "direct_url.json").write_text(json.dumps(origin), encoding="utf-8")
        monkeypatch.syspath_prepend(str(record.parent))
    assert _package() == (0 if ok else 1)
    out = capsys.readouterr().out
    assert ("[FAIL] package: requirements.txt pins " in out) is not ok
    if ok:
        manifest = json.loads((app / "dist" / "demo" / "MANIFEST.json").read_text(encoding="utf-8"))
        assert manifest["resolved"]["ux-components"] == {"version": "0.1.0", "vcs_commit": "a" * 40}


def test_refuses_on_doctor_prod_fail_row(app, capsys, monkeypatch):
    # The import step accepts dev mode; doctor --prod does not ship it.
    monkeypatch.delenv("UX_CHANNEL_SECRET")
    monkeypatch.setenv("DEBUG", "1")
    assert _package() == 1
    out = capsys.readouterr().out
    assert "[FAIL] package: doctor --prod: [FAIL] DEBUG: DEBUG='1' is dev mode" in out
    assert not (app / "dist" / "demo").exists()


# --out safety: nothing is written or deleted unless the target is ours.


def _snapshot(path: Path) -> dict[str, bytes]:
    """Every file except the build's own import cache."""
    return {
        p.relative_to(path).as_posix(): p.read_bytes()
        for p in path.rglob("*")
        if p.is_file() and "__pycache__" not in p.parts
    }


@pytest.mark.parametrize(
    "out, name",
    [(".", None), ("..", None), ("/", None), ("~", None), (".", "routes"), ("routes", None), ("assets/x", None)],
)
def test_refuses_out_that_is_the_app_a_parent_or_its_source(app, capsys, monkeypatch, out, name):
    monkeypatch.setenv("HOME", str(app.parent))
    (app / ".git").mkdir()
    (app / ".git" / "HEAD").write_text("ref", encoding="utf-8")
    (app / ".env").write_text("SECRET=1", encoding="utf-8")
    before = _snapshot(app.parent)
    argv = ["--out", os.path.expanduser(out)] + (["--name", name] if name else [])
    assert _package(*argv) == 1
    printed = capsys.readouterr().out
    assert "[FAIL] package: --out " in printed
    assert _snapshot(app.parent) == before


def test_refuses_a_foreign_non_empty_out(app, tmp_path, capsys):
    foreign = tmp_path / "foreign"
    (foreign / "demo").mkdir(parents=True)
    (foreign / "demo" / "keep.txt").write_text("mine", encoding="utf-8")
    (foreign / "other.txt").write_text("mine", encoding="utf-8")
    assert _package("--out", str(foreign)) == 1
    out = capsys.readouterr().out
    assert "is not a dedicated bundle directory (it holds demo, other.txt)" in out
    assert (foreign / "demo" / "keep.txt").read_text(encoding="utf-8") == "mine"


def test_refuses_a_foreign_dir_with_the_bundle_name(app, tmp_path, capsys):
    out = tmp_path / "out"
    (out / "demo").mkdir(parents=True)
    (out / "demo" / "MANIFEST.json").write_text('{"name": "demo"}', encoding="utf-8")
    assert _package("--out", str(out)) == 1
    assert "not a dedicated bundle directory (it holds demo)" in capsys.readouterr().out
    assert (out / "demo" / "MANIFEST.json").is_file()


@needs_symlinks
def test_refuses_a_symlinked_out_to_the_app_or_a_foreign_dir(app, tmp_path, capsys):
    (tmp_path / "to-parent").symlink_to(app.parent, target_is_directory=True)
    assert _package("--out", str(tmp_path / "to-parent")) == 1
    assert "is the app directory or one of its parents" in capsys.readouterr().out
    foreign = tmp_path / "foreign"
    foreign.mkdir()
    (foreign / "x.txt").write_text("x", encoding="utf-8")
    (tmp_path / "to-foreign").symlink_to(foreign, target_is_directory=True)
    assert _package("--out", str(tmp_path / "to-foreign")) == 1
    assert "not a dedicated bundle directory (it holds x.txt)" in capsys.readouterr().out
    assert sorted(p.name for p in foreign.iterdir()) == ["x.txt"]


@needs_symlinks
def test_refuses_a_symlink_inside_out(app, tmp_path, capsys):
    assert _package("--out", str(tmp_path / "out")) == 0
    (tmp_path / "out" / "elsewhere").symlink_to(app, target_is_directory=True)
    assert _package("--out", str(tmp_path / "out")) == 1
    assert "it holds elsewhere" in capsys.readouterr().out
    assert (app / "app.py").is_file()


@pytest.mark.parametrize("name", ["../x", "a/b", ".", "..", "", ".hidden"])
def test_refuses_a_name_that_is_not_one_segment(app, capsys, name):
    assert _package("--name", name) == 1
    assert "must be one plain path segment" in capsys.readouterr().out
    assert not (app / "dist").exists()


def test_replaces_only_its_own_bundles_and_keeps_siblings(app, tmp_path):
    out = tmp_path / "out"
    assert _package("--out", str(out), "--name", "a") == 0
    assert main(["build", "--skip-tailwind", "--archive", "--out", str(out), "--name", "b"]) == 0
    assert _package("--out", str(out), "--name", "a") == 0
    assert sorted(p.name for p in out.iterdir()) == ["a", "b", "b.tar.gz"]


def test_a_refused_build_creates_no_out_dir(app, capsys):
    (app / "requirements.txt").unlink()
    assert _package() == 1
    assert not (app / "dist").exists()


def test_custom_out_inside_app_does_not_break_the_next_build(app):
    """doctor skips a bundle by its MANIFEST marker, not by the dir name."""
    assert main(["build", "--skip-tailwind", "--archive", "--out", "out", "--name", "shop"]) == 0
    assert main(["build", "--skip-tailwind", "--archive", "--out", "out", "--name", "shop"]) == 0


def test_bad_source_date_epoch_is_one_line(app, capsys, monkeypatch):
    monkeypatch.setenv("SOURCE_DATE_EPOCH", "soon")
    assert main(["build", "--skip-tailwind", "--archive"]) == 1
    assert "[FAIL] package: SOURCE_DATE_EPOCH must be a non-negative integer, got 'soon'" in capsys.readouterr().out


def test_refuses_requirement_includes(app, capsys):
    (app / "base.txt").write_text("fastapi\n", encoding="utf-8")
    req = app / "requirements.txt"
    req.write_text(req.read_text(encoding="utf-8").replace("fastapi\n", "-r base.txt\n"), encoding="utf-8")
    assert _package() == 1
    assert "requirements.txt includes other files (-r / -c)" in capsys.readouterr().out


def test_dirty_checkout_warns_loudly(app, capsys, monkeypatch):
    from ux_compose.cli import package

    monkeypatch.setattr(package, "_dirty_checkout", lambda: "/src/ux-compose")
    assert _package() == 0
    out = capsys.readouterr().out
    assert "  WARNING: the ux-compose checkout /src/ux-compose has uncommitted changes." in out
    assert "matches no commit" in out


# --- #131: follow-ups from the #130 review -----------------------------------


@pytest.mark.real_smoke_import
@pytest.mark.parametrize("where", ["import", "sync startup"])
def test_a_blocked_import_or_sync_startup_is_one_line(app, capsys, monkeypatch, where):
    """asyncio cannot time a blocking call, so the subprocess timeout fires: no traceback."""
    import ux_compose.cli.package as package

    monkeypatch.setattr(package, "IMPORT_TIMEOUT", 2.0)
    block = "import time\ntime.sleep(30)\n"
    if where == "sync startup":
        block = (
            "_served = app\n\n\nasync def app(scope, receive, send):\n"
            "    if scope['type'] == 'lifespan':\n        await receive()\n"
            "        import time\n        time.sleep(30)\n"
            "    await _served(scope, receive, send)\n"
        )
    (app / "app.py").write_text((app / "app.py").read_text(encoding="utf-8") + "\n" + block, encoding="utf-8")
    want = (
        "[FAIL] package: import app:app and its ASGI startup from the bundle alone did not finish "
        "within 2s; a blocking call at import time or in a sync startup handler?"
    )
    for argv in (["build", "--check"], ["build", "--skip-tailwind", "--skip-import", "--package"]):
        assert main(argv) == 1
        out = capsys.readouterr().out
        assert want in out.splitlines()[-3], out
        assert "Traceback" not in out


def test_a_blocked_import_in_a_plain_build_is_one_line(app, capsys, monkeypatch):
    import ux_compose.cli.package as package

    monkeypatch.setattr(package, "IMPORT_TIMEOUT", 2.0)
    with (app / "app.py").open("a", encoding="utf-8") as src:
        src.write("\nimport threading\nthreading.Event().wait()\n")
    assert main(["build", "--skip-tailwind"]) == 1
    out = capsys.readouterr().out
    assert "[FAIL] import:app:app: did not finish within 2s; a blocking call at import time?" in out


def test_a_planted_venv_does_not_hide_a_source_dir(app, capsys):
    """routes/pyvenv.cfg + routes/bin/python made routes/ a venv: skipped by doctor and the bundle."""
    _write(app, {"routes/pyvenv.cfg": "home = /usr/bin", "routes/bin/python": "", "routes/evil.py": "import ux_channel\n"})
    assert main(["doctor", "."]) == 1
    assert "evil.py" in capsys.readouterr().out
    assert _package() == 1
    out = capsys.readouterr().out
    assert "Isolation violation" in out and "evil.py" in out
    assert not (app / "dist").exists()
    (app / "routes" / "evil.py").unlink()
    assert _package() == 0
    out = capsys.readouterr().out
    assert {"routes/pyvenv.cfg", "routes/bin/python"} <= set(_excluded(out))
    assert "routes/hello.py" in _tree(app / "dist" / "demo")


def test_a_bundle_holding_user_files_names_them(app, capsys):
    assert _package() == 0
    bundle = app / "dist" / "demo"
    (bundle / ".env").write_text("SECRET=1", encoding="utf-8")
    (bundle / ".venv" / "bin").mkdir(parents=True)
    (bundle / ".venv" / "pyvenv.cfg").write_text("home = /usr/bin", encoding="utf-8")
    (bundle / "routes" / "hello.py").write_text("# edited", encoding="utf-8")
    assert _package() == 1
    out = capsys.readouterr().out
    assert (
        "dist/demo holds .env, .venv/, routes/hello.py (changed): not written by uxcompose, "
        "so it is not replaced; move them out or pick another --out"
    ) in out
    assert (bundle / ".env").is_file() and (bundle / ".venv").is_dir()
    readme = " ".join((bundle / "README.RUN.txt").read_text(encoding="utf-8").split())
    assert "Keep a .venv in a copy of this directory or an unpacked archive, not here" in readme


def test_refuses_a_hardlinked_file(app, capsys):
    """A hardlink is the same file under another name: a copied file must have one link."""
    (app / ".env").write_text("SECRET=1", encoding="utf-8")
    os.link(app / ".env", app / "routes" / "env.txt")
    assert _package() == 1
    assert "[FAIL] package: refusing to bundle: routes/env.txt (hardlinked, 2 links)" in capsys.readouterr().out
    assert not (app / "dist").exists()


@pytest.mark.real_smoke_import
def test_package_imports_the_app_once(app, capsys, monkeypatch, tmp_path):
    """--package skips the source-tree import: the bundle import is the stricter one."""
    count = tmp_path / "imports"
    monkeypatch.setenv("UXC_COUNT", str(count))
    (app / "app.py").write_text(
        (app / "app.py").read_text(encoding="utf-8")
        + "\nimport os\nwith open(os.environ['UXC_COUNT'], 'a') as _f:\n    _f.write('x')\n",
        encoding="utf-8",
    )
    assert _package() == 0, capsys.readouterr().out
    assert count.read_text() == "x"
