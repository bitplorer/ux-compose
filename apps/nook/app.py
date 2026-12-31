"""Nook: ``uxcompose serve dev apps.nook.app:app``."""
from ux_compose import build

from .document import document
from .surround import document_wrap

app = build(__file__, name="Nook", document=document, wrap=document_wrap(document))
