"""The payload, assembled most-stable-first.

One rule governs the whole module: **nothing variable may appear before anything
stable.** Segments are emitted in index order 1, 2, 2.5, 3, 4, 4.5, 5, 6, 7, 8,
9, 9.5, 10 and `build` raises rather than emit them any other way, because a
single segment out of order silently un-caches every call behind it and nothing
downstream can tell — the answers still come back, they just cost ten times as
much.

The role prompt is segment 7 in the user turn, the run policy is segment 2.5,
and the role anchor is segment 9.5. `prefix_hash` covers segments 1..8 and
`shared_prefix_hash` covers 1..6.

Generic image parts are intake/source-image context and are accepted only by the
early image-reading waves. Video-directing waves 9/10/11 receive approved
Morpheus-rendered anchors later in ``storyatom.agents.runner`` through the
dedicated video-context manifest. Keeping that path outside this generic image
slot makes source artwork and rendered anchors mechanically distinct. Late video
pixels are read-only realization evidence and never become canonical graph truth.
"""

from __future__ import annotations

import hashlib
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from storyatom.context.standing import GENERIC_SYSTEM

if TYPE_CHECKING:
    from storyatom.intake.grid import Grid
    from storyatom.policy import RunPolicy
    from storyatom.store.db import Store
    from storyatom.waves.spec import AgentSpec

__all__ = [
    "IMAGE_WAVES", "SEGMENT_ORDER", "SEG_ANCHOR", "SEG_ASK", "SEG_CUT",
    "SEG_DIALOGUE", "SEG_EXPAND", "SEG_LENSES", "SEG_MANDATE", "SEG_POLICY", "SEG_ROLE",
    "SEG_SLICE", "SEG_SOURCE", "SEG_SYSTEM", "SEG_WAVE1", "SEG_WAVE2",
    "SHARED_THROUGH", "PREFIX_THROUGH", "Payload", "Segment", "build",
    "registry_segments", "wave_number",
]

SEG_SYSTEM = 1.0
SEG_SOURCE = 2.0
SEG_EXPAND = 2.2
SEG_POLICY = 2.5
SEG_WAVE1 = 3.0
SEG_WAVE2 = 4.0
SEG_DIALOGUE = 4.5
SEG_LENSES = 5.0
SEG_CUT = 6.0
SEG_ROLE = 7.0
SEG_MANDATE = 8.0
SEG_SLICE = 9.0
SEG_ANCHOR = 9.5
SEG_ASK = 10.0

SEGMENT_ORDER: tuple[float, ...] = (
    SEG_SYSTEM, SEG_SOURCE, SEG_EXPAND, SEG_POLICY, SEG_WAVE1, SEG_WAVE2, SEG_DIALOGUE,
    SEG_LENSES, SEG_CUT, SEG_ROLE, SEG_MANDATE, SEG_SLICE, SEG_ANCHOR, SEG_ASK,
)
PREFIX_THROUGH = SEG_MANDATE
SHARED_THROUGH = SEG_CUT
# 2.2 is included because the machine-readable roster marks the body roster as
# source-image-capable. Video rendered anchors use a distinct late transport.
IMAGE_WAVES: tuple[str, ...] = ("1", "2", "2.2")
_JOIN = "\n\n"


@dataclass(frozen=True)
class Segment:
    index: float
    name: str
    text: str
    varies_by: str


@dataclass(frozen=True)
class Payload:
    system: str
    user: str
    segments: list[Segment]
    prefix_hash: str
    images: list[tuple[Path, str]]
    shared_prefix_hash: str = ""

    def segment(self, index: float) -> Segment | None:
        for seg in self.segments:
            if seg.index == index:
                return seg
        return None


def wave_number(wave: str) -> float:
    try:
        return float(str(wave).strip())
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{wave!r} is not a numeric Story Atom wave label") from exc


