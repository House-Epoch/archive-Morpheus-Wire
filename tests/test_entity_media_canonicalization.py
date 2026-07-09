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
from pipeline.graph.prompt_assembler import assemble_cast_identity_prompt, assemble_composite_prompt
from pipeline.graph.runtime_state import (
    mark_cast_age_identity_asset,
    mark_cast_variant_asset,
    mark_cast_asset,
    mark_location_asset,
    mark_prop_variant_asset,
    save_graph_projection,
)
from pipeline.graph.schema import (
    CastAgeVariant,
    CastIdentity,
    CastNode,
    CastStateVariant,
    FramePromptNode,
    PropStateVariant,
    SpeciesRecord,
    SubLocationNode,
)
from pipeline.graph.store import GraphStore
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

    variant = graph.cast["cast_nova"].age_variants["default"].states["rain_drenched"]
    assert variant.media_path == "cast/variants/cast_nova_rain_drenched.png"
    assert variant.image_path == "cast/variants/cast_nova_rain_drenched.png"


def test_prop_variant_asset_marks_media_path(tmp_path: Path) -> None:
    graph = build_live_smoke_graph(tmp_path)

    assert mark_prop_variant_asset(
        graph,
        "prop_signal_pager",
        "lit",
        "props/variants/prop_signal_pager_lit.png",
    )

    variant = graph.props["prop_signal_pager"].state_variants["lit"]
    assert variant.media_path == "props/variants/prop_signal_pager_lit.png"
    assert variant.image_path == "props/variants/prop_signal_pager_lit.png"


def test_generate_state_edit_one_preserves_prop_variant_tag_and_base_input(tmp_path: Path) -> None:
    module = _load_graph_generate_assets_module()

    class FakeResponse:
        status_code = 200
        content = b"{}"
        text = "{}"

        def json(self) -> dict[str, str]:
            return {"model": "test-model"}

        def raise_for_status(self) -> None:
            return None

    class FakeClient:
        async def post(self, url: str, *, json: dict, timeout: int,
                       headers: dict | None = None) -> FakeResponse:
            assert url.endswith("/internal/edit-image")
            assert json["input_path"].endswith("props/generated/prop_signal_pager.png")
            assert json["output_path"].endswith("props/variants/prop_signal_pager_lit.png")
            return FakeResponse()

    result = asyncio.run(
        module.generate_state_edit_one(
            FakeClient(),
            {
                "project_dir": tmp_path,
                "category": "prop_variant",
                "entity_id": "prop_signal_pager",
                "variant_tag": "lit",
                "base_abs": tmp_path / "props/generated/prop_signal_pager.png",
                "prompt": "edit lit pager from base pager",
                "size": "landscape_16_9",
                "prompt_data": {"prompt": "lit pager", "size": "landscape_16_9"},
                "out_rel": "props/variants/prop_signal_pager_lit.png",
                "out_abs": tmp_path / "props/variants/prop_signal_pager_lit.png",
            },
            run_id="test",
            phase="phase_4",
        )
    )

    assert result["success"] is True
    assert result["category"] == "prop_variant"
    assert result["entity_id"] == "prop_signal_pager"
    assert result["variant_tag"] == "lit"


def test_phase4_prop_state_work_items_edit_from_base_prop_reference(tmp_path: Path) -> None:
    module = _load_graph_generate_assets_module()
    graph = build_live_smoke_graph(tmp_path)
    _write_image(tmp_path / "props/generated/prop_signal_pager.png")
    graph.props["prop_signal_pager"].state_variants["lit"] = PropStateVariant(
        parent_node_id="prop_signal_pager",
        state_tag="lit",
        appearance="green screen actively glowing through the cracked cover",
        operation="pulsing urgent alert",
    )

    work_items, projected = module._build_prop_variant_work_items(graph, tmp_path, skip_existing=False)

    assert projected == []
    assert len(work_items) == 1
    item = work_items[0]
    assert item["category"] == "prop_variant"
    assert item["base_abs"] == tmp_path / "props/generated/prop_signal_pager.png"
    assert item["out_rel"] == "props/variants/prop_signal_pager_lit.png"
    assert "source image as the PropIdentity lock" in item["prompt"]
    assert "green screen actively glowing" in item["prompt"]


