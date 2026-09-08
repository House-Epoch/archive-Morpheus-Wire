"""Frame handler wrapper that applies Morpheus render-time direction.

The underlying :class:`FrameHandler` remains the provider boundary.  This
wrapper changes only the submitted prompt and optional prior-frame continuity
references; Story Atom-authored data remains untouched.
"""

from __future__ import annotations

import logging

from pipeline.media.frame_director import direct_frame

from .frame import FrameHandler
from .models import FrameInput, FrameOutput

LOGGER = logging.getLogger(__name__)


def _is_ordinary_prior_frame(path) -> bool:
    """True for the legacy speculative prior-frame bucket.

    Story Atom-authored continuation stills do not arrive here: they use
    ``sequential_reference_images`` and retain their stronger edit semantics.
    """
    normalized = str(path).replace("\\", "/").lower()
    return "/frames/" in f"/{normalized.lstrip('/')}"


class DirectedFrameHandler(FrameHandler):
    """Sequential frame renderer with one visual-director pass per film frame."""

    async def generate(self, inp: FrameInput) -> FrameOutput:
        # Comic pages are final page render units, not sequential film frames.
        if inp.reference_mode != "frame":
            return await super().generate(inp)

        # Story Atom-bound identity/location/prop plates are mandatory. The old
        # automatic prior-frame ladder is removed from this route so a previous
        # frame reaches the provider only when the director explicitly selects
        # it. Authored position.reuse remains separate and untouched below.
        required_refs = [
            path
            for path in inp.reference_images
            if not _is_ordinary_prior_frame(path)
        ]
        direction = await direct_frame(
            inp.output_dir,
            frame_id=inp.frame_id,
            authored_prompt=inp.prompt,
            required_reference_images=required_refs,
            xai_key=self.xai_key,
        )
        directed = inp.model_copy(
            update={
                "prompt": direction.submitted_prompt,
                "reference_images": [
                    *required_refs,
                    *direction.reference_paths,
                ],
            }
        )
        LOGGER.info(
            "frame_direction_ready frame=%s status=%s selected_prior=%s",
            inp.frame_id,
            direction.status,
            list(direction.reference_frame_ids),
        )
        return await super().generate(directed)


__all__ = ["DirectedFrameHandler"]