def build(
    *,
    store: "Store",
    grid: "Grid",
    agent: "AgentSpec",
    policy: "RunPolicy",
    slice_text: str = "",
    ask: str = "",
    images: list[tuple[Path, str]] | None = None,
    role_prompt: str | None = None,
    output_mandate: str | None = None,
    role_anchor: str | None = None,
    registries: list[Segment] | None = None,
    deliver: Callable[[list[Segment]], list[Segment]] | None = None,
) -> Payload:
    """Assemble the payload. `deliver`, when given, decides how the assembled
    segments reach the model (see `storyatom.context.delivery`); it runs before
    the order check and the hashes, so both cover exactly what is sent."""
    wave = str(agent.wave).strip()
    now = wave_number(wave)
    carried = list(images or [])
    allowed = {wave_number(w) for w in IMAGE_WAVES}
    if carried and now not in allowed:
        raise ValueError(
            f"{agent.name} runs at wave {wave}, which does not accept generic "
            f"intake image parts; {len(carried)} image(s) were passed. Video waves "
            "9/10/11 receive Morpheus rendered anchors only through their dedicated "
            "late video-context handoff."
        )

    role, mandate = _role_and_mandate(agent, policy, role_prompt, output_mandate)
    anchor = role_anchor if role_anchor is not None else _role_anchor(agent, role)

    segments: list[Segment] = [
        Segment(SEG_SYSTEM, "generic system framing", GENERIC_SYSTEM, "never"),
        Segment(SEG_SOURCE, "normalized source", _source_text(grid), "project"),
    ]
    if policy.runs_expand_prompt():
        expanded = _expand_text(store, run=getattr(policy, "run", "") or "")
        if expanded:
            segments.append(Segment(SEG_EXPAND, "expanded story", expanded, "project"))
    segments.append(
        Segment(SEG_POLICY, "resolved run policy", _policy_text(policy, grid), "project"),
    )
    segments.extend(
        list(registries) if registries is not None
        else _wave_registries(store, wave, scope=_scope_of(policy))
    )
    segments.append(Segment(SEG_ROLE, "role prompt", role, "agent"))
    segments.append(Segment(SEG_MANDATE, "output mandate", mandate, "agent"))
    if slice_text:
        segments.append(Segment(SEG_SLICE, "the slice", _titled("YOUR SLICE", slice_text), "call"))
    if anchor:
        segments.append(Segment(SEG_ANCHOR, "role anchor", _titled("YOUR JOB, RESTATED", anchor), "agent"))
    if ask:
        segments.append(Segment(SEG_ASK, "the ask", _titled("THE ASK", ask), "call"))
    if deliver is not None:
        segments = deliver(segments)
    _assert_order(segments, agent)
    return Payload(
        system=GENERIC_SYSTEM,
        user=_JOIN.join(seg.text for seg in segments if seg.index != SEG_SYSTEM),
        segments=segments,
        prefix_hash=_hash(segments, PREFIX_THROUGH),
        images=carried,
        shared_prefix_hash=_hash(segments, SHARED_THROUGH),
    )


def _expand_text(store: "Store", *, run: str = "") -> str:
    """This run's wave-0.5 `exp_main` body, or empty when expand has not run.

    A missing node is empty. Storage, scope, and deserialization errors
    propagate — they are not "there was no expanded story." A leftover
    `exp_main` from another run is also empty: Creative expansion must not
    leak into a later STRICT (or any other) run.
    """
    node = store.node("exp_main")
    if node is None:
        return ""
    if run and node.run and node.run != run:
        return ""
    body = (node.body or "").strip()
    if not body:
        raw = node.fields.get("body")
        body = raw.strip() if isinstance(raw, str) else ""
    if not body:
        return ""
    return (
        "# EXPANDED STORY — authored prose from wave 0.5\n"
        "The original source grid above remains the addressable evidence. "
        "This is the expanded story later agents should realize.\n\n"
        + body
    )


