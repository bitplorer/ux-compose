"""Fail unless Chrome's major version is at least 155.

CI and the browser tests call this script. Without an argument it checks
the Chrome that ``find_chrome`` finds.
A missing binary, a broken binary, a version with no digits, and a
major below 155 exit non-zero.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path


def find_chrome() -> str | None:
    """Chrome on ``PATH``, else where its installer puts it on Windows and macOS."""
    found = shutil.which("google-chrome") or shutil.which("google-chrome-stable")
    if found:
        return found
    if sys.platform == "win32":
        roots = (os.environ.get(name) for name in ("ProgramFiles", "ProgramFiles(x86)", "LocalAppData"))
        places = [Path(root, "Google/Chrome/Application/chrome.exe") for root in roots if root]
    else:
        places = [Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")]
    return next((str(place) for place in places if place.is_file()), None)


def _version(binary: str) -> str:
    if sys.platform != "win32":
        return subprocess.check_output([binary, "--version"], text=True, stderr=subprocess.STDOUT)
    # Read from the file: not every chrome.exe knows --version, and one that does not opens a window.
    return subprocess.check_output(
        ["powershell", "-NoProfile", "-Command",
         "(Get-Item -LiteralPath $env:CHROME_FLOOR_FILE -ErrorAction Stop).VersionInfo.ProductVersion"],
        text=True, stderr=subprocess.STDOUT, env={**os.environ, "CHROME_FLOOR_FILE": binary},
    )


def main(argv: list[str]) -> int:
    binary = argv[1] if len(argv) > 1 else find_chrome()
    if binary is None:
        print("Chrome is not on PATH and not in its usual install place", file=sys.stderr)
        return 1
    try:
        text = _version(binary)
    except (OSError, subprocess.CalledProcessError) as exc:
        print(f"Chrome version check failed for {binary}: {exc}", file=sys.stderr)
        return 1
    text = text.strip()
    print(text)
    match = re.search(r"(\d+)", text)
    if match is None:
        print(f"Chrome version has no major number: {text}", file=sys.stderr)
        return 1
    major = int(match.group(1))
    print(f"Chrome major: {major}")
    if major < 155:
        print(f"Chrome {major} is below 155", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
