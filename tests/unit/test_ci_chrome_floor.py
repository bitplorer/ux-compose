"""CI and the browser tests refuse a Chrome older than 155.

Both call ``scripts/chrome_floor.py``. 155 and 156 pass. 154, 99, a
version with no digits, a broken binary, and a missing binary each
exit non-zero.
"""
from __future__ import annotations

import os
import re
import stat
import subprocess
import sys
from pathlib import Path

import pytest

from scripts import chrome_floor

_ROOT = Path(__file__).resolve().parents[2]
_SCRIPT = _ROOT / "scripts" / "chrome_floor.py"
_CI = _ROOT / ".github" / "workflows" / "ci.yml"
sh_fakes = pytest.mark.skipif(
    sys.platform == "win32", reason="the fake Chrome binaries are #!/bin/sh scripts, which Windows cannot exec"
)


def _fake(tmp_path: Path, name: str, body: str) -> Path:
    path = tmp_path / name
    path.write_text(body, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IEXEC)
    return path


def _run(binary: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(_SCRIPT), str(binary)],
        capture_output=True,
        text=True,
        check=False,
    )


def test_ci_calls_the_chrome_floor_script():
    text = _CI.read_text(encoding="utf-8")
    assert "scripts/chrome_floor.py" in text


@sh_fakes
def test_chrome_floor_accepts_155_and_156(tmp_path: Path):
    for major in (155, 156):
        binary = _fake(
            tmp_path,
            f"chrome-{major}",
            "#!/bin/sh\n"
            f"echo \"Google Chrome {major}.0.0.0\"\n",
        )
        result = _run(binary)
        assert result.returncode == 0, result.stderr
        assert f"Chrome major: {major}" in result.stdout


@sh_fakes
def test_chrome_floor_rejects_old_broken_and_missing(tmp_path: Path):
    cases = {
        "154": _fake(tmp_path, "chrome-154", "#!/bin/sh\necho \"Google Chrome 154.0.0.0\"\n"),
        "99": _fake(tmp_path, "chrome-99", "#!/bin/sh\necho \"Google Chrome 99.0.0.0\"\n"),
        "no-digits": _fake(tmp_path, "chrome-words", "#!/bin/sh\necho \"Google Chrome\"\n"),
        "broken": _fake(tmp_path, "chrome-broken", "#!/bin/sh\nexit 3\n"),
    }
    for name, binary in cases.items():
        result = _run(binary)
        assert result.returncode != 0, name
    missing = _run(tmp_path / "chrome-missing")
    assert missing.returncode != 0


def test_chrome_is_found_on_path_first(monkeypatch):
    monkeypatch.setattr(chrome_floor.shutil, "which", lambda name: f"/bin/{name}")
    assert chrome_floor.find_chrome() == "/bin/google-chrome"


@pytest.mark.parametrize("variable", ["ProgramFiles", "ProgramFiles(x86)", "LocalAppData"])
def test_chrome_is_found_where_windows_installs_it(monkeypatch, tmp_path: Path, variable):
    monkeypatch.setattr(chrome_floor.shutil, "which", lambda name: None)
    monkeypatch.setattr(chrome_floor.sys, "platform", "win32")
    for name in ("ProgramFiles", "ProgramFiles(x86)", "LocalAppData"):
        monkeypatch.setenv(name, str(tmp_path / "empty"))
    monkeypatch.setenv(variable, str(tmp_path))
    assert chrome_floor.find_chrome() is None
    binary = tmp_path / "Google" / "Chrome" / "Application" / "chrome.exe"
    binary.parent.mkdir(parents=True)
    binary.touch()
    assert chrome_floor.find_chrome() == str(binary)


@pytest.mark.skipif(sys.platform != "win32", reason="the version inside an .exe file")
def test_windows_version_comes_from_the_file(tmp_path: Path):
    # Every Windows has this file, with a version, and it cannot be started.
    old = _run(Path(os.environ["SystemRoot"], "System32", "kernel32.dll"))
    assert old.returncode != 0
    assert re.search(r"Chrome \d+ is below 155", old.stderr), old.stderr
    without = tmp_path / "it's no [chrome].exe"
    without.touch()
    assert "no major number" in _run(without).stderr
    assert _run(tmp_path / "missing.exe").returncode != 0
