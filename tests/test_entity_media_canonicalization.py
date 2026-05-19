from __future__ import annotations

import asyncio
import importlib.machinery
import importlib.util
import os
from io import BytesIO
from pathlib import Path

from PIL import Image

import web.sidecar_app as server
import web.workspace_api as workspace_api
import web.workspace_graph as workspace_graph
from pipeline.phase4_asset_validation import (
    MIN_VALID_SIZE,
    Phase4AssetValidationContext,
    programmatic_asset_validation_and_regen,
)
from pipeline.graph.prompt_assembler import (
    assemble_composite_prompt,
    assemble_location_prompt,
    assemble_prop_prompt,
)
from pipeline.graph.runtime_state import (
    mark_cast_asset,
    mark_cast_variant_asset,
    mark_location_asset,
    mark_prop_asset,
    save_graph_projection,
)
from pipeline.graph.schema import CastStateVariant, FramePromptNode
from pipeline.graph.store import GraphStore
from pipeline.project_runtime_config import resolve_regen_image_size
from tests.test_pipeline_smoke_e2e import build_live_smoke_graph


def _image_bytes(fmt: str = "JPEG", *, color: tuple[int, int, int] = (180, 40, 90)) -> bytes:
    buffer = BytesIO()
    image = Image.new("RGB", (96, 96), color)
    image.save(buffer, format=fmt)
    return buffer.getvalue()


def _write_image(
    path: Path,
    fmt: str = "PNG",
    *,
    color: tuple[int, int, int] = (40, 90, 180),
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (96, 96), color).save(path, format=fmt)


def _write_min_valid_asset(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"x" * (MIN_VALID_SIZE + 1))


def _load_graph_generate_assets_module():
    path = (
        Path(__file__).resolve().parents[1]
        / "pipeline"
        / "agent"
        / "skills"
        / "graph_generate_assets"
    )
    loader = importlib.machinery.SourceFileLoader("graph_generate_assets_under_test", str(path))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    assert spec is not None
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


def test_entity_upload_jpeg_is_saved_as_canonical_png_and_removes_stale_sibling(
    tmp_path: Path,
) -> None:
    stale = workspace_api.entity_upload_path(tmp_path, "cast_nova", "cast", "upload.jpg")
    _write_image(stale, "JPEG")

    target, stale_rels = server._save_entity_upload_as_png(
        tmp_path,
        "cast_nova",
        "cast",
        _image_bytes("JPEG"),
    )

    assert target == workspace_api.entity_upload_path(tmp_path, "cast_nova", "cast", ".png")
    assert target.exists()
    assert not stale.exists()
    assert "cast/composites/cast_nova_ref.jpg" in stale_rels
    with Image.open(target) as image:
        assert image.format == "PNG"


def test_attach_entity_image_marks_prop_upload_and_replaces_storage_pointer(
    tmp_path: Path,
    monkeypatch,
) -> None:
    graph = build_live_smoke_graph(tmp_path)
    GraphStore(tmp_path).save(graph)
    target = workspace_api.entity_upload_path(tmp_path, "prop_signal_pager", "prop", ".png")
    _write_image(target, "PNG")

    monkeypatch.setattr(workspace_graph, "sync_graph_snapshot_to_local", lambda *args, **kwargs: None)
    monkeypatch.setattr(workspace_graph, "schedule_graph_persistence", lambda *args, **kwargs: None)

    workspace_api.attach_entity_image(
        tmp_path,
        "prop",
        "prop_signal_pager",
        target,
        modified_by="ui_upload",
        storage_object_path="project-a/props/generated/prop_signal_pager.png",
        storage_bucket="project-assets",
    )

    saved = GraphStore(tmp_path).load()
    prop = saved.props["prop_signal_pager"]
    assert prop.image_path == "props/generated/prop_signal_pager.png"
    assert prop.image_status == "user_uploaded"
    assert prop.storage_object_path == "project-a/props/generated/prop_signal_pager.png"
    assert prop.storage_bucket == "project-assets"
    invalidations = workspace_api.load_workspace_state(tmp_path).get("pipelineInvalidations") or {}
    assert "phase_4" not in invalidations
    assert invalidations["phase_5"]["reason"] == "user_reference_image_uploaded"


