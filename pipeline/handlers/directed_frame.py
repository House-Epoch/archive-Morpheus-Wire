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


class DirectedFrameHandler(FrameHandler):
    """Sequential frame renderer with one visual-director pass per film frame."""

    async def generate(self, inp: FrameInput) -> FrameOutput:
        # Comic pages are final page render units, not sequential film frames.
        if inp.reference_mode != "frame":
            return await super().generate(inp)

        direction = await direct_frame(
            inp.output_dir,
            frame_id=inp.frame_id,
            authored_prompt=inp.prompt,
            required_reference_images=list(inp.reference_images),
            xai_key=self.xai_key,
        )
        directed = inp.model_copy(
            update={
                "prompt": direction.submitted_prompt,
                # Required Story Atom plates always survive. Director-selected
                # prior frames are additive continuity context only.
                "reference_images": [
                    *inp.reference_images,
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
