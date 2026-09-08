"""Canonical operation contracts for the Story Atom-native production pipeline.

Story Atom is the sole authority for authored truth and authored readiness.
Morpheus owns production execution and may report only production facts that it
actually produced. Queue rows, numeric phases, manifests and workspace state are
attempt/presentation records; none may infer authored completion.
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


# Phase numbers are compatibility/display metadata only. Operation names are the
# stable execution identity and MUST be carried end-to-end by API/queue/worker.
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
    # Script authoring owns both the Stage-3 script/container pass and the
    # Stage-4 picture/package pass. The script review surface may expose the
    # authored script earlier, but frame media consumption is not authorized
    # until Story Atom publishes pictures_packaged.
    "script_generation": OperationContract(
        operation="script_generation",
        target_phase=5,
        story_atom_requires=("outline_authored",),
        production_requires=("references_complete",),
        story_atom_produces=("script_authored", "pictures_packaged"),
        approval_gate="references",
    ),
    "frame_generation": OperationContract(
        operation="frame_generation",
        target_phase=5,
        story_atom_requires=("pictures_packaged",),
        production_produces=("frames_rendered", "pages_rendered"),
        approval_gate="script",
        render_lane="frames",
    ),
    "video_generation": OperationContract(
        operation="video_generation",
        target_phase=6,
        story_atom_requires=("pictures_packaged",),
        production_requires=("frames_rendered",),
        production_produces=("clips_complete",),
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