def test_phase4_existing_asset_uses_latest_sibling_and_canonicalizes_to_png(tmp_path: Path) -> None:
    module = _load_graph_generate_assets_module()
    graph = build_live_smoke_graph(tmp_path)
    cast = graph.cast["cast_nova"]
    cast.composite_path = "cast/composites/cast_nova_ref.jpeg"
    cast.composite_status = "user_uploaded"

    canonical_png = tmp_path / "cast/composites/cast_nova_ref.png"
    uploaded_jpeg = tmp_path / "cast/composites/cast_nova_ref.jpeg"
    _write_image(canonical_png, "PNG", color=(20, 30, 40))
    _write_image(uploaded_jpeg, "JPEG", color=(200, 180, 30))
    os.utime(canonical_png, (100, 100))
    os.utime(uploaded_jpeg, (200, 200))

    item = {
        "out_rel": "cast/composites/cast_nova_ref.png",
        "out_abs": canonical_png,
    }

    selected = module._canonicalize_existing_entity_asset(
        tmp_path,
        graph,
        "cast",
        "cast_nova",
        item,
    )

    assert selected == canonical_png
    assert canonical_png.exists()
    assert not uploaded_jpeg.exists()
    with Image.open(canonical_png) as image:
        assert image.format == "PNG"


def test_phase4_preserves_agent_locked_reference_status(tmp_path: Path) -> None:
    module = _load_graph_generate_assets_module()
    graph = build_live_smoke_graph(tmp_path)
    cast = graph.cast["cast_nova"]
    cast.composite_path = "cast/composites/cast_nova_ref.png"
    cast.composite_status = "agent_locked"
    target = tmp_path / "cast/composites/cast_nova_ref.png"
    _write_image(target, "PNG")

    module._mark_graph_asset(
        graph,
        "cast",
        "cast_nova",
        "cast/composites/cast_nova_ref.png",
        run_id="test",
        phase="phase_4",
    )

    assert graph.cast["cast_nova"].composite_status == "agent_locked"


def test_asset_validation_does_not_demote_or_regenerate_user_upload(tmp_path: Path) -> None:
    graph = build_live_smoke_graph(tmp_path)
    cast = graph.cast["cast_nova"]
    cast.composite_path = "cast/composites/cast_nova_ref.png"
    cast.composite_status = "user_uploaded"
    GraphStore(tmp_path).save(graph)

    _write_min_valid_asset(tmp_path / assemble_composite_prompt(graph, "cast_nova")["out_path"])
    for location_id in graph.locations:
        _write_min_valid_asset(tmp_path / assemble_location_prompt(graph, location_id)["out_path"])
    for prop_id in graph.props:
        _write_min_valid_asset(tmp_path / assemble_prop_prompt(graph, prop_id)["out_path"])

    def fail_regen(*args, **kwargs):
        raise AssertionError("asset validation must not regenerate locked user uploads")

    context = Phase4AssetValidationContext(
        skills_dir=tmp_path / "skills",
        pipeline_run_id="run_1",
        phase="phase_4",
        graph_store_factory=GraphStore,
        read_onboarding_config=lambda project_dir: {},
        resolve_regen_image_size=lambda prompt_data, *, prompt_file: resolve_regen_image_size(
            prompt_data,
            prompt_file=prompt_file,
        ),
        stream_subprocess=fail_regen,
        assemble_composite_prompt=assemble_composite_prompt,
        assemble_location_prompt=assemble_location_prompt,
        assemble_prop_prompt=assemble_prop_prompt,
        mark_cast_asset=mark_cast_asset,
        mark_location_asset=mark_location_asset,
        mark_prop_asset=mark_prop_asset,
        save_graph_projection=save_graph_projection,
        log=lambda message: None,
        log_ok=lambda message: None,
        log_warn=lambda message: None,
    )

    programmatic_asset_validation_and_regen(tmp_path, context)

    saved = GraphStore(tmp_path).load()
    assert saved.cast["cast_nova"].composite_status == "user_uploaded"


def test_phase4_locked_result_refreshes_worker_graph_from_disk(tmp_path: Path) -> None:
    module = _load_graph_generate_assets_module()
    disk_graph = build_live_smoke_graph(tmp_path)
    disk_graph.cast["cast_nova"].composite_status = "user_uploaded"
    disk_graph.cast["cast_nova"].composite_path = "cast/composites/cast_nova_ref.png"
    disk_graph.cast["cast_nova"].storage_object_path = "project-a/cast/composites/cast_nova_ref.png"
    GraphStore(tmp_path).save(disk_graph)

    worker_graph = build_live_smoke_graph(tmp_path)
    worker_graph.cast["cast_nova"].composite_status = "generated"

    assert module._preserve_locked_entity_from_disk(tmp_path, worker_graph, "cast", "cast_nova")
    assert worker_graph.cast["cast_nova"].composite_status == "user_uploaded"
    assert (
        worker_graph.cast["cast_nova"].storage_object_path
        == "project-a/cast/composites/cast_nova_ref.png"
    )


