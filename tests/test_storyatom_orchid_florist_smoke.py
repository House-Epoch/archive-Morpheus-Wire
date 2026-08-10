"""Smoke: full SA short-film sandbox (orchid florist) → MW graph-v5.

Source sandbox (copied into fixtures):
``story-atom/sandboxes/orchid-florist-short-test-aa113d1d51``

Covers stage-1 identity, stage-4 beats/frames, outline cards, script dialogue,
and Grok clip packing against a real completed wave-9 graph (441 nodes).
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from pipeline.storyatom.translate import translate_stage1, translate_stage4, write_graph
from pipeline.storyatom.v15_graph import load_project_graph
from pipeline.video_clip_plan import MAX_CLIP_SECONDS, pack_frames_into_clips
from web.workspace_dialogue import _graph_dialogue_lines
from web.workspace_graph_v5 import direct_outline_scenes, project_graph_v5_for_workspace
from web.workspace_outline import _build_outline_bible

FIXTURE = (
    Path(__file__).resolve().parent
    / "fixtures"
    / "storyatom_sandbox"
    / "orchid_florist_v15"
)

# External source of truth (optional — fixture is the CI copy).
SOURCE_SANDBOX = Path(
    r"C:\Users\thriv\Documents\Project Box\0.creation engine\story-atom"
    r"\sandboxes\orchid-florist-short-test-aa113d1d51"
)


@pytest.fixture(autouse=True)
def _no_vendor_root_override(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("MORPHEUSWIRE_VENDORS_ROOT", raising=False)


def test_orchid_fixture_present_and_rich() -> None:
    assert (FIXTURE / "graph" / "project_graph.json").is_file()
    assert (FIXTURE / "source" / "grid.json").is_file()
    payload = load_project_graph(FIXTURE)
    assert payload is not None
    assert payload.get("format") == "storyatom.graph/v1.5"
    counts = payload.get("counts") or {}
    by_type = counts.get("by_type") if isinstance(counts.get("by_type"), dict) else {}
    assert int(by_type.get("cast") or 0) >= 4
    assert int(by_type.get("scene") or 0) >= 3
    assert int(by_type.get("frame") or 0) >= 50
    assert int(by_type.get("beat") or 0) >= 20
    assert int(by_type.get("dlg") or 0) >= 10


def test_orchid_stage1_preserves_cast_role_station_and_dialogue() -> None:
    sa = load_project_graph(FIXTURE)
    assert sa is not None
    cast_nodes = [n for n in sa.get("nodes") or [] if n.get("type") == "cast"]
    assert cast_nodes
    fields0 = cast_nodes[0].get("fields") or {}

    graph = translate_stage1(
        FIXTURE,
        project_name="orchid florist short",
        project_id="orchid_florist_smoke",
        scope="short_story",
        creative_freedom="creative",
        media_style="live_clear",
        media_style_prefix="cinematic live action",
    )

    assert len(graph.cast) >= 4
    assert len(graph.scenes) >= 3
    assert len(graph.locations) >= 3
    assert len(graph.dialogue) >= 10
    # Role + station (shell summary) from SA fields
    by_id = {c.cast_id: c for c in graph.cast}
    # Machine ids preserved (cast_* not slugified display names)
    assert all(cid.startswith("cast_") for cid in by_id)
    sample = next(iter(by_id.values()))
    assert sample.role or sample.description
    # At least one cast carries a non-empty station-style description
    assert any((c.description or "").strip() for c in graph.cast)

    # Dialogue text survives (not empty) and uses machine dlg_ ids
    assert any((d.text or "").strip() for d in graph.dialogue)
    assert all(d.dialogue_id.startswith("dlg_") for d in graph.dialogue)

    # Scene machine ids
    assert all(s.scene_id.startswith("scene_") for s in graph.scenes)
    assert any((s.title or "").strip() for s in graph.scenes)

    # Spot-check first SA cast name appears
    sa_name = str(fields0.get("name") or "")
    if sa_name:
        assert any(c.name == sa_name for c in graph.cast)


def test_orchid_stage4_beats_frames_and_clip_pack() -> None:
    stage1 = translate_stage1(
        FIXTURE,
        project_name="orchid florist short",
        project_id="orchid_florist_smoke",
        scope="short_story",
        creative_freedom="creative",
        media_style="live_clear",
        media_style_prefix="cinematic live action",
    )
    graph = translate_stage4(FIXTURE, stage1)

    assert len(graph.beats) >= 20
    assert len(graph.frames) >= 50
    # Frames carry shot prose from SA composition
    with_prompt = [f for f in graph.frames if (f.image_prompt or "").strip()]
    assert len(with_prompt) >= 40
    # Parent beat links
    beat_ids = {b.beat_id for b in graph.beats}
    assert any(f.beat_id in beat_ids for f in graph.frames)

    clips = pack_frames_into_clips(graph)
    assert clips
    assert all(c.duration_seconds <= MAX_CLIP_SECONDS for c in clips)
    assert all(c.video_prompt.strip() for c in clips)
    assert any("–" in c.video_prompt or "-" in c.video_prompt for c in clips)
    # Multi-frame continuous packs when camera continuity allows
    assert any(c.continuous_pack for c in clips) or all(
        len(c.frame_ids) == 1 for c in clips
    )


def test_orchid_outline_and_script_surfaces(tmp_path: Path) -> None:
    stage1 = translate_stage1(
        FIXTURE,
        project_name="orchid florist short",
        project_id="orchid_florist_smoke",
        scope="short_story",
        creative_freedom="creative",
        media_style="live_clear",
        media_style_prefix="cinematic live action",
    )
    graph = translate_stage4(FIXTURE, stage1)
    write_graph(tmp_path, graph)

    raw = json.loads((tmp_path / "graph" / "narrative_graph.v5.json").read_text(encoding="utf-8"))
    projected = project_graph_v5_for_workspace(raw)

    # Outline
    bible = _build_outline_bible(tmp_path)
    premise = str((bible.get("summary") or {}).get("storyPremise") or "")
    assert len(premise) > 40
    assert len(bible.get("cast") or []) >= 4
    assert len(bible.get("locations") or []) >= 3
    assert len(bible.get("narratives") or []) >= 1

    scenes = direct_outline_scenes(raw)
    assert len(scenes) >= 3
    assert any(str(s.get("title") or "").strip() for s in scenes)

    # Script — dialogue lines via workspace projection (registry shape)
    lines = _graph_dialogue_lines(projected)
    assert len(lines) >= 10
    assert any(str(row.get("line") or "").strip() for row in lines)
    assert any(str(row.get("speaker") or row.get("castId") or "").strip() for row in lines)


def test_orchid_source_sandbox_matches_fixture_when_present() -> None:
    """If the live SA sandbox is on disk, fixture should be the same graph format."""
    if not SOURCE_SANDBOX.is_dir():
        pytest.skip("source orchid sandbox not present on this machine")
    source_graph = SOURCE_SANDBOX / "graph" / "project_graph.json"
    if not source_graph.is_file():
        pytest.skip("source project_graph.json missing")
    fixture = load_project_graph(FIXTURE)
    live = json.loads(source_graph.read_text(encoding="utf-8"))
    assert fixture is not None
    assert fixture.get("format") == live.get("format") == "storyatom.graph/v1.5"
    # Same project id family
    assert "orchid" in str(live.get("project") or "").lower() or "orchid" in str(
        (live.get("counts") or {})
    )
    assert int((fixture.get("counts") or {}).get("nodes") or 0) == int(
        (live.get("counts") or {}).get("nodes") or 0
    )
