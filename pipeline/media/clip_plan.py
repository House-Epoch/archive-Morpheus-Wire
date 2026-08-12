"""The cut Story Atom wrote, read off the video node.

Wave 9 packages a `video_` node whose prompt opens with the whole shape of the
cut and then states every clip in it:

    video_prompt container=scene_0001 frames=11 duration_s=22.00 clip_s=2.00
                 max_group_s=10.00 groups=11
      t=0.00-2.00s clip_s=2.00 frame=frame_scene_0001_0001 delivery=1 dlg=—
      continuous_with_prev=false
      camera_shot=medium|level|rad_060
      transition=open

That is an edit decision list: **the video node decides how long each clip
runs**, which frame it animates, which dialogue it carries, and whether it is a
continuous take with the one before it.

Morpheus was not reading any of it. Clip duration fell back to a 10s worst case
while Story Atom had written `clip_s=2.00` — so a clip was priced at five times
the length it would actually request, and the cut's own grouping and transitions
were invisible to the renderer.

Nothing here re-authors the cut. It reads the plan Story Atom already wrote.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from typing import Any

LOGGER = logging.getLogger(__name__)

#: Story Atom writes an em dash when a clip carries no dialogue.
_NONE_TOKENS = {"", "—", "-", "none", "(none)"}

_HEADER = re.compile(r"^video_prompt\s+(?P<rest>.+)$", re.MULTILINE)
_CLIP = re.compile(
    r"^\s*t=(?P<start>[\d.]+)-(?P<end>[\d.]+)s\s+clip_s=(?P<clip_s>[\d.]+)\s+"
    r"frame=(?P<frame>\S+)\s+delivery=(?P<delivery>\d+)\s+dlg=(?P<dlg>\S+)",
    re.MULTILINE,
)
_KEY_VALUE = re.compile(r"(\w+)=([^\s]+)")


@dataclass(frozen=True, slots=True)
class ClipCut:
    """One clip of the cut, as the video node states it."""

    frame_id: str
    seconds: float
    start: float
    end: float
    delivery_order: int
    dialogue_ids: tuple[str, ...] = ()

    @property
    def has_dialogue(self) -> bool:
        return bool(self.dialogue_ids)


@dataclass
class ClipPlan:
    """The cut for one container: its shape, and every clip in order."""

    container: str = ""
    total_seconds: float = 0.0
    default_clip_seconds: float = 0.0
    max_group_seconds: float = 0.0
    clips: list[ClipCut] = field(default_factory=list)

    @property
    def ready(self) -> bool:
        return bool(self.clips)

    def seconds_for(self, frame_id: str, default: float) -> float:
        """How long this frame's clip runs, per the cut. ``default`` if unstated."""
        for clip in self.clips:
            if clip.frame_id == frame_id:
                return clip.seconds
        return self.default_clip_seconds or default

    def dialogue_for(self, frame_id: str) -> tuple[str, ...]:
        for clip in self.clips:
            if clip.frame_id == frame_id:
                return clip.dialogue_ids
        return ()


def _dialogue_ids(token: str) -> tuple[str, ...]:
    text = str(token or "").strip()
    if text.lower() in _NONE_TOKENS:
        return ()
    # `dlg=dlg_0001,dlg_0002` — comma separated, em dash when empty.
    return tuple(part for part in (p.strip() for p in text.split(",")) if part)


def parse_clip_plan(video_prompt: str) -> ClipPlan:
    """Read the cut out of a `video_` node's packaged prompt.

    A prompt that states no clips returns an empty plan rather than a guessed
    one: pricing and rendering both key on these numbers, and inventing a
    duration would be inventing a bill.
    """
    text = str(video_prompt or "")
    plan = ClipPlan()
    header = _HEADER.search(text)
    if header:
        fields = dict(_KEY_VALUE.findall(header.group("rest")))
        plan.container = fields.get("container", "")
        plan.total_seconds = _as_float(fields.get("duration_s"))
        plan.default_clip_seconds = _as_float(fields.get("clip_s"))
        plan.max_group_seconds = _as_float(fields.get("max_group_s"))

    seen: set[str] = set()
    for match in _CLIP.finditer(text):
        frame_id = match.group("frame")
        # The same clip is stated twice — once in its group header and once in
        # the clip block beneath it. Keep the first; they agree.
        if frame_id in seen:
            continue
        seen.add(frame_id)
        plan.clips.append(
            ClipCut(
                frame_id=frame_id,
                seconds=_as_float(match.group("clip_s")),
                start=_as_float(match.group("start")),
                end=_as_float(match.group("end")),
                delivery_order=int(match.group("delivery") or 0),
                dialogue_ids=_dialogue_ids(match.group("dlg")),
            )
        )
    return plan


def _as_float(value: Any) -> float:
    try:
        return float(str(value or "").strip())
    except (TypeError, ValueError):
        return 0.0


def clip_plans_for_project(sa: Any) -> dict[str, ClipPlan]:
    """Every container's cut, keyed by the `video_` node that states it."""
    plans: dict[str, ClipPlan] = {}
    for node in sa.nodes("video_"):
        prompt = node.get("video_prompt")
        if not prompt:
            continue
        plan = parse_clip_plan(prompt)
        if plan.ready:
            plans[str(node.get("cid") or "")] = plan
    return plans


def clip_seconds_by_frame(sa: Any) -> dict[str, float]:
    """Frame id → the seconds its clip runs, across every container.

    This is what pricing should charge on and what the renderer should request.
    A frame absent here has no stated clip length and its caller decides.
    """
    seconds: dict[str, float] = {}
    for plan in clip_plans_for_project(sa).values():
        for clip in plan.clips:
            if clip.frame_id and clip.seconds > 0:
                seconds.setdefault(clip.frame_id, clip.seconds)
    return seconds


__all__ = [
    "ClipCut",
    "ClipPlan",
    "clip_plans_for_project",
    "clip_seconds_by_frame",
    "parse_clip_plan",
]
