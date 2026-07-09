"""Q3: STORY SPINE PACKET builder + Stage 2 context inject."""

from __future__ import annotations

from pipeline.graph.schema import (
    BeatNode,
    NarrativeGraph,
    ProjectNode,
    Provenance,
    StorySpine,
)
from pipeline.graph.spine_packet import (
    STORY_SPINE_PACKET_MARKER,
    STORY_SPINE_PACKET_MAX_CHARS,
    STORY_SPINE_PACKET_PATH,
    build_story_spine_packet,
    build_story_spine_packet_from_context_files,
    build_story_spine_packet_from_graph,
    build_story_spine_packet_from_manifest,
    spine_packet_cache_suffix,
    spine_packet_cache_token,
    story_spine_packet_enabled,
)
from pipeline.graph.phase2_node_rep import (
    _scene_scoped_context_files,
    _stage2_context_file_block,
)


def _prov() -> Provenance:
    return Provenance(source_prose_chunk="(q3 test)", generated_by="test_q3")


_MANIFEST = """\
///Project
/:id=q3_demo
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
/:summary=clerk
//:Age
/:parent_cast_id=cast_lin
/:id=default
/:summary=present
//:State
/:parent_cast_id=cast_lin
/:parent_age_id=default
/:id=daywear
/:name=daywear
/:summary=work
///Locations
/:id=loc_harbor
/:name=Harbor
/:summary=quay
//:Sub_Locations
/:parent_location_id=loc_harbor
/:id=loc_harbor_desk
/:name=Desk
/:summary=desk
///Props
/:id=prop_ledger
/:name=Ledger
/:summary=evidence
///Beats
/:id=beat_01
/:title=Hide the ledger
/:time_of_day=night
/:cast_present::cast_lin
/:primary_location::loc_harbor_desk
/:props_present::prop_ledger
/:source_anchor=Lin slid the ledger into the iron safe as the foghorn moaned.
/:beat_intent=Bury evidence before the inspector arrives.
/:entry_state=Ledger still on the desk; foghorn starts.
/:exit_state=Ledger locked in the iron safe; Lin hands empty.
/:arc_position=Lin stashes the ledger as fog closes the harbor.
/:kind_hint=action
/:line=Lin hides the ledger in the iron safe.
/:frame_count_hint=1
///Beats
/:id=beat_02
/:title=Inspector arrives
/:time_of_day=night
/:cast_present::cast_lin
/:primary_location::loc_harbor_desk
/:source_anchor=The inspector's boots hit the wet stone of the quay.
/:beat_intent=Raise pressure by putting authority in the room.
/:entry_state=Ledger locked in the iron safe; Lin hands empty.
/:exit_state=Inspector stands at the desk; Lin has not confessed.
/:arc_position=An inspector arrives asking for the night's books.
/:kind_hint=character
/:line=The inspector steps into the customs desk light.
/:frame_count_hint=1
///Beats
/:id=beat_03
/:title=Walk out
/:time_of_day=night
/:cast_present::cast_lin
/:primary_location::loc_harbor_desk
/:source_anchor=Lin locked the safe and walked out into the fog.
/:beat_intent=Close the beat chain with a non-confession exit.
/:entry_state=Inspector stands at the desk; Lin has not confessed.
/:exit_state=Lin is gone into the fog; safe still locked.
/:arc_position=Lin locks the safe and walks out without confessing.
/:kind_hint=action
/:line=Lin locks nothing more and walks out into the fog.
/:frame_count_hint=1
"""


def test_story_spine_packet_defaults_on(monkeypatch) -> None:
    monkeypatch.delenv("MORPHEUSWIRE_STORY_SPINE_PACKET", raising=False)
    assert story_spine_packet_enabled() is True


def test_story_spine_packet_opt_out(monkeypatch) -> None:
    monkeypatch.setenv("MORPHEUSWIRE_STORY_SPINE_PACKET", "0")
    assert story_spine_packet_enabled() is False


def test_packet_from_manifest_nonempty_and_within_budget() -> None:
    packet = build_story_spine_packet_from_manifest(_MANIFEST, target_beat_id="beat_02")
    assert STORY_SPINE_PACKET_MARKER in packet
    assert "logline:" in packet
    assert "throughline:" in packet
    assert "beat_intent:" in packet
    assert "entry_state:" in packet
    assert "exit_state:" in packet
    assert "prev (" in packet or "prev:" in packet
    assert "next (" in packet or "next:" in packet
    assert "Bury evidence" in packet  # prev intent
    assert "non-confession" in packet or "Walk" in packet or "locks" in packet  # next
    assert len(packet) <= STORY_SPINE_PACKET_MAX_CHARS
    assert len(packet) > 100


