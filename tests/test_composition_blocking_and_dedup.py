"""Regression tests for the entity/dialogue redundancy + lost-composition-
blocking audit.

These tests cover three behavioural fixes landed on the
`build_shot_packet` / `_build_blocking_lines` / `_shot_intent_lines` path:

1. `FrameComposition.blocking` (the free-text "Blocking" textarea exposed
   by the DetailPanel and also populated by the frame enricher) now
   reaches the prompt as the first BLOCKING line, tagged as an "Authored
   stage direction". Previously it was saved on the graph, round-tripped
   through the manifest, and silently dropped at prompt assembly.

2. Reciprocal cast <-> prop interactions (`CastFrameState.prop_relations`
   vs `PropFrameState.interacting_cast`) are no longer emitted twice in
   BLOCKING. The cast side is canonical; the prop side is filtered.

3. `ShotIntent` now carries the remaining composition fields
   (`placement`, `grouping`, `transition`, `rule`) so the image/video
   prompt sees the authored composition detail the user or enricher set.

The fourth fix (dialogue speaker-name drift in `check_continuity`) also
gets a smoke test here — keeps the regression suite for this audit in
one place.
"""

from __future__ import annotations

from pathlib import Path

from graph.api import build_shot_packet, check_continuity
from graph.prompt_assembler import _shot_intent_lines
from graph.schema import (
    CastFrameRole,
    CastFrameState,
    PropFrameRole,
    PropFrameState,
)
from tests.live_smoke_graph import build_live_smoke_graph


def test_authored_composition_blocking_reaches_shot_packet(tmp_path: Path) -> None:
    """Blocking textarea free-text must survive round-trip into ShotPacket
    and appear only once, in BLOCKING (not mirrored in SHOT INTENT)."""
    graph = build_live_smoke_graph(tmp_path)
    frame = graph.frames["f_002"]
    frame.composition.blocking = (
        "Nova steps in from frame-left, pager raised to eye line"
    )

    packet = build_shot_packet(graph, "f_002")

    assert packet.blocking, "ShotPacket.blocking should not be empty"
    first = packet.blocking[0]
    assert first.startswith("Authored stage direction:"), first
    assert "Nova steps in from frame-left" in first
    assert "pager raised to eye line" in first

    # SHOT INTENT has no dedicated carrier for the free-text blocking
    # field, so it must NOT echo this content anywhere.
    rendered_intent = "\n".join(line for line in _shot_intent_lines(packet) if line)
    assert "Nova steps in from frame-left" not in rendered_intent


def test_composition_detail_fields_flow_through_shot_intent_only(tmp_path: Path) -> None:
    """placement / grouping / transition / rule are carried by SHOT INTENT
    alone. They must NOT be duplicated into the BLOCKING authored line
    — doing so would reintroduce exactly the kind of redundancy this
    audit set out to eliminate."""
    graph = build_live_smoke_graph(tmp_path)
    frame = graph.frames["f_002"]
    frame.composition.blocking = ""  # isolate the structured-field path
    frame.composition.placement = "lower-third"
    frame.composition.grouping = "Nova isolated, pager foreground"
    frame.composition.transition = "hard cut from wide"
    frame.composition.rule = "rule_of_thirds"

    packet = build_shot_packet(graph, "f_002")

    assert packet.shot_intent.placement == "lower-third"
    assert packet.shot_intent.grouping == "Nova isolated, pager foreground"
    assert packet.shot_intent.transition == "hard cut from wide"
    assert packet.shot_intent.rule == "rule_of_thirds"

    rendered_intent = "\n".join(line for line in _shot_intent_lines(packet) if line)
    assert "placement lower-third" in rendered_intent
    assert "grouping Nova isolated, pager foreground" in rendered_intent
    assert "rule rule_of_thirds" in rendered_intent
    assert "Transition in: hard cut from wide" in rendered_intent

    # BLOCKING must not restate any of the structured composition fields
    # that SHOT INTENT already carries.
    authored_lines = [
        line for line in packet.blocking
        if line.startswith("Authored stage direction:")
    ]
    assert authored_lines == [], (
        f"structured composition fields leaked into BLOCKING: {authored_lines!r}"
    )
    blocking_text = "\n".join(packet.blocking)
    for fragment in (
        "lower-third",
        "Nova isolated, pager foreground",
        "hard cut from wide",
        "rule_of_thirds",
    ):
        assert fragment not in blocking_text, (
            f"{fragment!r} must appear only in SHOT INTENT, not in BLOCKING"
        )


