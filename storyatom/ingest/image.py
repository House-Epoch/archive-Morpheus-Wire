"""Image intake: what a supplied picture is called, and how it is attached.

An attached image arrives at the model as a bare payload with no name on it.
That is enough while there is one picture and not enough the moment there are
two: the world phase is asked to emit `{"asset": "<filename>", …}` on every
reference it writes, and with three unlabelled attachments the filename is a
guess. A guess routes the observation to the wrong picture or to none.

So an attachment carries its identity — the `asset_NNN` id intake minted and the
name the file was uploaded under — and the client states that identity in the
message immediately before the pixels it belongs to.
"""

from __future__ import annotations

import mimetypes
from dataclasses import dataclass
from pathlib import Path

IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp"}


def mime_for(path: Path) -> str:
    guess, _ = mimetypes.guess_type(str(path))
    if guess:
        return guess
    return {
        ".png": "image/png",
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".webp": "image/webp",
    }.get(path.suffix.lower(), "application/octet-stream")


@dataclass(frozen=True)
class ImageAttachment:
    """One picture on its way to a model, with the name it answers to.

    `asset_id` is what intake minted (`asset_001`); `filename` is what the file
    was uploaded as. Both are accepted when a reference names the image, because
    the grid shows the agent both and neither is more obviously the answer.
    """

    path: Path
    mime: str
    asset_id: str = ""
    filename: str = ""
    bytes: int = 0

    @property
    def label(self) -> str:
        """How this image is announced to the model, and how it may be named."""
        if self.asset_id and self.filename:
            return f"{self.asset_id} ({self.filename})"
        return self.asset_id or self.filename or self.path.name

    @property
    def names(self) -> tuple[str, ...]:
        """Every spelling of this image a reference is allowed to use.

        `label` is in the list because it is what a normalised reference stores:
        once `asset` has been resolved to the canonical form, matching a node
        back to its file has to work on that form too.
        """
        out = [n for n in (self.label, self.asset_id, self.filename, self.path.name) if n]
        seen: set[str] = set()
        return tuple(n for n in out if not (n.lower() in seen or seen.add(n.lower())))


def as_attachment(item: ImageAttachment | tuple) -> ImageAttachment:
    """Accept an `ImageAttachment` or the bare `(path, mime)` pair.

    The pair is how every caller passed an image before there was anything to
    say about it, and it still arrives that way from tests and from any caller
    that has a file and nothing else. Such an image is attached unlabelled,
    exactly as before — the naming is an addition, not a requirement.
    """
    if isinstance(item, ImageAttachment):
        return item
    path, mime = item[0], item[1]
    return ImageAttachment(path=Path(path), mime=str(mime))


def attachment_manifest(attachments: list[ImageAttachment]) -> str:
    """The attached images, named, in the order the model receives them.

    Stated in the text as well as beside each payload so the roster survives a
    model that flattens the parts back into one blob.
    """
    if not attachments:
        return ""
    rows = "\n".join(
        f"  {i}. {a.label}" for i, a in enumerate(attachments, start=1)
    )
    return (
        "ATTACHED IMAGES, in the order they appear below this text:\n"
        + rows
        + "\nEach image is announced by name in the message immediately before it. When you name "
        "one — in `references[].asset` or anywhere else — use one of the names above exactly. "
        "Do not invent a filename, and do not describe an image that is not in this list.\n"
    )
