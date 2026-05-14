from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from typing import Any

from media.paths import cast_composite_path
from pipeline.phase4_asset_validation import (
    MIN_VALID_SIZE,
    Phase4AssetValidationContext,
    audit_phase4_assets,
    build_phase4_asset_validation_context,
    phase4_preserve_locked_entity_from_disk,
    programmatic_asset_validation_and_regen,
    programmatic_image_checks,
)


class FakeStore:
    def __init__(self, graph: Any):
        self.graph = graph

    def load(self):
        return self.graph


def _write_min_valid_asset(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"x" * (MIN_VALID_SIZE + 1))


def test_programmatic_image_checks_reports_small_generated_images(tmp_path: Path) -> None:
    image_path = tmp_path / "cast" / "composites" / "cast_a.png"
    image_path.parent.mkdir(parents=True)
    image_path.write_bytes(b"tiny")

    assert programmatic_image_checks(tmp_path) == [
        "cast composite cast_a.png is 4 bytes - likely corrupt"
    ]


def test_phase4_preserve_locked_entity_from_disk_copies_upload_metadata() -> None:
    disk_graph = SimpleNamespace(
        cast={
            "cast_a": SimpleNamespace(
                composite_status="user_uploaded",
                composite_path="cast/composites/cast_a_upload.png",
                storage_object_path="project/cast/cast_a_upload.png",
                storage_bucket="assets",
            )
        },
        locations={},
        props={},
    )
    worker_graph = SimpleNamespace(
        cast={
            "cast_a": SimpleNamespace(
                composite_status="generated",
                composite_path="cast/composites/cast_a_old.png",
                storage_object_path="",
                storage_bucket="",
            )
        },
        locations={},
        props={},
    )

    assert phase4_preserve_locked_entity_from_disk(FakeStore(disk_graph), worker_graph, "cast", "cast_a")
    assert worker_graph.cast["cast_a"].composite_status == "user_uploaded"
    assert worker_graph.cast["cast_a"].composite_path == "cast/composites/cast_a_upload.png"
    assert worker_graph.cast["cast_a"].storage_object_path == "project/cast/cast_a_upload.png"
    assert worker_graph.cast["cast_a"].storage_bucket == "assets"


def test_build_phase4_asset_validation_context_accepts_runtime_wiring(tmp_path: Path) -> None:
    store_factory = lambda project_dir: FakeStore(SimpleNamespace(cast={}, locations={}, props={}))
    stream_calls: list[str] = []
    save_calls: list[Any] = []

    context = build_phase4_asset_validation_context(
        skills_dir=tmp_path / "skills",
        pipeline_run_id="run_4",
        phase="phase_4",
        graph_store_factory=store_factory,
        read_onboarding_config=lambda project_dir: {"aspectRatio": "16:9"},
        resolve_regen_image_size=lambda prompt_data, *, prompt_file: "landscape_16_9",
        stream_subprocess=lambda *_args, **_kwargs: stream_calls.append("stream"),
        assemble_composite_prompt_fn=lambda graph, entity_id: {"out_path": "cast/composites/a.png"},
        assemble_location_prompt_fn=lambda graph, entity_id: {"out_path": "locations/primary/a.png"},
        assemble_prop_prompt_fn=lambda graph, entity_id: {"out_path": "props/generated/a.png"},
        mark_cast_asset_fn=lambda *args, **kwargs: None,
        mark_location_asset_fn=lambda *args, **kwargs: None,
        mark_prop_asset_fn=lambda *args, **kwargs: None,
        save_graph_projection_fn=lambda *args, **kwargs: save_calls.append(args),
        log=lambda message: None,
        log_ok=lambda message: None,
        log_warn=lambda message: None,
        python_executable="python-test",
    )

    assert context.skills_dir == tmp_path / "skills"
    assert context.pipeline_run_id == "run_4"
    assert context.phase == "phase_4"
    assert context.graph_store_factory is store_factory
    assert context.python_executable == "python-test"
    assert context.read_onboarding_config(tmp_path)["aspectRatio"] == "16:9"
    context.stream_subprocess([])
    context.save_graph_projection("graph", tmp_path)
    assert stream_calls == ["stream"]
    assert save_calls == [("graph", tmp_path)]


def test_programmatic_asset_validation_skips_locked_valid_upload(tmp_path: Path) -> None:
    graph = SimpleNamespace(
        cast={
            "cast_a": SimpleNamespace(
                composite_status="user_uploaded",
                composite_path="cast/composites/cast_a.png",
            )
        },
        locations={},
        props={},
    )
    _write_min_valid_asset(tmp_path / "cast" / "composites" / "cast_a.png")
    saved: list[Any] = []

    def fail_stream(*args, **kwargs):
        raise AssertionError("locked valid uploads must not regenerate")

    context = Phase4AssetValidationContext(
        skills_dir=tmp_path / "skills",
        pipeline_run_id="run_1",
        phase="phase_4",
        graph_store_factory=lambda project_dir: FakeStore(graph),
        read_onboarding_config=lambda project_dir: {},
        resolve_regen_image_size=lambda prompt_data, *, prompt_file: "landscape_16_9",
        stream_subprocess=fail_stream,
        assemble_composite_prompt=lambda graph, entity_id: {
            "out_path": "cast/composites/cast_a.png",
            "prompt": "portrait",
        },
        assemble_location_prompt=lambda graph, entity_id: {},
        assemble_prop_prompt=lambda graph, entity_id: {},
        mark_cast_asset=lambda *args, **kwargs: None,
        mark_location_asset=lambda *args, **kwargs: None,
        mark_prop_asset=lambda *args, **kwargs: None,
        save_graph_projection=lambda *args, **kwargs: saved.append(args),
        log=lambda message: None,
        log_ok=lambda message: None,
        log_warn=lambda message: None,
        python_executable="python",
    )

    programmatic_asset_validation_and_regen(tmp_path, context)

    assert saved == []


def test_audit_phase4_assets_reports_missing_defaults(tmp_path: Path) -> None:
    graph = SimpleNamespace(
        cast={"cast_a": SimpleNamespace(composite_path="")},
        locations={"loc_a": SimpleNamespace(primary_image_path="")},
        props={"prop_a": SimpleNamespace(image_path="")},
    )
    _write_min_valid_asset(tmp_path / cast_composite_path("cast_a"))

    result = audit_phase4_assets(tmp_path, graph_store_factory=lambda project_dir: FakeStore(graph))

    assert result == {
        "ready": False,
        "missing_cast": [],
        "missing_locations": ["loc_a"],
        "missing_props": ["prop_a"],
        "total_missing": 2,
    }