def test_authored_blocking_and_structured_fields_coexist_single_emission(
    tmp_path: Path,
) -> None:
    """When both the free-text `blocking` and the structured composition
    fields are set, BLOCKING carries only the free-text line and SHOT
    INTENT carries only the structured fields — neither echoes the other."""
    graph = build_live_smoke_graph(tmp_path)
    frame = graph.frames["f_002"]
    frame.composition.blocking = "Nova steps in from frame-left"
    frame.composition.placement = "lower-third"
    frame.composition.grouping = "Nova isolated, pager foreground"

    packet = build_shot_packet(graph, "f_002")

    authored_lines = [
        line for line in packet.blocking
        if line.startswith("Authored stage direction:")
    ]
    assert len(authored_lines) == 1
    assert "Nova steps in from frame-left" in authored_lines[0]
    assert "lower-third" not in authored_lines[0]
    assert "Nova isolated" not in authored_lines[0]

    rendered_intent = "\n".join(line for line in _shot_intent_lines(packet) if line)
    assert "placement lower-third" in rendered_intent
    assert "grouping Nova isolated, pager foreground" in rendered_intent
    assert "Nova steps in from frame-left" not in rendered_intent


def test_blocking_dedups_reciprocal_cast_prop_interaction(tmp_path: Path) -> None:
    """PropFrameState.interacting_cast must not re-state a relation the
    cast side already emitted via CastFrameState.prop_relations."""
    graph = build_live_smoke_graph(tmp_path)

    # The smoke graph already sets cast_nova.props_held=[prop_signal_pager]
    # and pager.holder_cast_id=cast_nova. Switch both sides to the structured
    # `prop_relations` / `interacting_cast` form so we exercise the new
    # dedup path on a canonical graph.
    cast_state = graph.cast_frame_states["cast_nova@f_002"]
    cast_state.props_held = []
    cast_state.prop_relations = {"prop_signal_pager": "examining"}

    prop_state = graph.prop_frame_states["prop_signal_pager@f_002"]
    prop_state.holder_cast_id = None
    prop_state.interacting_cast = {"cast_nova": "examining"}

    packet = build_shot_packet(graph, "f_002")

    cast_lines = [line for line in packet.blocking if line.startswith("Nova")]
    assert cast_lines, f"expected cast-side blocking line, got {packet.blocking!r}"
    assert any("examining" in line and "pager" in line.lower() for line in cast_lines), (
        f"cast-side line missing active verb: {cast_lines!r}"
    )

    # The prop-side line "signal pager | at in_hand | examined by Nova"
    # would be pure reciprocity with the cast side. After dedup, that
    # line either drops entirely or survives only with non-reciprocal
    # info — it must NOT carry the "examined by" phrase.
    prop_lines = [
        line for line in packet.blocking
        if "signal pager" in line.lower() or line.lower().startswith("pager")
    ]
    for line in prop_lines:
        assert "examined by" not in line, (
            f"prop-side line duplicated the cast-side relation: {line!r}"
        )


def test_blocking_keeps_prop_line_when_no_reciprocal_cast_claim(tmp_path: Path) -> None:
    """If a prop's interacting_cast is NOT mirrored on the cast side,
    the prop-anchored line still renders — dedup must be surgical."""
    graph = build_live_smoke_graph(tmp_path)

    # Scrub the cast side entirely so there is nothing to dedup against.
    cast_state = graph.cast_frame_states["cast_nova@f_002"]
    cast_state.props_held = []
    cast_state.prop_relations = {}

    # Put the relation only on the prop side. Promote visibility so the
    # prop line has at least one attribute beyond the name.
    prop_state = graph.prop_frame_states["prop_signal_pager@f_002"]
    prop_state.holder_cast_id = None
    prop_state.interacting_cast = {"cast_nova": "looking_at"}

    packet = build_shot_packet(graph, "f_002")

    prop_lines = [
        line for line in packet.blocking
        if "signal pager" in line.lower()
    ]
    assert prop_lines, f"expected prop-side line, got {packet.blocking!r}"
    assert any("looked at by Nova" in line for line in prop_lines), (
        f"prop-side line lost the unique interaction: {prop_lines!r}"
    )


def test_check_continuity_flags_dialogue_speaker_name_drift(tmp_path: Path) -> None:
    """If DialogueNode.speaker drifts from graph.cast[cast_id].name,
    check_continuity emits a warning-severity conflict."""
    graph = build_live_smoke_graph(tmp_path)
    # The live_smoke_graph helper creates Nova — rename her cast node
    # without touching the dialogue. This models a UI rename flow that
    # forgot to cascade into dialogue.speaker.
    graph.cast["cast_nova"].name = "Nova Reyes"
    assert graph.dialogue["dlg_001"].speaker == "Nova"

    conflicts = check_continuity(graph, "f_002")
    drift = [c for c in conflicts if c.conflict_type == "dialogue_speaker_name_drift"]
    assert drift, f"expected speaker-name drift warning, got {conflicts!r}"
    assert drift[0].severity == "warning"
    assert "Nova" in drift[0].reason and "Nova Reyes" in drift[0].reason


def test_check_continuity_quiet_when_dialogue_speaker_matches(tmp_path: Path) -> None:
    """Baseline: aligned speaker/cast names must NOT trigger a drift warning."""
    graph = build_live_smoke_graph(tmp_path)
    assert graph.dialogue["dlg_001"].speaker == graph.cast["cast_nova"].name

    conflicts = check_continuity(graph, "f_002")
    drift = [c for c in conflicts if c.conflict_type == "dialogue_speaker_name_drift"]
    assert drift == []
