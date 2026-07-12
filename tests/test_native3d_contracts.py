from __future__ import annotations

import ast
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from pipeline.graph.schema_support import (
    CameraIntent,
    EntityPlacement,
    Floorplan,
    FloorplanObject,
    FrameSceneIntent,
)
from pipeline.spatial.act_frame import (
    ActFramePayload,
    load_act_frame,
    validate_act_frame_lineage,
    write_act_frame,
)
from pipeline.spatial.artifact_store import (
    InMemoryCloudStore,
    materialize_referenced_artifacts_from_cloud,
    upload_act_artifacts,
)
from pipeline.spatial.constructs import (
    SpatialContractError,
    compile_location_construct,
    load_location_construct,
    persist_location_construct,
)
from pipeline.spatial.native_provider import _canonicalize_conflicting_rig_camera


def _location() -> SimpleNamespace:
    return SimpleNamespace(
        location_id="loc_contract",
        floorplan=Floorplan(
            grid_width=10.0,
            grid_depth=9.0,
            objects=[
                FloorplanObject(
                    object_id="table",
                    desc="north work table",
                    x=0.25,
                    z=0.4,
                    shape="low_box",
                    size="medium",
                    landmark=True,
                )
            ],
        ),
    )


def _digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def test_native_handoff_canonicalizes_conflicting_cast_rig() -> None:
    camera = CameraIntent(
        mode="rig", x=0.0, z=-1.0, facing="north",
        targets=["cast_ada", "prop_key"], position="cast_ada:behind:1.2",
    )
    frame = SimpleNamespace(
        scene_intent=FrameSceneIntent(
            camera=camera,
            placements=[
                EntityPlacement(entity_id="cast_ada", x=0.0, z=0.0),
                EntityPlacement(entity_id="prop_key", x=0.1, z=0.0),
            ],
        ),
    )

    assert _canonicalize_conflicting_rig_camera(frame) is True
    assert camera.mode == "focus"
    assert camera.on == "cast_ada"
    assert camera.targets == []
    assert camera.position == ""


