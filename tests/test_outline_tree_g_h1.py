"""G-H1: Studio outline tree Scenes→Beats→Cameras + Gate A/B auto S0."""

from __future__ import annotations

import json
from pathlib import Path

from pipeline.graph.outline_tree import (
    build_outline_tree,
    is_virtual_beat_id,
    virtual_primary_beat_id,
)
from pipeline.spatial.act_frame import ActFramePayload, write_act_frame
from pipeline.spatial.gates import (
    GATE_A_APPROVED,
    GATE_B_SKIPPED_SPATIAL,
    SCOPE_DRAFT,
    SCOPE_SKIPPED,
    SCOPE_SUPERSEDED,
    approve_graph_gate_b,
    approve_scene_gate_a,
    draft_scope_path,
    gates_path,
    load_gate_state,
    run_scope_s0,
)
from tests.helpers.ontology_fixtures import load_v1_minimal, load_v2_minimal, make_minimal_v1_graph
from web.workspace_outline import _build_skeleton_plan


def test_v1_tree_has_three_levels_with_virtual_beat():
    graph = load_v1_minimal()
    tree = build_outline_tree(graph)
    assert tree["hasThreeLevels"] is True
    assert tree["levels"] == ["scene", "beat", "camera"]
    assert tree["sceneCount"] >= 1
    assert tree["beatCount"] >= 1
    assert tree["cameraCount"] >= 1
    scene = tree["scenes"][0]
    assert scene["kind"] == "scene"
    assert scene["gateA"]["status"] == "pending"
    assert len(scene["beats"]) == 1
    beat = scene["beats"][0]
    assert beat["virtual"] is True
    assert is_virtual_beat_id(beat["id"])
    assert beat["id"] == virtual_primary_beat_id(scene["id"])
    assert beat["cameras"], "v1 virtual beat must host camera shells"
    assert all(c["kind"] == "camera" for c in beat["cameras"])


def test_v2_tree_true_beats_not_virtual():
    graph = load_v2_minimal()
    tree = build_outline_tree(graph)
    assert tree["graphSchemaVersion"] == 2
    scene = tree["scenes"][0]
    assert scene["beats"]
    assert all(not b.get("virtual") for b in scene["beats"])
    assert tree["cameraCount"] >= 1
    # True beats differ from scene id (Q-C ids preserved on scene)
    for beat in scene["beats"]:
        assert beat["id"] != scene["id"]
        assert beat["parentSceneId"] == scene["id"]


def test_act_pov_preview_when_path_set(tmp_path: Path):
    graph = make_minimal_v1_graph(scene_id="beat_001", frame_ids=["f_001"])
    write_act_frame(
        tmp_path,
        ActFramePayload(
            frame_id="f_001",
            beat_id="beat_001",
            scene_id="beat_001",
            shot_description="from stamp",
            pov_path="spatial/acts/beat_001/beat_001/f_001/pov.png",
            plan_path="spatial/acts/beat_001/beat_001/f_001/plan.png",
            source="mapcog",
        ),
    )
    tree = build_outline_tree(graph, project_dir=tmp_path)
    cam = tree["scenes"][0]["beats"][0]["cameras"][0]
    assert cam["actFrame"]["hasPovPreview"] is True
    assert "pov" in (cam["actFrame"]["povPath"] or "").lower()


def test_gate_a_auto_s0_on_scene_approve(tmp_path: Path):
    graph = make_minimal_v1_graph(scene_id="beat_001")
    # Soft-skip path (no MapCog) still records auto S0
    result = approve_scene_gate_a(tmp_path, "beat_001", graph=graph)
    assert result["ok"] is True
    assert result["gate"] == "A"
    assert result["status"] == GATE_A_APPROVED
    assert result["autoS0"] is True
    assert result["blocking"] is False
    s0 = result["s0"]
    assert s0["autoS0"] is True
    assert s0["mapcogScopeStatus"] == SCOPE_SKIPPED
    assert s0["warnings"]
    assert draft_scope_path(tmp_path, "beat_001").is_file()
    assert gates_path(tmp_path).is_file()

    state = load_gate_state(tmp_path)
    assert state["scenes"]["beat_001"]["status"] == GATE_A_APPROVED
    assert state["scenes"]["beat_001"]["autoS0"] is True

    tree = build_outline_tree(graph, project_dir=tmp_path)
    gate_a = tree["scenes"][0]["gateA"]
    assert gate_a["status"] == "approved"
    assert gate_a["autoS0"] is True
    assert gate_a["mapcogScopeStatus"] == SCOPE_SKIPPED


def test_gate_a_force_draft_s0(tmp_path: Path):
    result = approve_scene_gate_a(
        tmp_path,
        "scene_x",
        force_s0_status=SCOPE_DRAFT,
    )
    assert result["s0"]["mapcogScopeStatus"] == SCOPE_DRAFT
    scope = json.loads(draft_scope_path(tmp_path, "scene_x").read_text(encoding="utf-8"))
    assert scope["status"] == SCOPE_DRAFT
    assert scope["autoS0"] is True


