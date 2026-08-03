"""Whole-package validators: technical integrity vs AI-review semantic findings.

Blocking findings: missing scheduled frame outputs, dangling coverage refs that
prevent assembly, duplicate structure issues handled elsewhere, stale hashes.

Semantic findings: coverage taste, state replay meaning, dialogue performance
binding, cast/prop checkpoint interpretation — stored for AI review, not reject.
"""

from __future__ import annotations

from collections import Counter
from typing import Any

from storyatom.v12.contracts import stable_hash
from storyatom.v12.dialogue import validate_dialogue
from storyatom.v12.findings import Finding, make_finding


def _f(
    code: str,
    owner: str,
    path: str,
    message: str,
    evidence: dict[str, Any] | None = None,
    ids: tuple[str, ...] = (),
) -> Finding:
    return make_finding(
        code=code,
        phase_owner=owner,
        path=path,
        message=message,
        evidence=evidence or {},
        affected_ids=ids,
    )


def validate_v12_package(graph: dict[str, Any]) -> list[Finding]:
    canon = graph.get("canon_graph") or {}
    cinema = graph.get("cinematic_graph") or {}
    findings: list[Finding] = []
    frames = cinema.get("frames") or []
    slots = cinema.get("coverage_slots") or []
    checkpoints = cinema.get("state_checkpoints") or []
    checkpoint_ids = {row.get("id") for row in checkpoints}
    checkpoint_by_id = {row.get("id"): row for row in checkpoints}
    slot_by_id = {row.get("id"): row for row in slots}
    turns = (canon.get("story") or {}).get("dialogue_turns") or []
    cast_ids = {row.get("id") for row in (canon.get("world") or {}).get("cast", [])}
    turn_by_id = {row.get("id"): row for row in turns}
    counts = Counter(frame.get("coverage_slot_id") for frame in frames)
    event_ids = {
        event.get("id")
        for scene in canon.get("scenes") or []
        for beat in scene.get("beats") or []
        for event in beat.get("events") or []
    }
    canonical_events = {
        event.get("id"): event
        for scene in canon.get("scenes") or []
        for beat in scene.get("beats") or []
        for event in beat.get("events") or []
    }
    waived_events = {
        row.get("event_id")
        for row in cinema.get("coverage_waivers") or []
        if row.get("approved") and row.get("reason")
    }
    covered_events = {row.get("event_id") for row in slots}

    # Semantic: coverage completeness / taste
    for event_id in sorted(event_ids - covered_events - waived_events):
        findings.append(
            _f(
                "EVENT_COVERAGE_MISSING",
                "coverage",
                "$.cinematic_graph.coverage_slots",
                "Selected event has neither coverage nor an approved waiver (AI review)",
                {"event_id": event_id},
                (str(event_id),),
            )
        )
    for obligation_index, obligation in enumerate(cinema.get("coverage_obligations") or []):
        resolved = [slot_id for slot_id in obligation.get("coverage_slot_ids") or [] if slot_id in slot_by_id]
        if obligation.get("mandatory") and not resolved and obligation.get("event_id") not in waived_events:
            findings.append(
                _f(
                    "COVERAGE_OBLIGATION_UNRESOLVED",
                    "coverage",
                    f"$.cinematic_graph.coverage_obligations[{obligation_index}]",
                    "Mandatory visual obligation is neither covered nor waived (AI review)",
                    {"obligation_id": obligation.get("id")},
                    (str(obligation.get("id")),),
                )
            )

    # Semantic: state replay / checkpoint completeness (AI interpretation)
    for event_id, event in canonical_events.items():
        points = [row for row in checkpoints if row.get("event_id") == event_id and row.get("moment") in {"before", "during", "after"}]
        before = next((row for row in points if row.get("moment") == "before"), None)
        after = next((row for row in points if row.get("moment") == "after"), None)
        if not before or not after:
            findings.append(
                _f(
                    "EVENT_CHECKPOINTS_INCOMPLETE",
                    "state",
                    "$.cinematic_graph.state_checkpoints",
                    "Event lacks before/after checkpoints (AI state review)",
                    {"event_id": event_id},
                    (str(event_id),),
                )
            )
            continue
        try:
            from storyatom.v12.state import reduce_event

            seed = {
                "schema_version": "1.2",
                "timeline_id": before["timeline_id"],
                "story_time_id": before.get("story_time_id") or f"story_time_{before['timeline_id']}",
                "sequence": before["sequence"],
                "cast": before.get("cast") or {},
                "props": before.get("props") or {},
                "checkpoints": [],
                "mutations": [],
            }
            reducer_event = {
                "id": event_id,
                "preconditions": event.get("preconditions") or [],
                "mutations": event.get("state_mutations") or event.get("mutations") or [],
                "postconditions": event.get("postconditions") or [],
            }
            _, replayed = reduce_event(seed, reducer_event)
            stored_by_transition = {
                (row.get("moment"), tuple(row.get("transition_ids") or [])): row for row in points
            }
            for replay in replayed:
                stored = stored_by_transition.get((replay.get("moment"), tuple(replay.get("transition_ids") or [])))
                if not stored or any(
                    stored.get(field) != replay.get(field)
                    for field in ("cast", "props", "transient", "transition_index")
                ):
                    findings.append(
                        _f(
                            "STATE_REPLAY_MISMATCH",
                            "state",
                            "$.cinematic_graph.state_checkpoints",
                            "Stored checkpoint differs from deterministic helper replay (AI review; not reject)",
                            {
                                "event_id": event_id,
                                "moment": replay.get("moment"),
                                "transition_ids": replay.get("transition_ids"),
                            },
                            (str(event_id),),
                        )
                    )
        except (KeyError, ValueError, TypeError) as exc:
            findings.append(
                _f(
                    "STATE_REPLAY_ILLEGAL",
                    "state",
                    "$.canon_graph.scenes",
                    f"State helper could not replay event (AI review): {exc}",
                    {"event_id": event_id},
                    (str(event_id),),
                )
            )

    known_slots = {row.get("id") for row in slots}
    for index, slot in enumerate(slots):
        slot_id = slot.get("id")
        # Technical: every *scheduled* sealed slot must have exactly one frame result
        if slot.get("sealed") is not False and counts[slot_id] != 1:
            findings.append(
                make_finding(
                    code="COVERAGE_SLOT_FRAME_COUNT" if counts[slot_id] != 1 else "MISSING_SCHEDULED_FRAME_OUTPUT",
                    phase_owner="coverage",
                    path=f"$.cinematic_graph.coverage_slots[{index}]",
                    message="Scheduled coverage slot did not return exactly one usable frame",
                    evidence={"frame_count": counts[slot_id], "slot_id": slot_id},
                    affected_ids=tuple([slot_id] if slot_id else []),
                    domain="technical",
                    blocking=True,
                    severity="error",
                )
            )
        for field in ("checkpoint_before_id", "checkpoint_after_id"):
            if slot.get(field) and slot.get(field) not in checkpoint_ids:
                findings.append(
                    make_finding(
                        code="COVERAGE_CHECKPOINT_DANGLING",
                        phase_owner="state",
                        path=f"$.cinematic_graph.coverage_slots[{index}].{field}",
                        message="Coverage slot checkpoint does not resolve",
                        evidence={"target": slot.get(field)},
                        domain="technical",
                        blocking=True,
                        severity="error",
                    )
                )
        before_point = checkpoint_by_id.get(slot.get("checkpoint_before_id"))
        after_point = checkpoint_by_id.get(slot.get("checkpoint_after_id"))
        if before_point and after_point and (
            before_point.get("event_id") != slot.get("event_id")
            or after_point.get("event_id") != slot.get("event_id")
            or before_point.get("timeline_id") != after_point.get("timeline_id")
            or int(before_point.get("sequence", 0)) > int(after_point.get("sequence", 0))
        ):
            findings.append(
                make_finding(
                    code="COVERAGE_CHECKPOINT_BINDING_INVALID",
                    phase_owner="state",
                    path=f"$.cinematic_graph.coverage_slots[{index}]",
                    message="Coverage checkpoints must share the slot event/timeline and legal sequence",
                    evidence={
                        "before": before_point.get("id"),
                        "after": after_point.get("id"),
                        "event_id": slot.get("event_id"),
                    },
                    domain="technical",
                    blocking=True,
                    severity="error",
                )
            )
        if slot.get("transition_ids") and after_point and not set(slot["transition_ids"]).issubset(
            set(after_point.get("transition_ids") or [])
        ):
            findings.append(
                _f(
                    "COVERAGE_TRANSITION_CHECKPOINT_MISMATCH",
                    "state",
                    f"$.cinematic_graph.coverage_slots[{index}].transition_ids",
                    "Transition coverage vs checkpoint mismatch (AI review)",
                    {
                        "slot_transitions": slot.get("transition_ids"),
                        "checkpoint_transitions": after_point.get("transition_ids"),
                    },
                    tuple([slot.get("id")] if slot.get("id") else []),
                )
            )

    for index, frame in enumerate(frames):
        if frame.get("coverage_slot_id") not in known_slots:
            findings.append(
                make_finding(
                    code="FRAME_COVERAGE_DANGLING",
                    phase_owner="coverage",
                    path=f"$.cinematic_graph.frames[{index}].coverage_slot_id",
                    message="Frame does not resolve a sealed coverage slot",
                    evidence={"target": frame.get("coverage_slot_id")},
                    affected_ids=(str(frame.get("id")),),
                    domain="technical",
                    blocking=True,
                    severity="error",
                )
            )
            continue
        slot = slot_by_id[frame["coverage_slot_id"]]
        expected_turn_id = slot.get("dialogue_turn_id")
        expected_role = slot.get("dialogue_role") or "none"
        # Semantic dialogue binding / performance
        if frame.get("dialogue_turn_id") != expected_turn_id or frame.get("dialogue_role") != expected_role:
            findings.append(
                _f(
                    "FRAME_DIALOGUE_SLOT_DRIFT",
                    "dialogue",
                    f"$.cinematic_graph.frames[{index}]",
                    "Frame dialogue turn/role differs from coverage slot (AI review)",
                    {
                        "expected_turn_id": expected_turn_id,
                        "actual_turn_id": frame.get("dialogue_turn_id"),
                        "expected_role": expected_role,
                        "actual_role": frame.get("dialogue_role"),
                    },
                    (str(frame.get("id")),),
                )
            )
        turn = turn_by_id.get(expected_turn_id) if expected_turn_id else None
        if turn and (
            frame.get("speaker_cast_id") != turn.get("speaker_cast_id")
            or frame.get("listener_cast_ids") != turn.get("listener_cast_ids")
        ):
            findings.append(
                _f(
                    "FRAME_DIALOGUE_PARTICIPANT_DRIFT",
                    "dialogue",
                    f"$.cinematic_graph.frames[{index}]",
                    "Frame speaker/listeners differ from dialogue turn (AI review)",
                    {
                        "expected_speaker": turn.get("speaker_cast_id"),
                        "actual_speaker": frame.get("speaker_cast_id"),
                    },
                    (str(frame.get("id")), str(expected_turn_id)),
                )
            )
        if not turn and (frame.get("speaker_cast_id") is not None or frame.get("listener_cast_ids")):
            findings.append(
                _f(
                    "FRAME_DIALOGUE_PARTICIPANT_WITHOUT_TURN",
                    "dialogue",
                    f"$.cinematic_graph.frames[{index}]",
                    "Frame carries speaker/listener without bound turn (AI review)",
                    {},
                    (str(frame.get("id")),),
                )
            )
        checkpoint = checkpoint_by_id.get(slot.get("checkpoint_before_id"))
        if slot.get("moment_within_event") == "after":
            checkpoint = checkpoint_by_id.get(slot.get("checkpoint_after_id"))
        elif slot.get("transition_ids") and slot.get("moment_within_event") in {"during", "transition", "static"}:
            transitions = set(slot.get("transition_ids") or [])
            checkpoint = next(
                (
                    row
                    for row in checkpoints
                    if row.get("event_id") == slot.get("event_id")
                    and row.get("moment") == "during"
                    and (not transitions or transitions.intersection(row.get("transition_ids") or []))
                ),
                checkpoint,
            )
        visible = frame.get("visible") or {}
        if checkpoint:
            for pointer_index, pointer in enumerate(visible.get("cast_age_state") or []):
                expected = (checkpoint.get("cast") or {}).get(pointer.get("cast_id"))
                for field in (
                    "age_id",
                    "wardrobe_state_id",
                    "condition_state_id",
                    "grooming_state_id",
                    "transformation_state_id",
                ):
                    if expected is None or pointer.get(field) != expected.get(field):
                        findings.append(
                            _f(
                                "FRAME_CAST_CHECKPOINT_DRIFT",
                                "state",
                                f"$.cinematic_graph.frames[{index}].visible.cast_age_state[{pointer_index}].{field}",
                                "Visible cast state differs from checkpoint (AI review)",
                                {
                                    "expected": None if expected is None else expected.get(field),
                                    "actual": pointer.get(field),
                                    "checkpoint_id": checkpoint.get("id"),
                                },
                                (str(frame.get("id")), str(pointer.get("cast_id"))),
                            )
                        )
            for pointer_index, pointer in enumerate(visible.get("prop_state") or []):
                expected = (checkpoint.get("props") or {}).get(pointer.get("prop_id"))
                for field in ("holder_id", "condition_state_id", "location_id", "container_id", "visible"):
                    if expected is None or pointer.get(field) != expected.get(field):
                        findings.append(
                            _f(
                                "FRAME_PROP_CHECKPOINT_DRIFT",
                                "state",
                                f"$.cinematic_graph.frames[{index}].visible.prop_state[{pointer_index}].{field}",
                                "Visible prop state differs from checkpoint (AI review)",
                                {
                                    "expected": None if expected is None else expected.get(field),
                                    "actual": pointer.get(field),
                                    "checkpoint_id": checkpoint.get("id"),
                                },
                                (str(frame.get("id")), str(pointer.get("prop_id"))),
                            )
                        )

    try:
        validate_dialogue(turns, cast_ids=cast_ids)
    except (KeyError, ValueError) as exc:
        findings.append(
            _f(
                "DIALOGUE_CANON_INVALID",
                "dialogue",
                "$.canon_graph.story.dialogue_turns",
                str(exc),
                {},
            )
        )

    rep_states = cinema.get("rep_states") or []
    if frames and not rep_states:
        findings.append(
            make_finding(
                code="REP_STATE_MISSING",
                phase_owner="rep",
                path="$.cinematic_graph.rep_states",
                message="Frames require stored bounded REP coordination state",
                domain="technical",
                blocking=True,
                severity="error",
            )
        )
    for index, state in enumerate(rep_states):
        if state.get("exit_reason") not in {"converged", "max_rounds", "oscillation_detected"} or int(
            state.get("rounds", 0)
        ) > 4:
            findings.append(
                make_finding(
                    code="REP_EXIT_INVALID",
                    phase_owner="rep",
                    path=f"$.cinematic_graph.rep_states[{index}]",
                    message="REP did not exit under a declared bounded rule",
                    evidence={"exit_reason": state.get("exit_reason"), "rounds": state.get("rounds")},
                    domain="technical",
                    blocking=True,
                    severity="error",
                )
            )

    projections = cinema.get("prompt_projections") or []
    projection_by_frame = {row.get("frame_id"): row for row in projections}
    for index, frame in enumerate(frames):
        projection = projection_by_frame.get(frame.get("id"))
        if not projection:
            findings.append(
                make_finding(
                    code="PROMPT_PROJECTION_MISSING",
                    phase_owner="prompt",
                    path=f"$.cinematic_graph.frames[{index}]",
                    message="Frame lacks a prompt projection artifact",
                    affected_ids=(str(frame.get("id")),),
                    domain="technical",
                    blocking=True,
                    severity="error",
                )
            )
            continue
        if projection.get("frame_hash") != stable_hash(frame):
            findings.append(
                make_finding(
                    code="PROMPT_FRAME_HASH_MISMATCH",
                    phase_owner="prompt",
                    path=f"$.cinematic_graph.prompt_projections[{projections.index(projection)}].frame_hash",
                    message="Prompt projection is stale for its frame",
                    evidence={"expected": stable_hash(frame), "actual": projection.get("frame_hash")},
                    affected_ids=(str(frame.get("id")),),
                    domain="technical",
                    blocking=True,
                    severity="error",
                )
            )
        lineage = projection.get("lineage") or {}
        required_lineage = {
            "canon_hash",
            "evidence_ids",
            "coverage_slot_id",
            "checkpoint_before_id",
            "checkpoint_after_id",
            "context_packet_hash",
            "rep_coordination_hash",
        }
        if set(lineage) < required_lineage or lineage.get("canon_hash") != canon.get("canon_hash") or lineage.get(
            "coverage_slot_id"
        ) != frame.get("coverage_slot_id"):
            findings.append(
                make_finding(
                    code="PROMPT_LINEAGE_INCOMPLETE",
                    phase_owner="prompt",
                    path=f"$.cinematic_graph.prompt_projections[{projections.index(projection)}].lineage",
                    message="Prompt lineage incomplete for technical traceability",
                    evidence={"required": sorted(required_lineage), "actual": sorted(lineage)},
                    affected_ids=(str(frame.get("id")),),
                    domain="technical",
                    blocking=True,
                    severity="error",
                )
            )
    if frames and len(projections) != len(frames):
        findings.append(
            make_finding(
                code="PROMPT_PROJECTION_COUNT",
                phase_owner="prompt",
                path="$.cinematic_graph.prompt_projections",
                message="Prompt projections and frames must be one-to-one for scheduled frames",
                evidence={"frames": len(frames), "projections": len(projections)},
                domain="technical",
                blocking=True,
                severity="error",
            )
        )
    return findings


def build_package_review(findings: list[Finding], *, rounds: int = 0) -> dict[str, Any]:
    """Split findings into technical acceptance + AI review metadata."""
    from storyatom.v12.findings import hard_findings, semantic_findings

    hard = hard_findings(findings)
    semantic = semantic_findings(findings)
    return {
        "technical_status": "rejected" if hard else "accepted",
        "ai_review": {
            "status": "warnings" if semantic else "clear",
            "findings": [f.to_dict() for f in semantic],
            "revisions": [],
            "unresolved_questions": [
                f.message or f.code for f in semantic if f.severity in {"warning", "error"}
            ],
            "confidence": None,
            "rounds": rounds,
        },
        "hard_error_count": len(hard),
        "soft_finding_count": len(semantic),
        "package_allowed": not hard,
        "finding_ids": [f.id for f in findings],
        "schema_version": "1.2",
        "producer_version": "storyatom-v1.2",
    }
