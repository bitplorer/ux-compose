"""The owners in the code map are the concern table of docs/ARCHITECTURE.md."""
from __future__ import annotations

import re
import tomllib
from pathlib import Path

DOCS = Path(__file__).resolve().parents[2] / "docs"


def test_owners_are_the_concern_table():
    arch = (DOCS / "ARCHITECTURE.md").read_text(encoding="utf-8")
    table = arch.split("## Concern", 1)[1].split("\n---", 1)[0]
    want = {
        concern: [
            ("ux_compose." + f.replace("/", ".")).removesuffix(".__init__")
            for f in re.findall(r"`([\w/]+)\.py`", owners)
        ]
        for concern, owners in re.findall(r"^\| ([^|]+) \| ([^|]*`[^|]+) \|", table, re.M)
    }
    domain = tomllib.loads((DOCS / "internals/domain.toml").read_text(encoding="utf-8"))
    assert want and {o["concept"]: o["modules"] for o in domain["owns"]} == want
