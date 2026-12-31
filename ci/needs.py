"""CI: install the commits that ``needs.txt`` names in place of the pins in ``pyproject.toml``.

A PR that needs an open PR of another ux library carries that file, see CONTRIBUTING.md.
"""
from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

# An override replaces the whole line, so ux-channel has its extra here too.
LINE = re.compile(
    r"(?:(ux-valio|ux-dom|ux-behavior|ux-motion) @ git\+https://github\.com/bitplorer/\1\.git@[0-9a-f]{40}"
    r"|ux-channel\[asgi\] @ git\+https://github\.com/bitplorer/ux-channel\.git@[0-9a-f]{40}#subdirectory=python)"
)


def refused(text: str) -> list[str]:
    """The lines that are not one of the five libraries at a full commit of its own repository."""
    return [line for line in text.splitlines() if not LINE.fullmatch(line)]


def not_ours(text: str) -> list[str]:
    """The lines whose commit is not the head of a branch of that repository.

    GitHub serves the commits of outside PRs under the same address, and nobody has allowed those to run here.
    """
    found = []
    for line in text.splitlines():
        url, commit = re.search(r"git\+(\S+\.git)@([0-9a-f]{40})", line).groups()
        heads = subprocess.run(["git", "ls-remote", "--heads", url], check=True, capture_output=True, text=True).stdout
        if commit not in [head.split("\t")[0] for head in heads.splitlines()]:
            found.append(line)
    return found


if __name__ == "__main__":
    needs = Path("needs.txt").resolve()
    text = needs.read_text(encoding="utf-8")
    if not text.strip() or refused(text):
        sys.exit(f"::error::needs.txt: not a line as CONTRIBUTING.md shows it: {refused(text) or 'the file is empty'}")
    if lines := not_ours(text):
        sys.exit(f"::error::needs.txt: not the newest commit of a branch of that repository: {lines}")
    with open(os.environ["GITHUB_ENV"], "a", encoding="utf-8") as env:
        env.write(f"UV_OVERRIDE={needs}\n")
    print(text)
