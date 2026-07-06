"""Scene-construction mode (MORPHEUSWIRE_SCENE_CONSTRUCTION_MODE).

The in-process 3D layer (Tier-0 agents, previs renders, engine solve,
floorplan conditioning) is OFF by default again (``bypass``): no Tier-0 agents,
text-only single-round frame authoring, engine solve gated off, parser floorplan
attach skipped, and locations served by prompt-driven per-cardinal semantic view
descriptions. ``full`` remains available as an explicit opt-in for the retained
3D machinery.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from pipeline.graph.directional import (
    scene_construction_bypassed,
    scene_construction_mode,
)


def test_mode_defaults_to_bypass(monkeypatch) -> None:
    monkeypatch.delenv("MORPHEUSWIRE_SCENE_CONSTRUCTION_MODE", raising=False)
    assert scene_construction_mode() == "bypass"
    assert scene_construction_bypassed() is True


def test_mode_full_and_invalid_values(monkeypatch) -> None:
    monkeypatch.setenv("MORPHEUSWIRE_SCENE_CONSTRUCTION_MODE", "full")
    assert scene_construction_mode() == "full"
    assert scene_construction_bypassed() is False
    monkeypatch.setenv("MORPHEUSWIRE_SCENE_CONSTRUCTION_MODE", "bypass")
    assert scene_construction_mode() == "bypass"
    assert scene_construction_bypassed() is True
    # Unknown values fall back to the default (bypass).
    monkeypatch.setenv("MORPHEUSWIRE_SCENE_CONSTRUCTION_MODE", "3d-please")
    assert scene_construction_mode() == "bypass"


def test_frame_authoring_rounds_forced_to_one_in_bypass(monkeypatch) -> None:
    from pipeline.graph import phase2_node_rep as p2

    monkeypatch.setenv("MORPHEUSWIRE_SCENE_CONSTRUCTION_MODE", "bypass")
    monkeypatch.setenv("MORPHEUSWIRE_FRAME_AUTHORING_ROUNDS", "3")
    assert p2._frame_authoring_rounds() == 1
    # Explicit full honors the configured round count.
    monkeypatch.setenv("MORPHEUSWIRE_SCENE_CONSTRUCTION_MODE", "full")
    assert p2._frame_authoring_rounds() == 3


def test_rep_text_only_true_in_bypass(monkeypatch) -> None:
    from pipeline.graph import phase2_node_rep as p2

    monkeypatch.setenv("MORPHEUSWIRE_SCENE_CONSTRUCTION_MODE", "bypass")
    monkeypatch.delenv("MORPHEUSWIRE_REP_TEXT_ONLY", raising=False)
    assert p2._rep_text_only() is True
    monkeypatch.setenv("MORPHEUSWIRE_SCENE_CONSTRUCTION_MODE", "full")
    assert p2._rep_text_only() is False
    monkeypatch.setenv("MORPHEUSWIRE_REP_TEXT_ONLY", "1")
    assert p2._rep_text_only() is True


def test_engine_entry_points_return_none_in_bypass(monkeypatch) -> None:
    from pipeline.graph.directional_bridge import build_engine_inputs
    from pipeline.graph.schema_support import CameraIntent, Floorplan, FrameSceneIntent

    monkeypatch.setenv("MORPHEUSWIRE_SCENE_CONSTRUCTION_MODE", "bypass")
    location = SimpleNamespace(
        location_id="loc_a",
        floorplan=Floorplan(grid_width=8, grid_depth=8, walls=[], objects=[]),
    )
    frame = SimpleNamespace(
        frame_id="f_001",
        scene_intent=FrameSceneIntent(camera=CameraIntent(mode="global", facing="north")),
    )
    # Floorplan + intent + camera all present — the ONLY reason for None is the bypass.
    assert build_engine_inputs(location, frame) is None
    monkeypatch.setenv("MORPHEUSWIRE_SCENE_CONSTRUCTION_MODE", "full")
    assert build_engine_inputs(location, frame) is not None


def test_apply_frame_geometry_noop_in_bypass(monkeypatch) -> None:
    from pipeline.graph.directional_bridge import apply_frame_geometry

    monkeypatch.setenv("MORPHEUSWIRE_SCENE_CONSTRUCTION_MODE", "bypass")
    assert apply_frame_geometry(SimpleNamespace(frames={}), "f_001") is None


def test_location_prompt_omits_floorplan_and_carries_cardinal_views(monkeypatch, tmp_path) -> None:
    from pipeline.graph.prompt_assembler.core import assemble_location_prompt
    from pipeline.graph.narrative_graph import NarrativeGraph
    from pipeline.graph.schema import LocationNode, ProjectNode
    from pipeline.graph.schema_support import Floorplan

    monkeypatch.setenv("MORPHEUSWIRE_SCENE_CONSTRUCTION_MODE", "bypass")
    graph = NarrativeGraph(project=ProjectNode(project_id="p", title="P"))
    loc = LocationNode(
        location_id="loc_a",
        name="Harbor office",
        description="a stone customs office",
        northfacing="tall paper-lattice windows over the quay",
        southfacing="the archive shelves and the iron safe",
        eastfacing="a doorway into the records corridor",
        westfacing="the harbor master's dais",
    )
    loc.floorplan = Floorplan(grid_width=8, grid_depth=8, walls=[], objects=[])
    graph.locations["loc_a"] = loc

    payload = assemble_location_prompt(graph, "loc_a")
    assert "floorplan" not in payload
    assert payload["cardinal_views"]["northfacing"].startswith("tall paper-lattice")
    assert set(payload["cardinal_views"]) == {
        "northfacing", "southfacing", "eastfacing", "westfacing",
    }

    monkeypatch.setenv("MORPHEUSWIRE_SCENE_CONSTRUCTION_MODE", "full")
    payload_full = assemble_location_prompt(graph, "loc_a")
    assert "floorplan" in payload_full
    assert "cardinal_views" in payload_full


def test_grid_panels_prefer_cardinal_text_and_never_raise() -> None:
    from pipeline.handlers.location_grid import (
        build_grid_prompt,
        panels_from_cardinal_views,
    )

    views = {
        "northfacing": "tall windows over the quay",
        "southfacing": "archive shelves and the iron safe",
        # east/west intentionally missing -> generic continuation lines
    }
    panels = panels_from_cardinal_views(views)
    assert panels is not None and len(panels) == 4
    by_dir = {p.direction: p.view_desc for p in panels}
    assert "tall windows over the quay" in by_dir["NORTH"]
    assert "iron safe" in by_dir["SOUTH"]
    assert "continued from the neighboring panels" in by_dir["EAST"]

    prompt = build_grid_prompt(
        base_prompt="a stone customs office",
        template_type="interior",
        cardinal_views=views,
    )
    assert "tall windows over the quay" in prompt

    # Unknown template + cardinal views present -> no ValueError.
    prompt2 = build_grid_prompt(
        base_prompt="x", template_type="not-a-template", cardinal_views=views,
    )
    assert "NORTH" in prompt2

    assert panels_from_cardinal_views(None) is None
    assert panels_from_cardinal_views({}) is None
    with pytest.raises(ValueError):
        build_grid_prompt(base_prompt="x", template_type="not-a-template")


def test_parser_floorplan_attach_skipped_in_bypass(monkeypatch, tmp_path) -> None:
    import json

    from pipeline.graph.parser.core import _attach_location_floorplans
    from pipeline.graph.schema import LocationNode

    sidecar_dir = tmp_path / "creative_output"
    sidecar_dir.mkdir(parents=True)
    (sidecar_dir / "room_intent.json").write_text(json.dumps({
        "loc_a": {"grid_width": 8, "grid_depth": 8, "walls": [], "objects": []},
    }), encoding="utf-8")
    node = LocationNode(location_id="loc_a", name="A", description="d")

    monkeypatch.setenv("MORPHEUSWIRE_SCENE_CONSTRUCTION_MODE", "bypass")
    warnings: list[str] = []
    _attach_location_floorplans(tmp_path, [node], warnings)
    assert node.floorplan is None

    monkeypatch.setenv("MORPHEUSWIRE_SCENE_CONSTRUCTION_MODE", "full")
    _attach_location_floorplans(tmp_path, [node], warnings)
    assert node.floorplan is not None
