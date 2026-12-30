"""The two names for files. They need ux-channel, so ``import ux_compose`` loads this module only when one is used."""
from __future__ import annotations

from starlette.datastructures import UploadFile

from ux_compose.wire.uploads import Uploads

__all__ = ["UploadFile", "Uploads"]
