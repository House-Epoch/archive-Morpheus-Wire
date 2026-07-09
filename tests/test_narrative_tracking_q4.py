"""Q4: outline gate narrative tracking — spine, entry/exit, wardrobe pass."""

from __future__ import annotations

import json
from pathlib import Path

from pipeline.graph.narrative_tracking import (
    build_outline_gate_packet,
    check_entry_exit_continuity,
    check_story_spine_presence,
    check_wardrobe_state_tags,
    extract_story_spine,
)
from pipeline.graph.schema import (
    BeatNode,
    NarrativeGraph,
    ProjectNode,
    Provenance,
    StorySpine,
)
from web.workspace_outline import _build_skeleton_plan


def _prov(chunk: str = "(q4)") -> Provenance:
    return Provenance(source_prose_chunk=chunk, generated_by="test_q4")


def _graph_with_spine_and_beats(
    *,
    mismatch: bool = False,
) -> NarrativeGraph:
    exit_01 = "Ledger is locked in the iron safe; Lin's hands are empty."
    # No shared content tokens with exit_01 → reciprocity heuristic flags mismatch.
    entry_02 = (
        "Gun drawn in the sunlit alley; strangers shout."
        if mismatch
        else "Ledger is locked in the iron safe; Lin's hands are empty."
    )
    return NarrativeGraph(
        project=ProjectNode(project_id="q4", title="Q4"),
        story_spine=StorySpine(
            logline="A harbor clerk hides a bribe ledger and must choose silence or exposure.",
            arc=[
                "Lin stashes the ledger.",
                "An inspector arrives.",
                "Lin walks out without confessing.",
            ],
            throughline="Will Lin protect the ledger or herself?",
        ),
        beats={
            "beat_01": BeatNode(
                beat_id="beat_01",
                title="Stash",
                beat_intent="Bury evidence.",
                entry_state="Ledger still on the desk.",
                exit_state=exit_01,
                provenance=_prov(),
            ),
            "beat_02": BeatNode(
                beat_id="beat_02",
                title="Inspector",
                beat_intent="Raise pressure.",
                entry_state=entry_02,
                exit_state="Inspector at the desk; Lin unconfessed.",
                provenance=_prov(),
            ),
        },
        beat_order=["beat_01", "beat_02"],
    )


def test_extract_story_spine_from_graph() -> None:
    graph = _graph_with_spine_and_beats()
    spine = extract_story_spine(graph)
    assert "harbor clerk" in spine["logline"].lower()
    assert len(spine["arc"]) == 3
    assert spine["throughline"]


def test_entry_exit_mismatch_finding() -> None:
    graph = _graph_with_spine_and_beats(mismatch=True)
    packet = build_outline_gate_packet(graph=graph)
    kinds = {f["kind"] for f in packet["narrativeFindings"]}
    assert "entry_exit_mismatch" in kinds
    mismatch = next(f for f in packet["narrativeFindings"] if f["kind"] == "entry_exit_mismatch")
    assert mismatch["fromBeatId"] == "beat_01"
    assert mismatch["toBeatId"] == "beat_02"
    assert packet["blocking"] is False


def test_entry_exit_ok_when_reciprocal() -> None:
    graph = _graph_with_spine_and_beats(mismatch=False)
    findings = check_entry_exit_continuity(
        [
            {"id": "beat_01", "entry_state": "A", "exit_state": "Ledger locked in safe."},
            {"id": "beat_02", "entry_state": "Ledger locked in safe.", "exit_state": "B"},
        ]
    )
    assert not any(f["kind"] == "entry_exit_mismatch" for f in findings)


def test_missing_entry_exit_advisory() -> None:
    findings = check_entry_exit_continuity(
        [{"id": "b1", "entry_state": "", "exit_state": ""}]
    )
    kinds = {f["kind"] for f in findings}
    assert "entry_state_missing" in kinds
    assert "exit_state_missing" in kinds