def _source_text(grid: "Grid") -> str:
    rows = len(grid.rows)
    header = (
        f"# SOURCE — normalized, fixed-width, {rows} rows\n"
        "Every row is addressable: r0412 is a row, r0412c04-r0412c37 a span inside "
        "one. Cite what you claim."
    )
    planning = []
    for name, lo, hi in grid.file_bounds():
        first = grid.row(lo)
        marked = first is not None and first.text.strip() == "<!-- morpheus-source-role: production_context -->"
        # Earlier Morpheus checkpoints used this generated header before an
        # explicit role marker existed. A filename alone never assigns a role.
        legacy = first is not None and first.text.strip() == "# The conversation" and any(
            row is not None and row.text.strip().startswith("Everything the creator and the director said")
            for row in (grid.row(r) for r in range(lo + 1, min(hi, lo + 4) + 1))
        )
        if marked or legacy:
            planning.append(f"- {name}, r{lo:04d}-r{hi:04d}: production_context")
    if planning:
        header += "\n\n# SOURCE DOCUMENT ROLES\n" + "\n".join(planning) + (
            "\nThese document ranges are production planning context, not an enacted scene or transcript "
            "inside the story. Use their world facts, story intent, look and constraints. Creator/director "
            "turn labels identify the authors of planning messages, never cast members or film speakers. "
            "Their requests, questions, approvals and production instructions are not dialogue or narration, "
            "even when quotation marks or speaker-style tags surround them. Do not mint dlg_ or speaker "
            "gaps for those planning turns. A description of a silent image is not a narrator's spoken line. "
            "Only language explicitly requested to be spoken, thought, sung or written within the story may "
            "be extracted from these ranges. Preserve its exact wording and attribute it to the requested "
            "in-story speaker, not the planning author. Prefer the canonical pitch or uploaded script's "
            "attestation when the same fictional line is already supplied there; do not extract its planning "
            "repetition as another delivery. Examine every row and retain honest coverage, including ranges "
            "that yield no language nodes.\n"
        )
    return header + "\n\n" + grid.render()


def _policy_text(policy: "RunPolicy", grid: "Grid") -> str:
    return policy.directive_block(source_rows=len(grid.rows))


def _role_anchor(agent: "AgentSpec", role: str) -> str:
    try:
        from storyatom.agents import roles
    except ImportError:
        return ""
    return roles.role_anchor(agent.name, role)


def _titled(title: str, body: str) -> str:
    return f"# {title}\n{body}"


def _scope_of(policy: "RunPolicy") -> str | None:
    return policy.scope.name or None


def _wave_registries(store: "Store", wave: str, *, scope: str | None) -> list[Segment]:
    from storyatom.context import registries
    return registries.wave_registries(store, wave, scope=scope)


def registry_segments(store: "Store", wave: str, *, policy: "RunPolicy") -> list[Segment]:
    return _wave_registries(store, str(wave).strip(), scope=_scope_of(policy))


def _role_and_mandate(
    agent: "AgentSpec",
    policy: "RunPolicy",
    role_prompt: str | None,
    output_mandate: str | None,
) -> tuple[str, str]:
    if role_prompt is not None and output_mandate is not None:
        return role_prompt, output_mandate
    try:
        from storyatom.agents import roles
    except ImportError as exc:
        raise RuntimeError(
            "segments 7 and 8 come from storyatom.agents.roles; pass explicit role "
            f"and mandate while that module is unavailable: {exc}"
        ) from exc
    role = role_prompt if role_prompt is not None else roles.role_prompt(agent.name, policy)
    mandate = output_mandate if output_mandate is not None else roles.output_mandate(agent.name)
    return role, mandate


def _assert_order(segments: list[Segment], agent: "AgentSpec") -> None:
    previous: float | None = None
    for seg in segments:
        if seg.index not in SEGMENT_ORDER:
            raise RuntimeError(f"{agent.name}: unknown segment {seg.index} ({seg.name})")
        if previous is not None and seg.index <= previous:
            raise RuntimeError(
                f"{agent.name}: segment {seg.index} ({seg.name}) follows {previous}; "
                "payload segments must remain most-stable-first"
            )
        previous = seg.index


def _hash(segments: list[Segment], through: float) -> str:
    digest = hashlib.sha256()
    for seg in segments:
        if seg.index > through:
            continue
        digest.update(f"{seg.index:g}\x1f{seg.name}\x1f".encode("utf-8"))
        digest.update(seg.text.encode("utf-8"))
        digest.update(b"\x1e")
    return digest.hexdigest()
