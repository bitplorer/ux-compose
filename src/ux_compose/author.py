"""``post_form``: a form that works with ``ux-channel.js`` and without it.

Isolation Law: this module never imports ux_channel or CEK.

This module must not import ``ux_compose`` (package root) — ``__init__``
re-exports us.
"""
from __future__ import annotations

import copy
import json
from html import unescape
from typing import Any, Iterator

from ux_compose.dom import form, input_, p
from ux_compose.live_client import CHANNEL_ENDPOINT
from ux_compose.visitor import Refused, current_page


def _tag(node: Any) -> str:
    return type(node).__name__.rstrip("_")


def _walk(node: Any) -> Iterator[tuple[Any, Any]]:
    """Every tag under *node*, with its parent."""
    for child in list(getattr(node, "children", ())):
        if hasattr(child, "attributes"):
            yield child, node
            yield from _walk(child)


_NOT_TYPED = {"password", "hidden", "file", "submit", "button", "image", "reset"}
_SECRET = ("current-password", "new-password", "one-time-code", "cc-")


def _show_refused(node: Any, refused: Refused) -> None:
    """The error at its field, and what the visitor typed. Never a secret or a file."""
    fields = dict(refused.fields)
    typed = {k: [str(x) for x in (v if isinstance(v, list) else [v])] for k, v in refused.typed.items()}
    for tag, parent in _walk(node):
        name = tag.attributes.get("name")
        if not name or _tag(tag) not in ("input", "textarea", "select"):
            continue
        if fields.get(name) and tag.attributes.get("type") != "hidden":
            said = fields.pop(name)  # at the first of several, such as radio buttons
            said = [said] if isinstance(said, str) else said
            error = p(*map(str, said), id=f"{refused.action}-{name}-refused", role="alert")
            parent.children.insert(parent.children.index(tag) + 1, error)
            tag["aria-invalid"] = "true"
            hint = tag.attributes.get("aria-describedby")
            tag["aria-describedby"] = f"{hint} {error.attributes['id']}" if hint else error.attributes["id"]
        words = str(tag.attributes.get("autocomplete") or "").lower().split()
        secret = any(word.startswith(_SECRET) for word in words)
        values = typed.get(name)
        if values is None or secret or tag.attributes.get("type") in _NOT_TYPED:
            continue
        if _tag(tag) == "textarea":
            tag.children.clear()
            tag.add(values.pop(0) if values else "")  # add() escapes, a write to children does not
        elif _tag(tag) == "select":
            for option, _ in _walk(tag):
                value = option.attributes.get("value", unescape("".join(map(str, option.children))))
                option.attributes.pop("selected", None)
                if value in values:
                    option["selected"] = True
        elif tag.attributes.get("type") in ("checkbox", "radio"):
            tag.attributes.pop("checked", None)
            if tag.attributes.get("value", "on") in values:
                tag["checked"] = True
        else:
            tag["value"] = values.pop(0) if values else ""


def post_form(*children: Any, **attrs: Any):
    """A form that works with ``ux-channel.js`` and without it.

    One submit button inside names the action: ``button("Save", type="submit", **bind(self.save))``.
    A browser without the script posts the form to Channel itself, with that button's Cap. If the
    action raises ``ValidationError(message, fields={name: text})``, the form is painted again with
    the message, each error at its field and the typed text. The next paint has none of it.

    With an ``input_(type="file", name="files")`` it sends files, which the action takes with
    ``@action(uploads=Uploads(max_bytes=...))``. Its ``accept`` and ``multiple`` come from that rule.
    """
    node = form(*children, method="post", **attrs)
    inputs = [t.attributes for t, _ in _walk(node) if t.attributes.get("type") == "file" and t.attributes.get("name")]
    files = {str(attributes["name"]) for attributes in inputs}
    if files:
        node["enctype"] = "multipart/form-data"  # without it a browser sends only the names
    submits = [
        tag.attributes
        for tag, _ in _walk(node)
        if "data-channel-action" in tag.attributes
        and tag.attributes.get("type", "submit" if _tag(tag) == "button" else "") == "submit"
    ]
    if len(submits) != 1:  # the hidden fields name one action, whichever button is clicked
        raise ValueError(f"post_form() needs one submit button with bind(...), not {len(submits)}")
    (submit,) = submits
    if not submit.get("data-channel-cap"):
        return node  # no Channel, so nothing takes the post
    action, args = submit["data-channel-action"], submit.get("data-channel-args") or ""
    rule = json.loads(submit.get("data-channel-uploads") or "{}")
    taken = rule.get("field")
    if files and files != {taken}:
        raise ValueError(
            f"post_form() has files as {', '.join(sorted(files))}, but {action} takes "
            + (f"them as {taken}" if taken else 'none. Give it @action(uploads=Uploads(max_bytes=...))')
        )
    for attributes in inputs:  # what the file dialog of the browser shows; what was written there stays
        if rule["types"]:
            attributes.setdefault("accept", ",".join(rule["types"]))
        if rule["max_files"] > 1:
            attributes.setdefault("multiple", "multiple")
    page = current_page()
    refused = page.refused if page else None
    if refused and (refused.action, refused.args) == (action, json.loads(args or "{}")):
        refused.shown = True
        alert = p(refused.message, role="alert")
        if refused.running:
            return alert
        # An app may keep one of its fields for every visitor. The form itself stays: an open `with` block has it.
        node.children = copy.deepcopy(node.children, {id(node): node})
        _show_refused(node, refused)
        node.children.insert(0, alert)
    node["action"] = CHANNEL_ENDPOINT
    sent = {"_ux_action": action, "_ux_cap": submit["data-channel-cap"], "_ux_args": args}
    node.add(*(input_(type="hidden", name=k, value=v) for k, v in sent.items() if v))
    return node


__all__ = ["post_form"]