def test_native3d_runtime_is_hermetic_and_has_no_service_imports() -> None:
    """The production spatial path may not reach MapCog, HTTP, Node, or IPC."""
    repo = Path(__file__).resolve().parents[1]
    files = list((repo / "pipeline" / "spatial" / "native3d").glob("*.py"))
    files.extend(
        repo / relative
        for relative in (
            "pipeline/directional/engine.py",
            "pipeline/spatial/constructs.py",
            "pipeline/spatial/native_provider.py",
            "pipeline/spatial/grounding_pipeline.py",
            "pipeline/spatial/preferred_path.py",
        )
    )
    banned_roots = {
        "directional_engine",
        "httpx",
        "mapcog",
        "requests",
        "socket",
        "subprocess",
        "urllib",
    }
    violations: list[str] = []
    for path in files:
        source = path.read_text(encoding="utf-8")
        tree = ast.parse(source, filename=str(path))
        for node in ast.walk(tree):
            modules: list[str] = []
            if isinstance(node, ast.Import):
                modules = [item.name for item in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module:
                modules = [node.module]
            for module in modules:
                if module.split(".", 1)[0] in banned_roots:
                    violations.append(f"{path.relative_to(repo)}:{node.lineno}: {module}")
        for forbidden_text in (
            "pipeline.spatial.mapcog_client",
            "MORPHEUSWIRE_MAPCOG_URL",
            "MAPCOG_SERVICE_TOKEN",
        ):
            if forbidden_text in source:
                violations.append(f"{path.relative_to(repo)}: contains {forbidden_text}")
    assert violations == []


def test_gate_b_blocks_implicit_native_build_failure(
    tmp_path: Path, monkeypatch
) -> None:
    from pipeline.spatial.gates import approve_graph_gate_b

    monkeypatch.setenv("MORPHEUSWIRE_SCENE_CONSTRUCTION_MODE", "full")
    monkeypatch.setenv("MORPHEUSWIRE_NATIVE3D_REQUIRED", "1")
    monkeypatch.setattr(
        "pipeline.spatial.world_export.run_world_build",
        lambda *_a, **_k: (_ for _ in ()).throw(RuntimeError("native build failed")),
    )
    graph = SimpleNamespace(
        project=SimpleNamespace(project_id="gate_failure"),
        world=None,
        locations={"loc_contract": _location()},
        sublocations={},
        frames={},
        frame_order=[],
    )

    result = approve_graph_gate_b(tmp_path, graph=graph, run_acts=False)

    assert result["ok"] is False
    assert result["blocking"] is True
    assert result["phase2Allowed"] is False
    assert result["continuePipeline"] is False
    assert result["spatialMode"] == "skipped"


def test_gate_b_allows_only_explicit_degraded_mock_pin(tmp_path: Path, monkeypatch) -> None:
    from pipeline.spatial.gates import approve_graph_gate_b

    monkeypatch.setenv("MORPHEUSWIRE_SCENE_CONSTRUCTION_MODE", "full")
    monkeypatch.setenv("MORPHEUSWIRE_NATIVE3D_REQUIRED", "1")
    graph = SimpleNamespace(
        project=SimpleNamespace(project_id="explicit_mock"),
        world=None,
        locations={"loc_contract": _location()},
        sublocations={},
        frames={},
        frame_order=[],
    )

    result = approve_graph_gate_b(
        tmp_path,
        graph=graph,
        force_spatial_mode="mock",
        run_acts=False,
    )

    assert result["ok"] is True
    assert result["blocking"] is False
    assert result["degraded"] is True
    assert result["spatialMode"] == "degraded_mock"
    assert result["build"]["mock"] is True


def test_retired_remote_client_cannot_read_credentials_or_make_calls(monkeypatch) -> None:
    from pipeline.spatial.mapcog_client import (
        MapCogClient,
        MapCogUnavailable,
        mapcog_base_url,
        mapcog_service_token,
    )

    monkeypatch.setenv("MORPHEUSWIRE_MAPCOG_URL", "https://should-not-be-read.invalid")
    monkeypatch.setenv("MORPHEUSWIRE_MAPCOG_TOKEN", "should-not-be-read")
    assert mapcog_base_url() == ""
    assert mapcog_service_token() == ""

    client = MapCogClient()
    assert client.configured() is False
    assert client.health().ok is True
    with pytest.raises(MapCogUnavailable, match="Remote spatial execution is disabled"):
        client.worlds_build({"graph": {}})


def test_location_construct_is_deterministic_and_has_one_coordinate_boundary(
    tmp_path: Path,
) -> None:
    first = compile_location_construct(_location())
    second = compile_location_construct(_location())

    assert first.construct_hash == second.construct_hash
    assert first.coordinate_system["z_axis"] == "+north"
    assert first.engine_coordinate_system["z_axis"] == "+south"
    engine_z = first.engine_env["structures"][0]["pos"]["z"]
    canonical_z = first.canonical_geometry["structures"][0]["pos"]["z"]
    assert engine_z < 0.0
    assert canonical_z == pytest.approx(-engine_z)

    stable_hash = first.construct_hash
    first.artifacts["material_grid"] = {
        "path": "locations/loc_contract_grid.png",
        "sha256": "a" * 64,
    }
    ref = persist_location_construct(tmp_path, first)
    loaded = load_location_construct(tmp_path, ref=ref)
    assert loaded is not None
    assert loaded.construct_hash == stable_hash
    assert loaded.artifacts["material_grid"]["sha256"] == "a" * 64


def test_location_construct_tampering_is_rejected(tmp_path: Path) -> None:
    construct = compile_location_construct(_location())
    ref = persist_location_construct(tmp_path, construct)
    path = tmp_path / ref.construct_path
    raw = json.loads(path.read_text(encoding="utf-8"))
    raw["engine_env"]["grid"]["width"] = 999.0
    path.write_text(json.dumps(raw), encoding="utf-8")

    with pytest.raises(SpatialContractError, match="hash mismatch"):
        load_location_construct(tmp_path, ref=ref)


def test_nonzero_focus_camera_position_is_preserved_exactly() -> None:
    from pipeline.spatial.native_provider import resolve_authored_frame_scene

    location = _location()
    construct = compile_location_construct(location)
    frame = SimpleNamespace(
        frame_id="f_focus",
        scene_intent=FrameSceneIntent(
            placements=[
                EntityPlacement(entity_id="cast_ada", x=0.0, z=0.0, facing="west")
            ],
            camera=CameraIntent(
                mode="focus",
                x=0.6,
                z=0.0,
                facing="west",
                on="cast_ada",
                solo=True,
            ),
        ),
    )
    scene = resolve_authored_frame_scene(location, frame, construct)

    # 0.6 of the 5 m half-width is exactly +3 m east in canonical space.
    assert scene["canonical_camera"]["eye"]["x"] == pytest.approx(3.0)
    assert scene["canonical_camera"]["eye"]["z"] == pytest.approx(0.0)
    assert scene["canonical_camera"]["facing"] == "west"
    assert scene["validation"]["authored_camera_preserved"] is True


def test_cloud_roundtrip_hydrates_complete_act_frame_lineage(
    tmp_path: Path, monkeypatch
) -> None:
    construct = compile_location_construct(_location())
    construct_ref = persist_location_construct(tmp_path, construct)
    paths = {
        "clean_pov": "frames/grounding/f_cloud_cam.png",
        "review_pov": "frames/grounding/f_cloud_review.png",
        "plan": "frames/grounding/f_cloud_plan.png",
    }
    artifacts: dict[str, dict[str, object]] = {}
    for kind, rel in paths.items():
        path = tmp_path / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        data = (kind + ":native3d").encode("utf-8")
        path.write_bytes(data)
        artifacts[kind] = {
            "kind": kind,
            "path": rel,
            "sha256": _digest(data),
            "media_type": "image/png",
            "width": 16,
            "height": 9,
        }

    payload = ActFramePayload(
        frame_id="f_cloud",
        beat_id="beat_cloud",
        scene_id="scene_cloud",
        location_id="loc_contract",
        location_construct_path=construct_ref.construct_path,
        location_construct_hash=construct_ref.construct_hash,
        intent_hash="1" * 64,
        solve_hash="2" * 64,
        camera_facing="west",
        camera={
            "eye": {"x": 3.0, "y": 1.6, "z": 1.0},
            "look_at": {"x": 0.0, "y": 1.2, "z": 1.0},
            "authored_intent": {"mode": "global", "x": 0.6, "z": -0.2, "facing": "west"},
        },
        cast_placement=[
            {"entity_id": "cast_ada", "kind": "cast", "position": {"x": 1.0, "y": 0.0, "z": 2.0}}
        ],
        pov_path=paths["clean_pov"],
        clean_pov_path=paths["clean_pov"],
        review_pov_path=paths["review_pov"],
        plan_path=paths["plan"],
        artifacts=artifacts,
        source="native3d",
    )
    ref = write_act_frame(tmp_path, payload, project_id="cloud_project")
    store = InMemoryCloudStore()
    uploaded = upload_act_artifacts(
        tmp_path,
        ref,
        project_id="cloud_project",
        store=store,
    )
    assert set(uploaded["uploaded"]) >= {
        ref.act_frame_path,
        construct_ref.construct_path,
        *paths.values(),
    }

    for rel in [ref.act_frame_path, construct_ref.construct_path, *paths.values()]:
        (tmp_path / rel).unlink()

    loaded = load_act_frame(
        tmp_path,
        ref=ref,
        frame_id="f_cloud",
        project_id="cloud_project",
        prefer_cloud=True,
        cloud_store=store,
    )
    assert loaded is not None
    assert validate_act_frame_lineage(tmp_path, loaded, ref=ref) == []
    assert all((tmp_path / rel).is_file() for rel in [construct_ref.construct_path, *paths.values()])

    clean_rel = paths["clean_pov"]
    (tmp_path / clean_rel).unlink()
    key = (ref.storage_bucket, f"cloud_project/{clean_rel}")
    store.blobs[key] = b"tampered"
    hydration = materialize_referenced_artifacts_from_cloud(
        tmp_path,
        ref=ref,
        payload=loaded.model_dump(mode="json"),
        project_id="cloud_project",
        store=store,
    )
    assert clean_rel in hydration["mismatched"]
    assert not (tmp_path / clean_rel).exists()

    from pipeline.spatial.act_frame import load_act_frame_for_generation

    monkeypatch.setenv("MORPHEUSWIRE_SCENE_CONSTRUCTION_MODE", "full")
    monkeypatch.setenv("MORPHEUSWIRE_NATIVE3D_REQUIRED", "1")
    generation = load_act_frame_for_generation(
        tmp_path,
        frame_id="f_cloud",
        ref=ref,
        project_id="cloud_project",
        prefer_cloud=True,
        cloud_store=store,
    )
    assert generation["mode"] == "invalid_required"
    assert generation["blocking"] is True
    assert any("clean_pov" in error for error in generation["lineageErrors"])


def test_benchmark_derived_audit_exposes_flattened_handoff(tmp_path: Path) -> None:
    from scripts.audit_native3d_handoff import audit_project

    project = tmp_path / "benchmark_excerpt"
    (project / "graph").mkdir(parents=True)
    (project / "frames" / "prompts").mkdir(parents=True)
    frames = {
        "f_001": {
            "location_id": "loc_lab",
            "camera_facing": "north",
            "spatial_grounding": [],
            "act_frame": None,
            "scene_intent": {
                "placements": [{"entity_id": "cast_a", "x": 0.0, "z": 0.0}],
                "camera": {"mode": "focus", "x": -0.3, "z": -0.5, "facing": "north"},
            },
        },
        "f_003": {
            "location_id": "loc_lab",
            "camera_facing": "north",
            "spatial_grounding": [],
            "act_frame": None,
            "scene_intent": {
                "placements": [{"entity_id": "cast_a", "x": 0.4, "z": 0.0}],
                "camera": {"mode": "focus", "x": 0.3, "z": 0.0, "facing": "west"},
            },
        },
        "f_007": {
            "location_id": "loc_lab",
            "camera_facing": "north",
            "spatial_grounding": [],
            "act_frame": None,
            "scene_intent": {
                "placements": [
                    {"entity_id": "cast_a", "x": -0.2, "z": 0.3},
                    {"entity_id": "prop_a", "x": 0.0, "z": 0.0},
                ],
                "camera": {"mode": "global", "x": 0.0, "z": 0.0, "facing": "south"},
            },
        },
    }
    graph = {
        "frames": frames,
        "frame_order": ["f_001", "f_003", "f_007"],
        "locations": {"loc_lab": {"location_id": "loc_lab", "spatial_construct": None}},
        "sublocations": {},
    }
    (project / "graph" / "narrative_graph.json").write_text(
        json.dumps(graph), encoding="utf-8"
    )
    for frame_id in frames:
        (project / "frames" / "prompts" / f"{frame_id}_image.json").write_text(
            json.dumps({"reference_images": ["locations/variants/loc_lab_north.png"]}),
            encoding="utf-8",
        )

    report = audit_project(project)

    assert report["ready"] is False
    assert report["frames"] == {
        "total": 3,
        "with_placements": 3,
        "placements_total": 4,
        "nonzero_placements": 2,
        "with_cameras": 3,
        "nonzero_camera_coordinates": 2,
        "with_act_frame": 0,
        "with_spatial_grounding": 0,
    }
    assert report["camera_facing"]["persisted"] == {"north": 3}
    assert report["camera_facing"]["mismatch_count"] == 2
    assert report["image_prompts"]["with_native_previs"] == 0
    from pipeline.phases.phase_3_graph import _assert_native_prompt_handoff

    with pytest.raises(RuntimeError, match="prompts_with_native_previs=0/3"):
        _assert_native_prompt_handoff(project)


def test_phase3_native_handoff_blocks_incomplete_required_result(
    tmp_path: Path, monkeypatch
) -> None:
    from pipeline.phases.phase_3_graph import _run_native_spatial_handoff

    monkeypatch.setattr(
        "pipeline.spatial.preferred_path.run_preferred_spatial_path",
        lambda *_a, **_k: {
            "ok": False,
            "blocking": True,
            "nativeGrounding": {"written": 0, "errors": ["missing authored floorplan"]},
        },
    )
    with pytest.raises(RuntimeError, match="missing authored floorplan"):
        _run_native_spatial_handoff(tmp_path, graph=SimpleNamespace())


def test_phase3_native_handoff_accepts_complete_construct_and_act_summary(
    tmp_path: Path, monkeypatch
) -> None:
    from pipeline.phases.phase_3_graph import _run_native_spatial_handoff

    messages: list[str] = []
    monkeypatch.setattr(
        "pipeline.spatial.preferred_path.run_preferred_spatial_path",
        lambda *_a, **_k: {
            "ok": True,
            "blocking": False,
            "nativeGrounding": {
                "written": 3,
                "errors": [],
                "constructs": {"written": 2},
            },
        },
    )
    result = _run_native_spatial_handoff(
        tmp_path,
        graph=SimpleNamespace(),
        log_ok_fn=messages.append,
    )
    assert result["ok"] is True
    assert messages == [
        "Native 3D handoff complete: 2 location construct(s), 3 exact act frame(s)"
    ]


def test_phase4_location_previs_uses_exact_construct_env(
    tmp_path: Path, monkeypatch
) -> None:
    from pipeline.handlers import location_grid

    construct = compile_location_construct(_location())
    monkeypatch.setattr(
        location_grid,
        "_env_from_location_seed",
        lambda *_a, **_k: (_ for _ in ()).throw(
            AssertionError("Phase 4 must not reconstruct geometry from prose")
        ),
    )
    output = location_grid.render_rough_floorplan_grid(
        None,
        construct.location_id,
        tmp_path,
        env=construct.engine_env,
        grid_mode="cardinal_2x2",
    )
    assert output is not None and output.is_file()
