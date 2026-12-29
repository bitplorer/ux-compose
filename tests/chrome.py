"""The one search for the Chrome that the browser tests drive."""
from __future__ import annotations

import os
import subprocess
import sys

import pytest

from scripts import chrome_floor


def chrome_bin() -> str:
    """Real Chrome at major 155 or newer.

    ``scripts/chrome_floor.py`` is the same check CI runs. A missing
    browser fails the test. ``UX_KEEP_VALUE_REQUIRE_BROWSER=1`` only
    changes that failure message. The tests fail either way. They do
    not skip.
    """
    found = chrome_floor.find_chrome()
    if not found:
        required = os.environ.get("UX_KEEP_VALUE_REQUIRE_BROWSER") == "1"
        prefix = "UX_KEEP_VALUE_REQUIRE_BROWSER=1 and " if required else ""
        pytest.fail(f"{prefix}Chrome is not on PATH and not in its usual install place")
    result = subprocess.run(
        [sys.executable, chrome_floor.__file__, found],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        detail = (result.stderr or result.stdout or "Chrome is below 155").strip()
        pytest.fail(detail)
    return found