def test_packet_length_budget_hard_cap() -> None:
    huge_arc = ["A" * 200 for _ in range(7)]
    packet = build_story_spine_packet(
        story_spine={
            "logline": "L" * 300,
            "arc": huge_arc,
            "throughline": "T" * 300,
        },
        beats=[
            {
                "id": "b1",
                "beat_intent": "I" * 200,
                "entry_state": "E" * 200,
                "exit_state": "X" * 200,
                "arc_position": "P" * 200,
                "line": "line " * 50,
            }
        ],
        target_beat_id="b1",
        max_chars=1200,
    )
    assert packet
    assert len(packet) <= 1200
    assert STORY_SPINE_PACKET_MARKER in packet


def test_packet_from_graph() -> None:
    graph = NarrativeGraph(
        project=ProjectNode(project_id="q3", title="Q3"),
        story_spine=StorySpine(
            logline="A clerk hides a ledger.",
            arc=["Stash", "Pressure", "Exit"],
            throughline="Silence or exposure?",
        ),
        beats={
            "beat_01": BeatNode(
                beat_id="beat_01",
                title="Stash",
                beat_intent="Hide evidence.",
                entry_state="Ledger on desk.",
                exit_state="Ledger in safe.",
                provenance=_prov(),
            ),
            "beat_02": BeatNode(
                beat_id="beat_02",
                title="Pressure",
                beat_intent="Inspector arrives.",
                entry_state="Ledger in safe.",
                exit_state="Lin unconfessed.",
                provenance=_prov(),
            ),
        },
        beat_order=["beat_01", "beat_02"],
    )
    packet = build_story_spine_packet_from_graph(graph, target_beat_id="beat_01")
    assert "A clerk hides" in packet
    assert "Hide evidence" in packet
    assert "Inspector arrives" in packet  # next
    assert len(packet) <= 1200


def test_cache_token_changes_when_spine_changes() -> None:
    a = build_story_spine_packet(
        story_spine={"logline": "A", "arc": ["1", "2", "3"], "throughline": "Q?"},
        beats=[{"id": "b1", "beat_intent": "go", "entry_state": "e", "exit_state": "x"}],
        target_beat_id="b1",
    )
    b = build_story_spine_packet(
        story_spine={"logline": "B different", "arc": ["1", "2", "3"], "throughline": "Q?"},
        beats=[{"id": "b1", "beat_intent": "go", "entry_state": "e", "exit_state": "x"}],
        target_beat_id="b1",
    )
    assert spine_packet_cache_token(a) != spine_packet_cache_token(b)
    assert spine_packet_cache_suffix(packet=a).startswith(":sp")


def test_stage2_context_contains_story_spine_marker() -> None:
    context_files = [
        {
            "path": "creative_output/manifest.md",
            "source": "stage1",
            "text": _MANIFEST,
            "sha256": "x",
        }
    ]
    scene = {
        "scene_id": "beat_02",
        "title": "Inspector",
        "location": "loc_harbor_desk",
        "cast_in_scene": ["cast_lin"],
        "prop_in_scene": ["prop_ledger"],
    }
    scoped = _scene_scoped_context_files(context_files, scene)
    paths = [str(item.get("path") or "") for item in scoped]
    assert any(p.endswith(STORY_SPINE_PACKET_PATH) or p == STORY_SPINE_PACKET_PATH for p in paths)
    packet_item = next(
        item for item in scoped if str(item.get("source") or "") == "q3_spine_packet"
    )
    assert STORY_SPINE_PACKET_MARKER in packet_item["text"]
    assert len(packet_item["text"]) <= STORY_SPINE_PACKET_MAX_CHARS

    block = _stage2_context_file_block(scoped)
    assert STORY_SPINE_PACKET_MARKER in block
    assert "story_spine_packet" in block


def test_stage2_packet_disabled(monkeypatch) -> None:
    monkeypatch.setenv("MORPHEUSWIRE_STORY_SPINE_PACKET", "off")
    context_files = [
        {
            "path": "creative_output/manifest.md",
            "source": "stage1",
            "text": _MANIFEST,
            "sha256": "x",
        }
    ]
    scene = {"scene_id": "beat_01", "cast_in_scene": [], "prop_in_scene": []}
    scoped = _scene_scoped_context_files(context_files, scene)
    assert not any(str(item.get("source") or "") == "q3_spine_packet" for item in scoped)
    assert build_story_spine_packet_from_context_files(context_files, "beat_01") == ""


def test_empty_inputs_yield_empty_packet() -> None:
    assert build_story_spine_packet(story_spine={}, beats=[]) == ""
    assert build_story_spine_packet_from_manifest("///Project\n/:id=x\n") == ""