def test_spine_incomplete_findings() -> None:
    findings = check_story_spine_presence({"logline": "", "arc": ["only one"], "throughline": ""})
    assert len(findings) >= 2


def test_wardrobe_pass_noop_when_no_tags() -> None:
    findings = check_wardrobe_state_tags(graph=None, frames={})
    assert len(findings) == 1
    assert findings[0]["kind"] == "wardrobe_pass_noop"
    assert findings[0].get("noop") is True


def test_wardrobe_pass_ok_with_tags() -> None:
    findings = check_wardrobe_state_tags(
        frames={
            "f_001": {
                "cast_visible": [
                    {"cast_id": "cast_lin", "state": "clerk_daywear"},
                ]
            },
            "f_002": {
                "cast_visible": [
                    {"cast_id": "cast_lin", "state": "clerk_daywear"},
                ]
            },
        },
    )
    assert any(f["kind"] == "wardrobe_pass_ok" for f in findings)


def test_build_skeleton_plan_exposes_spine_and_findings(tmp_path: Path) -> None:
    creative = tmp_path / "creative_output"
    creative.mkdir()
    # Minimal graph snapshot the workspace loader can read
    graph_path = creative / "narrative_graph.json"
    graph = _graph_with_spine_and_beats(mismatch=True)
    # workspace loads via load_workspace_graph_data — write where it expects
    # Prefer project-level narrative_graph.json common path
    graph_dir = tmp_path / "graph"
    graph_dir.mkdir()
    (graph_dir / "narrative_graph.json").write_text(
        json.dumps(graph.model_dump(mode="json")),
        encoding="utf-8",
    )
    (creative / "outline_skeleton.md").write_text(
        "///BEAT: id=beat_01 | title=Stash\n"
        "///BEAT: id=beat_02 | title=Inspector\n",
        encoding="utf-8",
    )
    (creative / "manifest.md").write_text(
        "///StorySpine\n"
        "/:logline=A harbor clerk hides a bribe ledger.\n"
        "/:arc=Stash.\n"
        "/:arc=Pressure.\n"
        "/:arc=Exit.\n"
        "/:throughline=Silence or exposure?\n",
        encoding="utf-8",
    )

    plan = _build_skeleton_plan(tmp_path)
    assert plan.get("storySpine")
    assert "harbor clerk" in str(plan["storySpine"].get("logline") or "").lower()
    assert plan.get("narrativeGateBlocking") is False
    findings = plan.get("narrativeFindings") or []
    kinds = {str(f.get("kind") or "") for f in findings if isinstance(f, dict)}
    assert "entry_exit_mismatch" in kinds
    assert any(k.startswith("wardrobe") for k in kinds)
    scenes = plan.get("scenes") or []
    assert len(scenes) == 2
    assert scenes[0].get("entryState") or scenes[0].get("entryConditions")
    assert scenes[0].get("exitState") or scenes[0].get("exitConditions")
    section_kinds = {str(s.get("kind") or "") for s in (plan.get("outlineSections") or [])}
    assert "story_spine" in section_kinds
    assert "narrative_findings" in section_kinds


def test_outline_gate_packet_from_manifest_only() -> None:
    manifest = """\
///StorySpine
/:logline=A clerk hides a ledger.
/:arc=Setup one.
/:arc=Middle two.
/:arc=End three.
/:throughline=Will she confess?
///Beats
/:id=beat_01
/:entry_state=Desk clear.
/:exit_state=Safe locked.
"""
    packet = build_outline_gate_packet(manifest_text=manifest, scenes=[
        {
            "id": "beat_01",
            "entryConditions": "Desk clear.",
            "exitConditions": "Safe locked.",
        },
        {
            "id": "beat_02",
            "entryConditions": "Gun drawn in daylight.",
            "exitConditions": "Gone.",
        },
    ])
    assert "clerk" in packet["storySpine"]["logline"].lower()
    assert any(f["kind"] == "entry_exit_mismatch" for f in packet["narrativeFindings"])
