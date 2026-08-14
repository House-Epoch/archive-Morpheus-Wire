"""Comic panels receive dialogue lettering + cast blocking like film frames."""

from __future__ import annotations

from pipeline.graph.v5.models import (
    CastNode,
    DialogueLine,
    NarrativeGraphV5,
    ProjectNode,
    SceneNode,
    stamp_content_hash,
)
from pipeline.storyatom.translate import _panel_dialogue, translate_stage3
from pipeline.storyatom.v15_graph import project_frames


def test_project_panel_carries_dialogue_and_cast_age_state() -> None:
    graph = {
        "nodes": [
            {
                "cid": "panel_page_0001_0001",
                "type": "panel",
                "page_id": "page_0001",
                "delivery_order": 1,
                "description": "Ren at the counter",
                "cast_age_state": [
                    "cast_ren at age_ren_grown in state_ren_coat",
                ],
                "prop_state": ["prop_ledger in mode_ledger_shut"],
                "dialogue": [{"id": "dlg_ren_01", "lettering": "whisper"}],
                "scene_id": "scene_0001",
                "beat_id": "beat_scene_0001_0001",
            }
        ]
    }
    frames = project_frames(graph)
    assert len(frames) == 1
    panel = frames[0]
    assert panel["dialogue"] == [{"id": "dlg_ren_01", "lettering": "whisper"}]
    assert panel["visible"]["cast_age_state"][0]["cast_id"] == "cast_ren"
    assert panel["visible"]["cast_age_state"][0]["age_id"] == "age_ren_grown"
    assert panel["visible"]["cast_age_state"][0]["state_id"] == "state_ren_coat"
    assert panel["props_visible"][0]["prop_id"] == "prop_ledger"


def test_panel_dialogue_resolves_id_and_lettering_style() -> None:
    class _Dlg:
        def __init__(self) -> None:
            self.dialogue_id = "dlg_ren_01"
            self.speaker_id = "cast_ren"
            self.speaker_name = "Ren"
            self.text = "Keep the ledger shut."

    rows = _panel_dialogue(
        {
            "dialogue": [{"id": "dlg_ren_01", "lettering": "whisper"}],
        },
        cast_ids={"cast_ren"},
        cast_by_name={"ren": "cast_ren"},
        grid=None,
        index={},
        dialogue_by_id={"dlg_ren_01": _Dlg()},
    )
    assert len(rows) == 1
    assert rows[0]["dialogue_id"] == "dlg_ren_01"
    assert rows[0]["line"] == "Keep the ledger shut."
    assert rows[0]["style"] == "whisper"
    assert rows[0]["speaker"] == "cast_ren"


def test_translate_comic_panels_as_frames_with_blocking(tmp_path) -> None:
    """Stage-3 comic path: panels become frames with dialogue + cast blocking."""
    sandbox = tmp_path / "sb"
    (sandbox / "graph").mkdir(parents=True)
    (sandbox / "source").mkdir(parents=True)
    (sandbox / "source" / "grid.json").write_text(
        '{"rows": [{"r": 1, "text": "Hello"}]}', encoding="utf-8"
    )
    project_graph = {
        "nodes": [
            {
                "cid": "scene_0001",
                "type": "scene",
                "fields": {"title": "The dock", "delivery_order": 1},
            },
            {
                "cid": "beat_scene_0001_0001",
                "type": "beat",
                "fields": {
                    "scene_id": "scene_0001",
                    "of": "scene_0001",
                    "delivery_order": 1,
                    "intent": "Ren keeps the ledger shut",
                    "layout": {"page": 1},
                    "dialogue_block": [
                        {
                            "speaker_id": "cast_ren",
                            "speaker_name": "Ren",
                            "line": "Keep the ledger shut.",
                        }
                    ],
                },
            },
            {
                "cid": "panel_page_0001_0001",
                "type": "panel",
                "fields": {
                    "page_id": "page_0001",
                    "delivery_order": 1,
                    "description": "Ren's hand flat on the ledger",
                    "cast_age_state": [
                        "cast_ren at age_adult in state_coat",
                    ],
                    "dialogue": [{"id": "dlg_beat_scene_0001_0001_001", "lettering": "balloon"}],
                    "scene_id": "scene_0001",
                    "beat_id": "beat_scene_0001_0001",
                },
            },
        ]
    }
    import json

    (sandbox / "graph" / "project_graph.json").write_text(
        json.dumps(project_graph), encoding="utf-8"
    )
    # Seed MW graph the way stage 1 leaves it.
    base = stamp_content_hash(
        NarrativeGraphV5(
            project=ProjectNode(
                project_id="comic_test",
                title="Comic test",
                scope="comic",
            ),
            scenes=[
                SceneNode(
                    scene_id="scene_0001",
                    ordinal=1,
                    number=1,
                    title="The dock",
                )
            ],
            cast=[CastNode(cast_id="cast_ren", name="Ren", role="protagonist")],
            dialogue=[
                DialogueLine(
                    dialogue_id="dlg_beat_scene_0001_0001_001",
                    speaker_id="cast_ren",
                    speaker_name="Ren",
                    text="Keep the ledger shut.",
                )
            ],
        )
    )
    # Stage 3 without include_frame_descriptions still lifts panels.
    out = translate_stage3(sandbox, base, include_frame_descriptions=False)
    assert out.frames, "panels should project as frames"
    panel = out.frames[0]
    assert panel.source_frame_id.startswith("panel_") or panel.frame_id.startswith(
        "panel_"
    )
    assert panel.dialogue_ids, "panel must carry dialogue ids like a frame"
    assert panel.cast_blocking, "cast_age_state must become cast_blocking"
    assert panel.cast_blocking[0].cast_id == "cast_ren"
    assert panel.cast_blocking[0].age_id == "age_adult"
    assert out.pages, "page layout should accumulate"
    # dialogue_map should place the line on panel 1 with balloon style
    dmap = out.pages[0].dialogue_map
    assert dmap
    assert any(
        entry.get("style") == "balloon"
        and "ledger" in str(entry.get("line") or "").lower()
        for entry in dmap
    )
    # Frame dialogue_ids must match page map (same placement path as film frames).
    assert any(entry.get("dialogue_id") in panel.dialogue_ids for entry in dmap)