def test_cast_variant_generation_serializes_prompts_per_cast(
    tmp_path: Path,
    monkeypatch,
) -> None:
    module = _load_graph_generate_assets_module()
    active: dict[str, int] = {}
    max_active: dict[str, int] = {}
    calls: list[str] = []

    async def fake_generate_one(client, item, *, run_id: str = "", phase: str = ""):
        cast_id = item["entity_id"]
        active[cast_id] = active.get(cast_id, 0) + 1
        max_active[cast_id] = max(max_active.get(cast_id, 0), active[cast_id])
        calls.append(f"{cast_id}:{item['variant_tag']}")
        await asyncio.sleep(0.01)
        active[cast_id] -= 1
        return {
            "success": True,
            "category": "cast_variant",
            "entity_id": cast_id,
            "variant_tag": item["variant_tag"],
            "path": str(tmp_path / f"{cast_id}_{item['variant_tag']}.png"),
        }

    monkeypatch.setattr(module, "generate_cast_variant_one", fake_generate_one)

    success, failed, results = asyncio.run(
        module.generate_cast_variant_batch(
            [
                {"entity_id": "cast_a", "variant_tag": "wet"},
                {"entity_id": "cast_a", "variant_tag": "dirty"},
                {"entity_id": "cast_b", "variant_tag": "formal"},
            ],
            batch_size=10,
        )
    )

    assert success == 3
    assert failed == 0
    assert len(results) == 3
    assert max_active["cast_a"] == 1
    assert calls.index("cast_a:wet") < calls.index("cast_a:dirty")


def test_cast_variant_asset_marks_media_path(tmp_path: Path) -> None:
    graph = build_live_smoke_graph(tmp_path)

    assert mark_cast_variant_asset(
        graph,
        "cast_nova",
        "rain_drenched",
        "cast/variants/cast_nova_rain_drenched.png",
    )

    variant = graph.cast["cast_nova"].state_variants["rain_drenched"]
    assert variant.media_path == "cast/variants/cast_nova_rain_drenched.png"
    assert variant.image_path == "cast/variants/cast_nova_rain_drenched.png"


def test_phase4_projects_base_cast_variant_for_frame_owned_refs(tmp_path: Path) -> None:
    module = _load_graph_generate_assets_module()
    graph = build_live_smoke_graph(tmp_path)
    _write_image(tmp_path / "cast/composites/cast_nova_ref.png")
    mark_cast_asset(graph, "cast_nova", "cast/composites/cast_nova_ref.png")
    graph.cast["cast_nova"].state_variants["base"] = CastStateVariant(
        parent_node_id="cast_nova",
        state_tag="base",
        derived_from="base",
    )
    graph.cast["cast_nova"].state_variants["base"].media_path = ""
    graph.cast["cast_nova"].state_variants["base"].image_path = ""

    projected = module._project_base_cast_variant_assets(
        graph,
        tmp_path,
        run_id="test",
        phase="phase_4",
        skip_existing=False,
    )

    assert projected == 1
    assert (tmp_path / "cast/variants/cast_nova_base.png").exists()
    assert graph.cast["cast_nova"].state_variants["base"].media_path == "cast/variants/cast_nova_base.png"


def test_save_graph_projection_fills_frame_cast_media_paths_from_variants(tmp_path: Path) -> None:
    graph = build_live_smoke_graph(tmp_path)
    graph.cast["cast_nova"].state_variants["base"] = CastStateVariant(
        parent_node_id="cast_nova",
        state_tag="base",
        derived_from="base",
    )
    graph.cast["cast_nova"].state_variants["base"].media_path = "cast/variants/cast_nova_base.png"
    frame = graph.frames["f_001"]
    frame.cast_visible[0].media_path = ""
    graph.frame_prompt_nodes["f_001"] = FramePromptNode(
        frame_id="f_001",
        parent_beat_id=frame.parent_beat_id,
        visible_cast_ids=["cast_nova"],
        frame=frame,
    )
    graph.frame_prompt_nodes["f_001"].cast_media_paths = {}

    save_graph_projection(graph, tmp_path)

    saved = GraphStore(tmp_path).load()
    assert saved.frames["f_001"].cast_visible[0].media_path == "cast/variants/cast_nova_base.png"
    assert saved.frame_prompt_nodes["f_001"].cast_media_paths["cast_nova"] == "cast/variants/cast_nova_base.png"


def test_cast_reference_prompts_forbid_labels_and_extra_people(tmp_path: Path) -> None:
    module = _load_graph_generate_assets_module()
    graph = build_live_smoke_graph(tmp_path)

    prompt = assemble_composite_prompt(graph, "cast_nova")["prompt"].lower()
    variant_prompt = module._variant_edit_prompt(
        graph.cast["cast_nova"],
        CastStateVariant(
            state_tag="rain_drenched",
            description="rain-drenched jacket and wet hair",
        ),
    ).lower()

    for text in (prompt, variant_prompt):
        assert "exactly one person" in text or "single-character" in text
        assert "no companions" in text
        assert "readable text" in text
        assert "nameplate" in text