def test_gate_b_skips_spatial_when_mapcog_down(tmp_path: Path):
    # Seed a Gate A draft first
    approve_scene_gate_a(tmp_path, "beat_001", force_s0_status=SCOPE_DRAFT)
    result = approve_graph_gate_b(tmp_path)
    assert result["ok"] is True
    assert result["gate"] == "B"
    assert result["blocking"] is False
    assert result["status"] == GATE_B_SKIPPED_SPATIAL
    assert result["spatialMode"] == "skipped"
    assert result["worldVersion"] is None
    assert result["warnings"]

    state = load_gate_state(tmp_path)
    assert state["gateB"]["status"] == GATE_B_SKIPPED_SPATIAL
    # Prior S0 drafts superseded
    assert state["scenes"]["beat_001"]["mapcogScopeStatus"] == SCOPE_SUPERSEDED

    tree = build_outline_tree({}, project_dir=tmp_path, gate_state=state)
    assert tree["gateB"]["status"] == GATE_B_SKIPPED_SPATIAL


def test_gate_b_force_mapcog_pin(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    # URL set → mapcog_configured; health down → mock pin still gate-approved
    monkeypatch.setenv("MORPHEUSWIRE_MAPCOG_URL", "https://mapcog.example.invalid")
    monkeypatch.setenv("MORPHEUSWIRE_MAPCOG_FORCE_MOCK", "1")
    from pipeline.graph.claim_builder import build_graph_from_claims
    import json
    from pathlib import Path as P

    fixtures = P(__file__).resolve().parent / "fixtures" / "claims"
    bible = json.loads((fixtures / "canned_bible.json").read_text(encoding="utf-8"))
    story = json.loads((fixtures / "canned_story.json").read_text(encoding="utf-8"))
    graph = build_graph_from_claims(bible, story, project_id=tmp_path.name)
    result = approve_graph_gate_b(
        tmp_path, force_spatial_mode="mapcog", graph=graph, run_acts=True
    )
    assert result["status"] == "approved"
    assert result["spatialMode"] in {"mapcog", "mock_pin"}
    assert result["worldVersion"]


def test_run_scope_s0_never_blocks(tmp_path: Path):
    out = run_scope_s0(tmp_path, "s1")
    assert out["blocking"] is False
    assert out["autoS0"] is True
    assert out["stepType"] == "spatial.scope_beat"


def test_skeleton_plan_includes_outline_tree(tmp_path: Path):
    graph = load_v1_minimal()
    graph_dir = tmp_path / "graph"
    graph_dir.mkdir()
    (graph_dir / "narrative_graph.json").write_text(
        json.dumps(graph.model_dump(mode="json")),
        encoding="utf-8",
    )
    (tmp_path / "creative_output").mkdir()
    (tmp_path / "creative_output" / "outline_skeleton.md").write_text(
        "///Project\n",
        encoding="utf-8",
    )
    (tmp_path / "bible").mkdir()
    plan = _build_skeleton_plan(tmp_path)
    assert "outlineTree" in plan
    tree = plan["outlineTree"]
    assert tree["levels"] == ["scene", "beat", "camera"]
    assert tree["hasThreeLevels"] is True
    assert tree["scenes"]
    # Three levels present on first scene
    scene = tree["scenes"][0]
    assert scene["beats"]
    assert scene["beats"][0]["cameras"] is not None
    assert "gateA" in scene
    assert "gateB" in tree
    assert plan.get("spatialGates", {}).get("gateB") is not None


def test_spatial_gates_router_shapes():
    from web.routes.spatial_gates import create_spatial_gates_router, SpatialGatesRouteDependencies
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    app = FastAPI()
    project_root = Path(__file__).resolve().parent  # dummy; assert will override

    def assert_project(pid: str) -> Path:
        # Use a fresh temp-like dir under tests - created in outer fixtures
        raise AssertionError("use inline factory")

    # Build with tmp via nested helper
    import tempfile

    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        graph = make_minimal_v1_graph(scene_id="beat_001")
        gdir = root / "graph"
        gdir.mkdir()
        (gdir / "narrative_graph.json").write_text(
            json.dumps(graph.model_dump(mode="json")),
            encoding="utf-8",
        )

        def _assert(pid: str) -> Path:
            return root

        app.include_router(
            create_spatial_gates_router(
                SpatialGatesRouteDependencies(
                    assert_project=_assert,
                    workspace_snapshot=lambda _pid: {},
                )
            )
        )
        client = TestClient(app)
        r = client.get("/api/projects/p1/outline-tree")
        assert r.status_code == 200
        body = r.json()
        assert body["levels"] == ["scene", "beat", "camera"]
        assert body["scenes"]

        a = client.post("/api/projects/p1/gates/scenes/beat_001/approve", json={})
        assert a.status_code == 200
        a_body = a.json()
        assert a_body["ok"] is True
        assert a_body["gate"] == "A"
        assert a_body["result"]["autoS0"] is True
        assert a_body["outlineTree"]["scenes"][0]["gateA"]["status"] == "approved"

        b = client.post("/api/projects/p1/gates/graph/approve", json={})
        assert b.status_code == 200
        b_body = b.json()
        assert b_body["ok"] is True
        assert b_body["gate"] == "B"
        assert b_body["result"]["blocking"] is False
