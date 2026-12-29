"""The Chrome that the browser tests drive."""
from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import pytest
from websockets.sync.client import connect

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


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


class Chrome:
    def __init__(self):
        self.profile = tempfile.mkdtemp(prefix="ux-login-")
        # After a sign-in Chrome looks the password up in known breaches. Its warning
        # blocks the tab: no key or click arrives any more.
        prefs = Path(self.profile, "Default", "Preferences")
        prefs.parent.mkdir()
        prefs.write_text(json.dumps({
            "credentials_enable_service": False,
            "profile": {"password_manager_leak_detection": False},
        }))
        self.proc = subprocess.Popen(
            [
                chrome_bin(),
                "--headless=new",
                "--disable-gpu",
                "--no-sandbox",
                "--disable-dev-shm-usage",
                "--no-first-run",
                "--remote-debugging-port=0",
                f"--user-data-dir={self.profile}",
                "about:blank",
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            text=True,
        )
        self.browser_ws = self._devtools_ws()
        self.ws = connect(self.browser_ws, max_size=8_000_000)
        self._n = 0
        self.session = self._attach()

    def _devtools_ws(self) -> str:
        assert self.proc.stderr is not None
        deadline = time.time() + 15
        while time.time() < deadline:
            line = self.proc.stderr.readline()
            if not line:
                if self.proc.poll() is not None:
                    raise RuntimeError("chrome exited before DevTools came up")
                continue
            if "DevTools listening on" in line:
                return line.split("DevTools listening on", 1)[1].strip()
        raise RuntimeError("chrome did not open a DevTools port")

    def _attach(self) -> str:
        created = self.call("Target.createTarget", {"url": "about:blank"})
        attached = self.call(
            "Target.attachToTarget",
            {"targetId": created["result"]["targetId"], "flatten": True},
        )
        return attached["result"]["sessionId"]

    def call(self, method: str, params: dict | None = None, session: str | None = None):
        self._n += 1
        message = {"id": self._n, "method": method, "params": params or {}}
        if session:
            message["sessionId"] = session
        self.ws.send(json.dumps(message))
        while True:
            raw = json.loads(self.ws.recv())
            if raw.get("id") == self._n:
                if "error" in raw:
                    raise RuntimeError(raw["error"])
                return raw

    def evaluate(self, expression: str):
        result = self.call(
            "Runtime.evaluate",
            {"expression": expression, "returnByValue": True, "awaitPromise": True},
            self.session,
        )
        payload = result["result"]["result"]
        if payload.get("subtype") == "error" or result["result"].get("exceptionDetails"):
            raise RuntimeError(payload.get("description") or payload)
        return payload.get("value")

    def new_visitor(self):
        """Drop the visitor cookie: the next page is a new visitor with default session state."""
        self.call("Network.clearBrowserCookies", session=self.session)

    def goto(self, url: str):
        self.call("Page.enable", session=self.session)
        self.call("Page.navigate", {"url": url}, self.session)
        deadline = time.time() + 10
        while time.time() < deadline:
            ready = self.evaluate("document.readyState")
            wired = self.evaluate("typeof window.uxChannel === 'object'")
            if ready == "complete" and wired:
                return
            time.sleep(0.05)
        raise RuntimeError("page did not load ux-channel.js")

    def close(self):
        self.ws.close()
        self.proc.terminate()
        try:
            self.proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            self.proc.kill()
        shutil.rmtree(self.profile, ignore_errors=True)


def wait_for(chrome: Chrome, predicate: str, timeout: float = 8):
    deadline = time.time() + timeout
    while time.time() < deadline:
        if chrome.evaluate(predicate):
            return
        time.sleep(0.05)
    text = chrome.evaluate("document.body.innerText")
    value = chrome.evaluate(
        "document.querySelector('#login-password') && document.querySelector('#login-password').value"
    )
    raise AssertionError(f"timed out. password={value!r}\n{text}")
