"""ux-channel's rule for the files of an action."""
from dataclasses import dataclass

from ux_channel import Uploads as _ChannelUploads


@dataclass(frozen=True)
class Uploads(_ChannelUploads):
    """Which files an action takes: ``@action(uploads=Uploads(max_bytes=5_000_000, types=(".jpg", ".png")))``.

    They come as the parameter with the type ``list[UploadFile]``. An action with two of them names one:
    ``Uploads("files", max_bytes=...)``.
    """

    field: str = ""

    def __post_init__(self) -> None:
        if self.field:  # without one, the action gives it a name when the app starts, and it is checked then
            super().__post_init__()


__all__ = ["Uploads"]