def test_phase4_location_state_work_items_retired_for_first_class_sublocations(tmp_path: Path) -> None:
    """Sub-locations are now FIRST-CLASS: they generate their own directional 2x2
    grid through the MAIN locations loop (``_iter_entity_ids('locations')`` ->
    ``/internal/generate-location-grid`` with ``root_floorplan`` + ``sub_anchor``).
    The legacy parent edit-image path (``_build_location_state_work_items``) is
    retired to a no-op to avoid double-generation; it must return ``([], [])`` and
    the sub-location id must appear in the main locations enumeration instead.
    """
    module = _load_graph_generate_assets_module()
    graph = build_live_smoke_graph(tmp_path)
    _write_image(tmp_path / "locations/primary/loc_rooftop.png")
    mark_location_asset(graph, "loc_rooftop", "locations/primary/loc_rooftop.png")
    graph.sublocations["loc_rooftop_antenna_bay"] = SubLocationNode(
        location_id="loc_rooftop_antenna_bay",
        parent_location_id="loc_rooftop",
        name="Antenna Bay",
        description="tight service bay around the antenna mast",
        structures="antenna mast, cable tray, metal access ladder",
        eastfacing="city skyline visible past the mast",
    )

    # The legacy edit-image work-item builder is retired to a stable no-op.
    work_items, projected = module._build_location_state_work_items(graph, tmp_path, skip_existing=False)
    assert work_items == []
    assert projected == []

    # The sub-location is instead enumerated by the MAIN locations loop, so it
    # generates its own grid through the same /internal/generate-location-grid path
    # as root locations (root ids + sub-location ids).
    location_ids = module._iter_entity_ids(graph, "locations")
    assert "loc_rooftop" in location_ids
    assert "loc_rooftop_antenna_bay" in location_ids


def test_cast_age_variant_assets_mark_nested_media_paths(tmp_path: Path) -> None:
    graph = build_live_smoke_graph(tmp_path)
    graph.cast["cast_nova"].age_variants["child_8"] = CastAgeVariant(
        tag="child_8",
        summary="Nova as a child",
        states={
            "school_uniform": CastStateVariant(
                parent_node_id="cast_nova",
                state_tag="school_uniform",
                top="blue blazer",
            )
        },
    )

    assert mark_cast_age_identity_asset(
        graph,
        "cast_nova",
        "child_8",
        "cast/composites/cast_nova_child_8_ref.png",
    )
    assert mark_cast_variant_asset(
        graph,
        "cast_nova",
        "school_uniform",
        "cast/variants/cast_nova_child_8_school_uniform.png",
        age_tag="child_8",
    )

    age_variant = graph.cast["cast_nova"].age_variants["child_8"]
    assert age_variant.media_path == "cast/composites/cast_nova_child_8_ref.png"
    assert age_variant.states["school_uniform"].media_path == "cast/variants/cast_nova_child_8_school_uniform.png"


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
    assert graph.cast["cast_nova"].age_variants["default"].states["base"].media_path == "cast/variants/cast_nova_base.png"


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


def test_save_graph_projection_uses_active_age_cast_state_paths(tmp_path: Path) -> None:
    graph = build_live_smoke_graph(tmp_path)
    graph.cast["cast_nova"].age_variants["child_8"] = CastAgeVariant(
        tag="child_8",
        states={
            "school_uniform": CastStateVariant(
                parent_node_id="cast_nova",
                state_tag="school_uniform",
                media_path="cast/variants/cast_nova_child_8_school_uniform.png",
            )
        },
    )
    frame = graph.frames["f_001"]
    frame.cast_visible[0].active_age = "child_8"
    frame.cast_visible[0].active_state_tag = "school_uniform"
    frame.cast_visible[0].state = "school_uniform"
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
    assert saved.frames["f_001"].cast_visible[0].media_path == "cast/variants/cast_nova_child_8_school_uniform.png"
    assert (
        saved.frame_prompt_nodes["f_001"].cast_media_paths["cast_nova"]
        == "cast/variants/cast_nova_child_8_school_uniform.png"
    )


def test_save_graph_projection_replaces_stale_direct_cast_media_path(tmp_path: Path) -> None:
    graph = build_live_smoke_graph(tmp_path)
    graph.cast["cast_nova"].state_variants["base"] = CastStateVariant(
        parent_node_id="cast_nova",
        state_tag="base",
        media_path="cast/variants/cast_nova_base.png",
    )
    graph.cast["cast_nova"].state_variants["bloodied"] = CastStateVariant(
        parent_node_id="cast_nova",
        state_tag="bloodied",
        media_path="cast/variants/cast_nova_bloodied.png",
    )
    frame = graph.frames["f_001"]
    frame.cast_visible[0].active_state_tag = "bloodied"
    frame.cast_visible[0].state = "bloodied"
    frame.cast_visible[0].media_path = "cast/variants/cast_nova_base.png"
    graph.frame_prompt_nodes["f_001"] = FramePromptNode(
        frame_id="f_001",
        parent_beat_id=frame.parent_beat_id,
        visible_cast_ids=["cast_nova"],
        cast_media_paths={"cast_nova": "cast/variants/cast_nova_base.png"},
        frame=frame,
    )

    save_graph_projection(graph, tmp_path)

    saved = GraphStore(tmp_path).load()
    assert saved.frames["f_001"].cast_visible[0].media_path == "cast/variants/cast_nova_bloodied.png"
    assert (
        saved.frame_prompt_nodes["f_001"].cast_media_paths["cast_nova"]
        == "cast/variants/cast_nova_bloodied.png"
    )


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

    assert "undergarment-clothed, plain neutral coverage look" in prompt
    assert "undergarment-clothed" not in variant_prompt


