"""Q1: story_spine + BeatNode narrative fields round-trip and dual-read."""

from __future__ import annotations

from pipeline.graph.schema import (
    BeatNode,
    NarrativeGraph,
    ProjectNode,
    Provenance,
    SceneNode,
    StorySpine,
)
from pipeline.manifest_language import (
    _manifest_extract_beat_blocks,
    _manifest_extract_story_spine,
    _manifest_narrative_issues,
    manifest_skeleton_json_to_marker,
)


def _prov(chunk: str = "(q1 test)") -> Provenance:
    return Provenance(source_prose_chunk=chunk, generated_by="test_q1")


def test_story_spine_and_beat_narrative_roundtrip() -> None:
    graph = NarrativeGraph(
        project=ProjectNode(project_id="q1", title="Q1 Narrative"),
        story_spine=StorySpine(
            logline="A clerk hides a ledger and faces exposure.",
            arc=[
                "She stashes the evidence.",
                "An inspector arrives.",
                "She locks the safe and leaves.",
            ],
            throughline="Will she protect the ledger or herself?",
        ),
        beats={
            "beat_01": BeatNode(
                beat_id="beat_01",
                title="Hide the ledger",
                time_of_day="night",
                cast_present=["cast_lin"],
                primary_location="loc_desk",
                beat_intent="Bury evidence before discovery.",
                scene_intent="Bury evidence before discovery.",
                entry_state="Ledger is on the desk.",
                exit_state="Ledger is locked in the safe.",
                arc_position="She stashes the evidence.",
                kind_hint="action",
                line="Lin hides the ledger in the iron safe.",
                what_happens="Lin slides the ledger into the iron safe as the foghorn moans.",
                dialogue_gist="",
                visual_requirements={"pacing": "tense", "environment_keywords": ["fog", "gaslight"]},
                provenance=_prov(),
            )
        },
        beat_order=["beat_01"],
    )
    payload = graph.model_dump()
    restored = NarrativeGraph.model_validate(payload)
    assert restored.story_spine.logline.startswith("A clerk")
    assert len(restored.story_spine.arc) == 3
    assert restored.story_spine.throughline
    beat = restored.beats["beat_01"]
    assert beat.title == "Hide the ledger"
    assert beat.beat_intent.startswith("Bury")
    assert beat.entry_state.startswith("Ledger is on")
    assert beat.exit_state.startswith("Ledger is locked")
    assert beat.entry_conditions == beat.entry_state  # alias
    assert beat.exit_conditions == beat.exit_state
    assert beat.kind_hint == "action"
    assert "safe" in beat.line.lower()
    assert beat.visual_requirements.get("pacing") == "tense"


def test_legacy_snapshot_without_spine_still_loads() -> None:
    """Additive fields: old graphs without story_spine parse with empty defaults."""
    payload = {
        "project": {"project_id": "legacy", "title": "Old"},
        "beats": {
            "beat_01": {
                "beat_id": "beat_01",
                "time_of_day": "day",
                "primary_location": "loc_a",
                "provenance": {
                    "source_prose_chunk": "(legacy)",
                    "generated_by": "test",
                },
            }
        },
        "beat_order": ["beat_01"],
    }
    graph = NarrativeGraph.model_validate(payload)
    assert graph.story_spine.logline == ""
    assert graph.story_spine.arc == []
    assert graph.beats["beat_01"].entry_state == ""
    assert graph.beats["beat_01"].title == ""


def test_entry_conditions_alias_migrates_on_load() -> None:
    payload = {
        "beat_id": "b1",
        "entry_conditions": "Door opens.",
        "exit_conditions": "Door closes.",
        "scene_intent": "Introduce the threshold.",
    }
    beat = BeatNode.model_validate(payload)
    assert beat.entry_state == "Door opens."
    assert beat.exit_state == "Door closes."
    assert beat.beat_intent == "Introduce the threshold."
    assert beat.scene_intent == "Introduce the threshold."


def test_scene_node_narrative_fields() -> None:
    scene = SceneNode(
        scene_id="beat_01",
        title="Harbor night",
        scene_intent="Establish pressure.",
        entry_state="Fog on the quay.",
        exit_state="Safe is locked.",
        arc_position="Opening",
    )
    data = scene.model_dump()
    restored = SceneNode.model_validate(data)
    assert restored.entry_state == "Fog on the quay."
    assert restored.exit_state == "Safe is locked."
    assert restored.scene_intent == "Establish pressure."


