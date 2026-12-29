"""A tag of an action can move to other code: a workflow names the commit, and gives its jobs few rights."""
from __future__ import annotations

import re
from pathlib import Path

import pytest

WORKFLOWS = sorted((Path(__file__).resolve().parents[2] / ".github" / "workflows").glob("*.y*ml"))


@pytest.mark.parametrize("workflow", WORKFLOWS, ids=lambda path: path.name)
def test_a_workflow_names_commits_and_only_reads(workflow):
    text = workflow.read_text(encoding="utf-8")
    uses = re.findall(r"\buses:\s*(\S+)", text)
    assert uses
    assert [action for action in uses if not re.search(r"@[0-9a-f]{40}$", action)] == []
    assert re.search(r"^permissions:\n  contents: read\n(?!  )", text, re.M)
