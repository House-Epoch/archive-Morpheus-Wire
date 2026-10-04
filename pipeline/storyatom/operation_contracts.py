"""Canonical operation contracts for the Story Atom-native production pipeline.

Story Atom owns story truth through the scene/beat event plan. Morpheus owns
production planning, frame/video direction, prompt construction, rendering and
artifact acceptance. Queue rows, numeric phases, manifests and workspace state
are attempt/presentation records; none may infer authored completion.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class OperationContract:
    operation: str
    target_phase: int
    approval_gate: str | None = None
    story_atom_requires: tuple[str, ...] = ()
    production_requires: tuple[str, ...] = ()
    story_atom_produces: tuple[str, ...] = ()
    production_produces: tuple[str, ...] = ()
    render_lane: str | None = None


# Phase numbers remain compatibility/display metadata only. Operation names are
# the stable execution identity and MUST be carried end-to-end by API/queue/worker.
# In particular, phase 5 may still describe both script/frame history in old rows;
# no active routing decision is allowed to infer operation identity from that value.
OPERATION_CONTRACTS: dict[str, OperationContract] = {
    "atom_outline": OperationContract(
        operation="atom_outline",
        target_phase=1,
        story_atom_produces=("outline_authored",),
    ),
    "preproduction_build": OperationContract(
        operation="preproduction_build",
        target_phase=3,
        story_atom_requires=("outline_authored",),
        approval_gate="outline",
    ),
    "reference_build": OperationContract(
        operation="reference_build",
        target_phase=4,
        story_atom_requires=("outline_authored",),
        production_produces=("references_complete",),
        approval_gate="entity",
        render_lane="references",
    ),
    # Story Atom stops here. Stage 3 is waves 4-5: scope containers plus
    # beats/events. Waves 6-11 are not production prerequisites and are never
    # required to open the Script gate.
    "script_generation": OperationContract(
        operation="script_generation",
        target_phase=5,
        story_atom_requires=("outline_authored",),
        production_requires=("references_complete",),
        story_atom_produces=("script_authored",),
        approval_gate="references",
    ),
    # Morpheus owns media planning from this boundary. Its coverage owner may
    # mint FrameIntent records from Story Atom story facts, then the Frame
    # Director authors each renderer decision sequentially from durable generated media.
    "frame_generation": OperationContract(
        operation="frame_generation",
        target_phase=5,
        story_atom_requires=("script_authored",),
        # Comic-only projects skip this rung: their panels are authored in
        # Script, then pages are rendered by video_generation. Mixed projects
        # still require the frame Director for their film scope.
        production_produces=("frames_rendered",),
        approval_gate="script",
        render_lane="frames",
    ),
    # Video direction consumes accepted Morpheus frames. It has no dependency
    # on Story Atom image/video leaves or waves 9-11.
    "video_generation": OperationContract(
        operation="video_generation",
        target_phase=6,
        production_requires=("frames_rendered",),
        # The active producer selects the clip Director for film scopes and
        # the native page renderer for comic-only projects. These outputs are
        # scope-specific, not two unconditional products of every invocation.
        production_produces=("clips_complete", "pages_rendered"),
        approval_gate="timeline",
        render_lane="clips",
    ),
    "export": OperationContract(
        operation="export",
        target_phase=7,
        production_requires=("clips_complete",),
        production_produces=("exports_done",),
        approval_gate="video",
        render_lane="export",
    ),
}


def operation_contract(operation: str) -> OperationContract:
    key = str(operation or "").strip()
    try:
        return OPERATION_CONTRACTS[key]
    except KeyError as exc:
        raise KeyError(f"unknown pipeline operation {key!r}") from exc


def story_atom_required_facts(operation: str) -> tuple[str, ...]:
    return operation_contract(operation).story_atom_requires


def production_required_facts(operation: str) -> tuple[str, ...]:
    return operation_contract(operation).production_requires


def target_phase_for_operation(operation: str) -> int:
    return operation_contract(operation).target_phase


__all__ = [
    "OPERATION_CONTRACTS",
    "OperationContract",
    "operation_contract",
    "production_required_facts",
    "story_atom_required_facts",
    "target_phase_for_operation",
]
