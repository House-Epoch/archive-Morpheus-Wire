"""Agent edits as an overlay branch: scope, precedence, and non-destruction.

The properties here are the ones that make a branch trustworthy rather than a
second way to lose an edit:

* a branch shadows exactly the dirty closure of its root — no more;
* the authored graph is never mutated;
* a field the base schema has no home for is REPORTED, never silently dropped;
* branch media sits beside the authored media instead of overwriting it.
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

from pipeline.ensemble.spec import PIPELINE_ENGINE
from pipeline.graph.v5.models import NarrativeGraphV5
from pipeline.graph.v5.overlay import (
    OverlayError,
    apply_overlays,
    branch_media_path,
    load_overlays,
    plan_overlay,
    resolve_media,
    save_overlay,
)


def _graph() -> NarrativeGraphV5:
    return NarrativeGraphV5.model_validate(
        {
            "schema_version": 5,
            "project": {
                "project_id": "p",
                "pipeline_engine": PIPELINE_ENGINE,
                "gates": [
                    {"name": n, "status": "approved", "revision": 1}
                    for n in ("outline", "entity", "references", "script", "timeline", "video")
                ],
            },
            "cast": [{"cast_id": "cast_ines", "name": "Ines Varo"}],
            "props": [],
            "locations": [{"location_id": "loc_rig", "name": "Anvil Nine"}],
            "scenes": [{"scene_id": "scene_1", "title": "Descent", "ordinal": 1}],
            # location_id matters: a location reaches its frames through
            # beat.location_id -> act -> frame, not through the frame directly.
            "beats": [
                {
                    "beat_id": "beat_1",
                    "scene_id": "scene_1",
                    "ordinal": 1,
                    "location_id": "loc_rig",
                }
            ],
            "frames": [
                {
                    "frame_id": "f_001",
                    "beat_id": "beat_1",
                    "scene_id": "scene_1",
                    "location_id": "loc_rig",
                    "visible_entity_ids": ["cast_ines"],
                }
            ],
            "dialogue": [],
            "dirty": [],
        }
    )


def _name_of(graph: NarrativeGraphV5, location_id: str) -> str:
    return next(l.name for l in graph.locations if l.location_id == location_id)


# ── scope is the dirty closure ──────────────────────────────────────────

def test_branch_scope_reaches_the_frames_the_edit_invalidates() -> None:
    overlay = plan_overlay(
        _graph(), kind="entity", target_id="loc_rig", fields={"name": "Deepwater Sixteen"}
    )
    scope = set(overlay.scope)

    assert ("entity", "loc_rig") in scope
    assert ("frame", "f_001") in scope, "the frame built from this location is in the branch"


def test_branch_over_an_unknown_node_is_refused() -> None:
    """A branch that can only resolve to nothing is a bug, not an empty branch."""
    with pytest.raises(OverlayError, match="no entity node"):
        plan_overlay(_graph(), kind="entity", target_id="loc_nope", fields={"name": "x"})


def test_branch_with_no_fields_is_refused() -> None:
    with pytest.raises(OverlayError, match="shadow nothing"):
        plan_overlay(_graph(), kind="entity", target_id="loc_rig", fields={})


# ── resolution: the counterfactual read ─────────────────────────────────

def test_overlay_changes_what_the_graph_says() -> None:
    graph = _graph()
    overlay = plan_overlay(
        graph, kind="entity", target_id="loc_rig", fields={"name": "Deepwater Sixteen"}
    )
    resolved = apply_overlays(graph, [overlay])

    assert _name_of(resolved.graph, "loc_rig") == "Deepwater Sixteen"
    assert "entity:loc_rig.name" in resolved.applied


def test_the_authored_graph_is_never_mutated() -> None:
    """The whole point: the base survives so Story Atom can re-author over it."""
    graph = _graph()
    overlay = plan_overlay(
        graph, kind="entity", target_id="loc_rig", fields={"name": "Deepwater Sixteen"}
    )
    apply_overlays(graph, [overlay])

    assert _name_of(graph, "loc_rig") == "Anvil Nine"


def test_a_field_the_schema_has_no_home_for_is_reported_not_dropped() -> None:
    """CastNode is _Strict and carries no prose field.

    Silently discarding this is the failure the overlay exists to end — it is
    how "no field in this update is writable" became an edit that vanished.
    """
    graph = _graph()
    overlay = plan_overlay(
        graph, kind="entity", target_id="cast_ines", fields={"backstory": "grew up dockside"}
    )
    resolved = apply_overlays(graph, [overlay])

    assert "entity:cast_ines.backstory" in resolved.unsupported
    assert resolved.applied == []


def test_dict_fields_merge_rather_than_replace() -> None:
    """Setting one phenotype key must not wipe the descriptors beside it."""
    graph = _graph()
    seeded = apply_overlays(
        graph,
        [plan_overlay(graph, kind="entity", target_id="cast_ines",
                      fields={"phenotype": {"hair": "cropped"}})],
    ).graph
    resolved = apply_overlays(
        seeded,
        [plan_overlay(seeded, kind="entity", target_id="cast_ines",
                      fields={"phenotype": {"appearance": "burn scar, right forearm"}})],
    )
    phenotype = next(c for c in resolved.graph.cast if c.cast_id == "cast_ines").phenotype

    assert phenotype["hair"] == "cropped"
    assert phenotype["appearance"] == "burn scar, right forearm"


def test_a_rejected_branch_is_not_applied() -> None:
    """Turning a branch off must not require deleting its record."""
    graph = _graph()
    overlay = plan_overlay(
        graph, kind="entity", target_id="loc_rig", fields={"name": "Deepwater Sixteen"}
    )
    rejected = replace(overlay, status="rejected")

    assert _name_of(apply_overlays(graph, [rejected]).graph, "loc_rig") == "Anvil Nine"


def test_later_branch_wins_on_the_same_field() -> None:
    graph = _graph()
    first = plan_overlay(graph, kind="entity", target_id="loc_rig",
                         fields={"name": "Deepwater Sixteen"}, created_at="2026-01-01")
    second = plan_overlay(graph, kind="entity", target_id="loc_rig",
                          fields={"name": "Deepwater Seventeen"}, created_at="2026-01-02")

    assert _name_of(apply_overlays(graph, [first, second]).graph, "loc_rig") == "Deepwater Seventeen"


# ── persistence ─────────────────────────────────────────────────────────

def test_overlays_round_trip_and_load_oldest_first(tmp_path: Path) -> None:
    graph = _graph()
    save_overlay(tmp_path, plan_overlay(graph, kind="entity", target_id="loc_rig",
                                        fields={"name": "B"}, created_at="2026-01-02",
                                        overlay_id="ov_second"))
    save_overlay(tmp_path, plan_overlay(graph, kind="entity", target_id="loc_rig",
                                        fields={"name": "A"}, created_at="2026-01-01",
                                        overlay_id="ov_first"))
    loaded = load_overlays(tmp_path)

    assert [o.overlay_id for o in loaded] == ["ov_first", "ov_second"]
    assert _name_of(apply_overlays(graph, loaded).graph, "loc_rig") == "B"


def test_unreadable_overlay_files_are_skipped(tmp_path: Path) -> None:
    (tmp_path / "graph" / "overlays").mkdir(parents=True)
    (tmp_path / "graph" / "overlays" / "broken.json").write_text("{not json", encoding="utf-8")
    save_overlay(tmp_path, plan_overlay(_graph(), kind="entity", target_id="loc_rig",
                                        fields={"name": "A"}, overlay_id="ov_ok"))

    assert [o.overlay_id for o in load_overlays(tmp_path)] == ["ov_ok"]


# ── media is additive ───────────────────────────────────────────────────

def test_branch_media_sits_beside_the_authored_media() -> None:
    branched = branch_media_path("frames/composed/f_001.png", "ov_abc")

    assert branched == "frames/composed/f_001__ov_abc.png"
    assert branched != "frames/composed/f_001.png"


def test_media_resolves_to_the_branch_when_it_has_one() -> None:
    graph = _graph()
    overlay = plan_overlay(graph, kind="frame", target_id="f_001", fields={"image_prompt": "x"})
    overlay.media["frame:f_001"] = "frames/composed/f_001__ov_abc.png"

    assert resolve_media([overlay], "frame", "f_001", "frames/composed/f_001.png") == (
        "frames/composed/f_001__ov_abc.png"
    )


def test_media_falls_back_to_the_authored_render() -> None:
    graph = _graph()
    overlay = plan_overlay(graph, kind="frame", target_id="f_001", fields={"image_prompt": "x"})

    assert resolve_media([overlay], "frame", "f_001", "frames/composed/f_001.png") == (
        "frames/composed/f_001.png"
    )