def test_cast_identity_prompt_is_species_owned_and_state_free_per_age(tmp_path: Path) -> None:
    graph = build_live_smoke_graph(tmp_path)
    cast = graph.cast["cast_nova"]
    cast.species = "auroran"
    schema_node = CastNode(cast_id="cast_luma", name="Luma", species="auroran", identity=CastIdentity())
    assert schema_node.identity.species == "auroran"
    graph.world.species_records.append(
        SpeciesRecord(tag="auroran", anatomy="translucent throat fan and pearl-gray skin")
    )
    cast.age_variants["child_8"] = CastAgeVariant(
        tag="child_8",
        summary="small child with softer cheeks and wary eyes",
        height="short",
        build="slight",
        hair_length="chin-length",
        hair_color="auburn",
        states={
            "school_uniform": CastStateVariant(
                parent_node_id="cast_nova",
                state_tag="school_uniform",
                top="blue blazer",
                condition="muddy knees",
            )
        },
    )

    payload = assemble_cast_identity_prompt(graph, "cast_nova", age_tag="child_8")
    prompt = payload["prompt"].lower()

    assert payload["out_path"] == "cast/composites/cast_nova_child_8_ref.png"
    assert "species: auroran" in prompt
    assert "translucent throat fan" in prompt
    assert "active age tag: child_8" in prompt
    assert "small child with softer cheeks" in prompt
    assert "blue blazer" not in prompt
    assert "muddy knees" not in prompt
    assert "identity pass only" in prompt


def test_cast_identity_prompt_allows_animal_cast(tmp_path: Path) -> None:
    graph = build_live_smoke_graph(tmp_path)
    cast = graph.cast["cast_nova"]
    cast.name = "Rook"
    cast.display_name = "Rook"
    cast.species = "dog"
    cast.identity = CastIdentity(
        species="dog",
        physical_description="large black-and-tan shepherd dog with alert ears and a curled tail",
    )
    graph.world.species_records.append(
        SpeciesRecord(tag="dog", anatomy="quadruped canine body, muzzle, paws, tail, fur coat")
    )

    prompt = assemble_cast_identity_prompt(graph, "cast_nova")["prompt"].lower()

    assert "species: dog" in prompt
    assert "quadruped canine body" in prompt
    assert "species-accurate body" in prompt
    assert "species-appropriate baseline body" in prompt
    assert "exactly one cast subject" in prompt
    assert "output one cast subject only" in prompt
    assert "not converted into a person or mascot suit" in prompt
    assert "not anime" in prompt
    assert "exactly one person" not in prompt
    assert "output one person only" not in prompt
    assert "human performer" not in prompt
    assert "undergarment-clothed" not in prompt


def test_phase4_cast_state_work_items_derive_from_matching_age_identity(tmp_path: Path) -> None:
    module = _load_graph_generate_assets_module()
    graph = build_live_smoke_graph(tmp_path)
    cast = graph.cast["cast_nova"]
    cast.state_variants["base"] = CastStateVariant(
        parent_node_id="cast_nova",
        state_tag="base",
        clothing="weatherproof black coat",
    )
    cast.age_variants["child_8"] = CastAgeVariant(
        tag="child_8",
        summary="Nova as a child",
        states={
            "school_uniform": CastStateVariant(
                parent_node_id="cast_nova",
                state_tag="school_uniform",
                top="blue blazer",
            )
        },
    )
    _write_image(tmp_path / "cast/composites/cast_nova_ref.png")
    _write_image(tmp_path / "cast/composites/cast_nova_child_8_ref.png")

    work_items, projected = module._build_cast_variant_work_items(graph, tmp_path, skip_existing=False)

    assert projected == []
    by_key = {
        (item["age_tag"], item["variant_tag"]): item
        for item in work_items
    }
    assert by_key[("default", "base")]["base_abs"] == tmp_path / "cast/composites/cast_nova_ref.png"
    assert by_key[("default", "base")]["out_rel"] == "cast/variants/cast_nova_base.png"
    assert by_key[("child_8", "school_uniform")]["base_abs"] == tmp_path / "cast/composites/cast_nova_child_8_ref.png"
    assert by_key[("child_8", "school_uniform")]["out_rel"] == "cast/variants/cast_nova_child_8_school_uniform.png"
