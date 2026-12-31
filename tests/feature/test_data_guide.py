"""docs/guides/DATA.md: its two files, as they are written there, are a working list."""
from __future__ import annotations

import re
from pathlib import Path

from tests.visitor_flow import browser_intent, post, visit
from ux_compose.build import build

GUIDE = Path(__file__).resolve().parents[2] / "docs/guides/DATA.md"


def test_the_list_of_the_guide(tmp_path, monkeypatch):
    notes, board = re.findall(r"```python\n(.*?)```", GUIDE.read_text(encoding="utf-8"), re.S)
    root = tmp_path / "listed"
    (root / "routes").mkdir(parents=True)
    (root / "notes.py").write_text(notes, encoding="utf-8")
    (root / "routes" / "board.py").write_text(board, encoding="utf-8")
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.syspath_prepend(str(root))
    asgi = build(root).asgi
    ann, page = visit(asgi, path="/board")
    assert "<li>" not in page

    def press(action, **typed):
        return post(asgi, ann, browser_intent(visit(asgi, ann, "/board")[1], action, typed=typed))

    assert "Milk &amp; tea" in press("board.add", text="Milk & tea").json()["ops"][0]["html"]
    assert "Write 1 to 200 characters." in press("board.add", text="").text
    assert "Milk" in visit(asgi, path="/board")[1]  # another visitor
    assert "Milk" not in press("board.remove").json()["ops"][0]["html"]
