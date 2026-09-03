"""Deterministic progress safety: do not stall a film on recoverable media."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from pipeline.storyatom.packages import resolve_bindings
from pipeline.storyatom.packages.planner import package_missing_reference_ids
from pipeline.storyatom.production_state import (
    empty_state,
    save_production_state,
    stamp_package_execution,
)

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "progress_safety"


def _install_graph(tmp_path: Path, name: str) -> Path:
    project = tmp_path / name
    graph = project / "story_atom" / "handoff" / "graph"
    graph.mkdir(parents=True)
    src = FIXTURES / name / "generation_packages.json"
    payload = json.loads(src.read_text(encoding="utf-8"))
    (graph / "generation_packages.film.json").write_text(
        json.dumps(payload), encoding="utf-8"
    )
    return project


def test_prop_mode_frame_resolves_package_identity_graph(tmp_path: Path) -> None:
    """Live 0824: mode still existed only as pkg_prop_*_mode_*."""
    project = _install_graph(tmp_path, "prop_mode_pkg_only")
    still = project / "props" / "variants" / "prop_motorcycle_state_grid.png"
    still.parent.mkdir(parents=True)
    still.write_bytes(b"bike-in-motion")
    state = empty_state()
    stamp_package_execution(
        state,
        "pkg_prop_motorcycle_mode_motorcycle_in_motion",
        package_id="pkg_prop_motorcycle_mode_motorcycle_in_motion",
        package_kind="prop_variant",
        input_package_hash="abc",
        artifact=still.relative_to(project).as_posix(),
        status="complete",
    )
    packages = json.loads(
        (project / "story_atom" / "handoff" / "graph" / "generation_packages.film.json").read_text(
            encoding="utf-8"
        )
    )
    frame = next(row for row in packages["packages"] if row["package_kind"] == "frame")
    resolved = resolve_bindings(project, frame, state=state)
    prop = next(row for row in resolved.items if row["role"] == "prop")
    assert prop["exists"] is True
    assert not any(row.get("role") == "prop" for row in resolved.missing)


def test_recovery_asks_for_prop_package_id_not_bare_mode(tmp_path: Path) -> None:
    project = _install_graph(tmp_path, "prop_mode_pkg_only")
    missing = package_missing_reference_ids(project, kinds=["frame"])
    assert "pkg_prop_motorcycle_mode_motorcycle_in_motion" in missing
    assert "mode_motorcycle_in_motion" not in missing


def test_rendered_waiting_reference_does_not_block_lane(tmp_path: Path, monkeypatch) -> None:
    from types import SimpleNamespace

    import pipeline.storyatom.packages as packages_module
    from pipeline.storyatom.recovery import reference_package_status

    waiting = SimpleNamespace(
        identity="pkg_prop_leather_jacket_mode_leather_jacket_blank",
        kind="prop_variant",
        readiness="waiting_for_reference",
        package={
            "prop_id": "prop_leather_jacket",
            "variant_id": "mode_leather_jacket_blank",
        },
        why=lambda: "waiting_for_reference (unresolved bindings)",
    )
    records = [SimpleNamespace(identity=waiting.identity)]
    registry = SimpleNamespace(
        manifest=SimpleNamespace(authoring_revision="sha256:authored"),
        is_current=True,
        of_kind=lambda *_kinds: records,
    )
    monkeypatch.setattr(packages_module, "packages_available", lambda _root: True)
    monkeypatch.setattr(
        packages_module.PackageRegistry, "load", classmethod(lambda _cls, _root: registry)
    )
    monkeypatch.setattr(packages_module, "plan_packages", lambda *_args, **_kwargs: [waiting])

    class _SA:
        project_dir = tmp_path
        production = {
            "artifacts": {
                waiting.identity: {
                    "image_artifact_id": "props/variants/jacket.png",
                    "status": "complete",
                }
            }
        }

        def _artifact_available(self, cid: str, key: str) -> bool:
            record = (self.production.get("artifacts") or {}).get(cid) or {}
            return bool(record.get(key))

    status = reference_package_status(_SA())
    assert status is not None
    assert status.ready is True
    assert status.blocked_ids == ()
    assert waiting.identity in status.complete_ids


def test_settle_without_usage_rows_keeps_durable_media(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    import asyncio

    import pipeline.media.billing as billing
    from tests.test_media_item_billing import _Persistence, _enable

    persistence = _Persistence(
        [{"reason": "reserved", "item_charge_id": "charge-1", "lease_token": "lease-1"}]
    )
    persistence.usage_rows = []
    _enable(monkeypatch, persistence)

    async def run() -> None:
        lease = await billing.reserve_media_item(
            project_dir=tmp_path,
            stage="clips",
            item_id="clip:clip_scene_0003_0001",
            input_hash="package-1",
            provider="xai",
            model="grok-imagine-video",
            max_cost_usd=0.8,
        )
        await lease.settle(artifact_content_hash="a" * 64)

    asyncio.run(run())
    assert persistence.settlements[0]["actual_cost_usd"] == pytest.approx(0.8)
    assert persistence.settlements[0]["metadata"]["usage_attribution"] == (
        "deferred_reserved_ceiling"
    )


def test_place_view_splits_to_graph_location() -> None:
    from pipeline.storyatom.packages.graph_recovery import (
        recover_place_keys,
        split_authored_place_view,
    )

    assert split_authored_place_view("loc_united_western_recorders_orb_000") == (
        "loc_united_western_recorders",
        "orb_000",
    )
    assert split_authored_place_view("loc_motorcycle_rad_120") == (
        "loc_motorcycle",
        "rad_120",
    )
    assert split_authored_place_view("loc_united_western_recorders") is None
    recovered = recover_place_keys(
        "loc_united_western_recorders_orb_000",
        {"loc_united_western_recorders"},
    )
    assert recovered is not None
    assert recovered["cid"] == "loc_united_western_recorders"
    assert recovered["view_id"] == "orb_000"
    assert recovered["recovered_from"] == "graph"
    assert (
        recover_place_keys(
            "loc_united_western_recorders_orb_000",
            {"loc_martonis"},
        )
        is None
    )


def test_missing_location_reference_uses_unique_graph_location(tmp_path: Path) -> None:
    from pipeline.storyatom.packages.graph_recovery import recover_v2_place_requirements
    from pipeline.storyatom.packages.resolver import BindingRequirement

    project = tmp_path / "film"
    graph = project / "story_atom" / "handoff" / "graph"
    graph.mkdir(parents=True)
    (graph / "project_graph.json").write_text(
        json.dumps(
            {
                "nodes": [
                    {
                        "cid": "frame_scene_0003_0001",
                        "id": "frame_scene_0003_0001",
                        "location": "loc_united_western_recorders",
                    },
                    {
                        "cid": "scene_0003",
                        "id": "scene_0003",
                        "location": "loc_united_western_recorders",
                    },
                ]
            }
        ),
        encoding="utf-8",
    )
    package = {
        "package_kind": "clip",
        "clip_id": "clip_scene_0003_0001",
        "container_id": "scene_0003",
        "frames": [{"frame_id": "frame_scene_0003_0001", "role": "opening_anchor"}],
    }
    recovered = recover_v2_place_requirements(project, package, [])
    assert len(recovered) == 1
    assert recovered[0].role == "place"
    assert recovered[0].keys["cid"] == "loc_united_western_recorders"
    assert recovered[0].keys["recovered_from"] == "graph"
    leftover = BindingRequirement(
        "cast",
        {"reference_id": "state_sinatra_recording_night"},
        True,
    )
    mixed = recover_v2_place_requirements(project, package, [leftover])
    assert [row.role for row in mixed] == ["cast", "place"]


def test_orb_location_plate_becomes_ready_from_wave1_graph(tmp_path: Path) -> None:
    """Live 0824: clip planner bound orb_* as location_reference.

    Wave 1–3 already wrote loc_united_western_recorders on the frame. Once
    that still exists, the clip is ready even though provider_ready is false.
    """
    from pipeline.storyatom.packages.planner import (
        READY_FOR_GENERATION,
        WAITING_FOR_REFERENCE,
        plan_packages,
    )
    from pipeline.storyatom.packages.registry import PackageRegistry

    project = tmp_path / "film"
    graph = project / "story_atom" / "handoff" / "graph"
    graph.mkdir(parents=True)
    (graph / "project_graph.json").write_text(
        json.dumps(
            {
                "nodes": [
                    {
                        "cid": "frame_scene_0003_0001",
                        "id": "frame_scene_0003_0001",
                        "location": "loc_united_western_recorders",
                    },
                    {
                        "cid": "scene_0003",
                        "id": "scene_0003",
                        "location": "loc_united_western_recorders",
                    },
                ]
            }
        ),
        encoding="utf-8",
    )
    clip = {
        "schema": "storyatom.video_generation.v2",
        "package_kind": "clip",
        "package_id": "clip_scene_0003_0001",
        "clip_id": "clip_scene_0003_0001",
        "container_id": "scene_0003",
        "sequence": 1,
        "duration_s": 4,
        "provider_ready": False,
        "frames_consumed": ["frame_scene_0003_0001"],
        "frames": [
            {"frame_id": "frame_scene_0003_0001", "role": "opening_anchor"}
        ],
        "opening_anchor_context": {
            "frame_id": "frame_scene_0003_0001",
            "role": "opening_anchor",
            "authored_frame": {"composition": "A singer holds the opening mark."},
        },
        "voices": [],
        "acting": {"dialogue": []},
        "motion": {"direction": "Hold the mark, then turn toward the light.", "timeline": []},
        "extension": {"budget_s": 0, "dialogue": [], "motion_direction": None, "timeline": None},
        "references": {
            "required": [
                {
                    "reference_id": "frame_scene_0003_0001",
                    "role": "opening_anchor",
                    "required": True,
                },
                {
                    "reference_id": "loc_united_western_recorders_orb_000",
                    "role": "location_reference",
                    "required": True,
                },
            ],
            "optional": [],
        },
    }
    (graph / "generation_packages.short-film.json").write_text(
        json.dumps(
            {
                "format": "storyatom.generation_packages.v1",
                "scope": "short-film",
                "families": ["clip"],
                "package_count": 1,
                "packages": [clip],
                "gaps": [
                    {
                        "kind": "video_v2_reference_outside_clip",
                        "where": "clip_scene_0003_0001",
                        "detail": "loc_united_western_recorders_orb_000",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    registry = PackageRegistry.load(project)
    blocked = plan_packages(project, registry, kinds=["clip"])
    assert blocked[0].readiness == WAITING_FOR_REFERENCE
    assert blocked[0].bindings.missing
    assert any(
        str((row.get("keys") or {}).get("recovered_from") or "") == "graph"
        for row in blocked[0].bindings.missing
    )

    frame = project / "frames" / "composed" / "frame.png"
    plate = project / "locations" / "loc_united_western_recorders.png"
    frame.parent.mkdir(parents=True)
    plate.parent.mkdir(parents=True)
    frame.write_bytes(b"frame")
    plate.write_bytes(b"studio")
    state = empty_state()
    stamp_package_execution(
        state,
        "frame_scene_0003_0001",
        package_id="frame_scene_0003_0001",
        package_kind="frame",
        input_package_hash="frame",
        artifact=frame.relative_to(project).as_posix(),
        status="complete",
    )
    stamp_package_execution(
        state,
        "loc_united_western_recorders",
        package_id="loc_united_western_recorders",
        package_kind="location_base",
        input_package_hash="loc",
        artifact=plate.relative_to(project).as_posix(),
        status="complete",
    )
    save_production_state(project, state)
    planned = plan_packages(project, registry, kinds=["clip"])
    assert planned[0].readiness == READY_FOR_GENERATION
    place = next(row for row in planned[0].bindings.items if row["role"] == "place")
    assert place["cid"] == "loc_united_western_recorders"
    assert place["recovered_from"] == "graph"
    assert place["exists"] is True


def test_export_sealed_reads_workspace_machine_state(tmp_path: Path) -> None:
    from types import SimpleNamespace

    from pipeline.storyatom.recovery import _export_sealed

    (tmp_path / "logs").mkdir()
    (tmp_path / "logs" / "ui_workspace_state.json").write_text(
        json.dumps({"machineState": "EXPORTED"}),
        encoding="utf-8",
    )
    assert _export_sealed(SimpleNamespace(project_dir=tmp_path)) is True


def test_missing_cast_state_uses_unique_graph_state(tmp_path: Path) -> None:
    from pipeline.storyatom.packages.graph_recovery import recover_v2_requirements

    project = tmp_path / "film"
    graph = project / "story_atom" / "handoff" / "graph"
    graph.mkdir(parents=True)
    (graph / "project_graph.json").write_text(
        json.dumps(
            {
                "nodes": [
                    {
                        "cid": "frame_scene_0003_0001",
                        "id": "frame_scene_0003_0001",
                        "location": "loc_united_western_recorders",
                        "subjects": [
                            "cast_sinatra at age_sinatra_adult · state_sinatra_recording_night"
                        ],
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    package = {
        "package_kind": "clip",
        "clip_id": "clip_scene_0003_0001",
        "frames": [{"frame_id": "frame_scene_0003_0001", "role": "opening_anchor"}],
    }
    recovered = recover_v2_requirements(project, package, [])
    roles = {row.role: row.keys for row in recovered}
    assert roles["place"]["cid"] == "loc_united_western_recorders"
    assert roles["cast"]["cid"] == "state_sinatra_recording_night"
    assert roles["cast"]["recovered_from"] == "graph"


def test_fixture_graphs_are_readable_handoffs() -> None:
    for name in ("prop_mode_pkg_only", "refs_waiting_rendered"):
        payload = json.loads(
            (FIXTURES / name / "generation_packages.json").read_text(encoding="utf-8")
        )
        assert payload["format"] == "storyatom.generation_packages.v1"
        assert payload["packages"]
