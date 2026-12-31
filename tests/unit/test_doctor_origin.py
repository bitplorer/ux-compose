"""``uxcompose doctor`` says when a ux library did not come from its own repository."""
from __future__ import annotations

import json
from importlib import import_module

import pytest

module = import_module("ux_compose.doctor")  # the package has a function of that name


class _Dist:
    def __init__(self, url=None, installed=True, record=None):
        self.files = {"METADATA": "Name: x" if installed else None}
        self.files["direct_url.json"] = json.dumps({"url": url}) if url else record

    def read_text(self, name):
        return self.files.get(name)


def _found(monkeypatch, *dists):
    monkeypatch.setattr(module.metadata, "distributions", lambda name: dists if name == "ux-dom" else ())
    return module._origin_diagnostics()


@pytest.mark.parametrize(
    "url",
    [
        "https://github.com/bitplorer/ux-dom.git",
        "https://github.com/bitplorer/ux-dom",
        "https://GitHub.com/Bitplorer/UX-Dom.git",
        "ssh://git@github.com/bitplorer/ux-dom.git",
        "https://github.com/bitplorer/ux-dom/archive/refs/heads/main.zip",
        "file:///home/ann/ux-dom",
    ],
)
def test_its_repository_and_this_machine_are_fine(monkeypatch, url):
    assert _found(monkeypatch, _Dist(url)) == []


@pytest.mark.parametrize(
    "url",
    [
        None,  # from an index
        "https://github.com/someone/ux-dom.git",
        "https://github.com/bitplorer/ux-motion.git",
        "https://github.com/bitplorer-x/ux-dom.git",
        "https://github.com/bitplorer/ux-dom/../../someone/ux-dom.git",
        "https://github.com/bitplorer/ux-dom/archive/../../../someone/ux-dom/archive/main.zip",
        "https://github.com.example.org/bitplorer/ux-dom.git",
        "http://github.com/bitplorer/ux-dom.git",
        "https://example.org/ux_dom-1.0-py3-none-any.whl",
        "file://another-computer/ux-dom",
    ],
)
def test_anything_else_fails(monkeypatch, url):
    (said,) = _found(monkeypatch, _Dist(url))
    assert said.startswith("ux-dom is not from its repository but from " + (url or "a package index"))
    assert module.is_hard(said)


@pytest.mark.parametrize(
    "url",
    [
        "https://github.com@example.org/ux-dom.git",
        "https://ann:t0ken@example.org/ux-dom.git",
        "https://example.org/ux-dom.git?key=t0ken",
        "https://example.org/ux-dom.git#t0ken",
    ],
)
def test_a_token_in_the_address_is_not_shown(monkeypatch, url):
    (said,) = _found(monkeypatch, _Dist(url))
    assert "from https://example.org/ux-dom.git." in said and "@" not in said and "t0ken" not in said


@pytest.mark.parametrize("record", ["{", "[]", "{}", "null"])
def test_a_broken_record_is_reported(monkeypatch, record):
    (said,) = _found(monkeypatch, _Dist(record=record))
    assert "from a place that its install record does not say." in said


def test_a_library_that_is_not_installed_or_is_a_source_folder_is_no_problem(monkeypatch):
    assert _found(monkeypatch) == []
    assert _found(monkeypatch, _Dist(installed=False), _Dist("file:///home/ann/ux-dom")) == []


def test_this_environment_is_fine():
    assert module._origin_diagnostics() == []