_SKELETON_SAMPLE = """\
///Project
/:id=q1_demo
/:title=Q1 Demo
///StorySpine
/:logline=A harbor clerk hides a bribe ledger and must choose silence or exposure.
/:arc=Lin stashes the ledger as fog closes the harbor.
/:arc=An inspector arrives asking for the night's books.
/:arc=Lin locks the safe and walks out without confessing.
/:throughline=Will Lin protect the ledger or herself?
///World
/:era=1920s
///Cast
/:id=cast_lin
/:name=Lin
/:summary=harbor clerk
//:Age
/:parent_cast_id=cast_lin
/:id=default
/:summary=present
//:State
/:parent_cast_id=cast_lin
/:parent_age_id=default
/:id=clerk_daywear
/:name=clerk daywear
/:summary=work look
///Locations
/:id=loc_harbor
/:name=Harbor
/:summary=quay
//:Sub_Locations
/:parent_location_id=loc_harbor
/:id=loc_harbor_desk
/:name=Desk
/:summary=work desk
///Props
/:id=prop_ledger
/:name=Ledger
/:summary=evidence
///Beats
/:id=beat_01
/:title=Lin hides the ledger
/:time_of_day=night
/:cast_present::cast_lin
/:primary_location::loc_harbor_desk
/:props_present::prop_ledger
/:source_anchor=Lin slid the ledger into the iron safe as the foghorn moaned.
/:beat_intent=Bury evidence before the inspector arrives.
/:entry_state=Ledger still on the desk; foghorn starts.
/:exit_state=Ledger locked in the iron safe; Lin's hands empty.
/:arc_position=Lin stashes the ledger as fog closes the harbor.
/:kind_hint=action
/:line=Lin hides the ledger in the iron safe as the foghorn moans.
/:has_dialogue=false
/:frame_count_hint=1
"""


def test_skeleton_sample_has_nonempty_spine_and_entry_exit() -> None:
    spine = _manifest_extract_story_spine(_SKELETON_SAMPLE)
    assert spine["logline"]
    assert len(spine["arc"]) >= 3
    assert spine["throughline"]
    beats = _manifest_extract_beat_blocks(_SKELETON_SAMPLE)
    assert len(beats) == 1
    beat = beats[0]
    assert beat["title"]
    assert beat["beat_intent"]
    assert beat["entry_state"]
    assert beat["exit_state"]
    assert beat["kind_hint"]
    assert beat["line"]
    assert _manifest_narrative_issues(_SKELETON_SAMPLE) == []


def test_narrative_issues_flag_missing_spine() -> None:
    bare = """\
///Beats
/:id=beat_01
/:title=Only title
/:kind_hint=action
/:line=Something happens.
"""
    issues = _manifest_narrative_issues(bare)
    assert any("logline" in i for i in issues)
    assert any("entry_state" in i for i in issues)
    assert any("exit_state" in i for i in issues)
    assert any("beat_intent" in i for i in issues)


def test_json_skeleton_emits_story_spine_and_narrative_fields() -> None:
    data = {
        "project": {"id": "p", "title": "T"},
        "story_spine": {
            "logline": "A test logline for the whole piece.",
            "arc": ["Setup one.", "Complication two.", "Turn three."],
            "throughline": "Will they succeed?",
        },
        "world": {"era": "now"},
        "cast": [],
        "locations": [],
        "props": [],
        "beats": [
            {
                "id": "beat_01",
                "title": "Open",
                "time_of_day": "day",
                "cast_present": [],
                "primary_location": "loc_room",
                "props_present": [],
                "source_anchor": "Once upon a time in a small room the door opened slowly.",
                "beat_intent": "Establish the room and pressure.",
                "entry_state": "Door closed; room empty.",
                "exit_state": "Door open; light spills in.",
                "arc_position": "Setup one.",
                "kind_hint": "establish",
                "line": "The door opens onto an empty room.",
                "frame_count_hint": 1,
            }
        ],
    }
    marker = manifest_skeleton_json_to_marker(data)
    assert "///StorySpine" in marker
    assert "/:logline=" in marker
    assert marker.count("/:arc=") >= 3
    assert "/:throughline=" in marker
    assert "/:beat_intent=" in marker
    assert "/:entry_state=" in marker
    assert "/:exit_state=" in marker
    spine = _manifest_extract_story_spine(marker)
    assert "test logline" in spine["logline"].lower()
    beats = _manifest_extract_beat_blocks(marker)
    assert beats[0]["entry_state"].startswith("Door closed")
    assert beats[0]["exit_state"].startswith("Door open")
    assert beats[0]["beat_intent"]
