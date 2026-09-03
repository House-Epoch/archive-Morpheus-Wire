from __future__ import annotations

import json
import shutil
from pathlib import Path
from types import SimpleNamespace

import pytest

from pipeline.media_style import MEDIA_STYLE_PREFIX
from pipeline.storyatom.packages.execute import execute_packages
from pipeline.storyatom.packages.planner import (
    COMPLETE,
    STALE,
    plan_packages,
)
from pipeline.storyatom.packages.registry import PackageRegistry
from pipeline.storyatom.production_state import (
    load_production_state,
    save_production_state,
)


FIXTURE = (
    Path(__file__).resolve().parent
    / "fixtures"
    / "storyatom_package_smoke"
    / "orchid_confident_short_film_20260818"
)
REVISION = "sha256:31653bbfd95f91db405e9f9f63379d395f865e2588898f66bc7b3d424b0d19d8"
REFERENCE_KINDS = [
    "cast_base",
    "cast_variant",
    "prop_base",
    "prop_variant",
    "location_base",
    "location_variant",
]


@pytest.mark.asyncio
async def test_frozen_graph_rehearses_references_restart_frames_and_failures(
    tmp_path: Path,
) -> None:
    project = tmp_path / "orchid-production-rehearsal"
    shutil.copytree(FIXTURE, project)
    supplied_overlay = json.loads(
        (project / "smoke_production_state.json").read_text(encoding="utf-8")
    )
    save_production_state(project, supplied_overlay)

    provider_calls: list[tuple[str, object]] = []

    async def recording_provider(name: str, payload: object) -> object:
        provider_calls.append((name, payload))
        request_number = len(provider_calls)
        output_root = (
            Path(payload.output_dir)
            if name == "location_grid"
            else project / ".recording-provider"
        )
        output = output_root / f"request-{request_number:04d}.png"
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_bytes(f"deterministic-provider-output-{request_number}".encode())
        variants = {}
        if name == "location_grid":
            for cell in payload.location_seed["degree_cells"]:
                variant_id = cell["key"]
                cell_path = output_root / "locations" / "variants" / f"{variant_id}.txt"
                cell_path.parent.mkdir(parents=True, exist_ok=True)
                cell_path.write_text(
                    f"{variant_id}\n{cell['prose']}", encoding="utf-8"
                )
                variants[variant_id] = cell_path
        return SimpleNamespace(
            image_path=output,
            variant_paths=variants,
            provider="recording-fake",
            request_id=f"request-{request_number:04d}",
            cost_usd=0.0,
            status="succeeded",
        )

    references = await execute_packages(
        project,
        generate=recording_provider,
        kinds=REFERENCE_KINDS,
        scope="short-film",
        expected_authoring_revision=REVISION,
        current_authoring_revision=REVISION,
    )
    assert len(references.completed) == 164
    assert references.failed == []
    assert references.blocked_ids == []
    # Exactly three supplied bases materialize without a provider request.
    # 16 prop modes collapse to eight all-mode composites; 96 location
    # cells collapse to sixteen authored-family grids. Three supplied bases
    # materialize without provider work.
    # Seven base references are supplied by the fixture, so only 66 calls
    # cross the provider boundary; supplied media is adopted, never re-billed.
    assert len(provider_calls) == 66
    assert sum(name == "location_grid" for name, _payload in provider_calls) == 16

    durable = load_production_state(project)
    for package_id in (
        "pkg_cast_aqiao",
        "pkg_prop_bronze_mirror",
        "pkg_loc_carriage",
    ):
        row = durable["artifacts"][package_id]
        assert row["reference_contract_type"] == "supplied_reference"
        assert row["source_mode"] == "supplied"
        assert row["source_asset_id"].startswith("smoke_assets/")
        assert row["provider_request_id"] == ""
        assert (project / row["image_artifact_id"]).is_file()

    generated = durable["artifacts"]["pkg_cast_mei"]
    assert generated["reference_contract_type"] == "gen_reference"
    assert generated["authoring_revision"] == REVISION
    assert generated["provider"] == "recording-fake"
    assert generated["provider_request_id"]
    assert generated["exact_provider_prompt"].startswith(
        MEDIA_STYLE_PREFIX["live_clear"].strip()
    )
    assert "name: Mei" in generated["exact_provider_prompt"]
    state_plate = durable["artifacts"][
        "pkg_cast_mei_state_mei_pavilion_everyday"
    ]
    assert state_plate["parent_artifact_id"].endswith(
        "cast_mei_age_mei_adult_ref.png"
    )

    # A second execution call deliberately has no in-memory state from the
    # reference worker. It must hydrate exact durable artifacts from disk.
    frame_call_start = len(provider_calls)
    frames = await execute_packages(
        project,
        generate=recording_provider,
        kinds=["frame"],
        scope="short-film",
        expected_authoring_revision=REVISION,
        current_authoring_revision=REVISION,
    )
    assert len(frames.completed) == 134
    assert frames.failed == []
    assert frames.blocked_ids == []
    assert len(provider_calls) - frame_call_start == 134
    assert all(name == "frame" for name, _payload in provider_calls[frame_call_start:])
    assert all(
        all(path.is_file() for path in payload.reference_images)
        for _name, payload in provider_calls[frame_call_start:]
    )

    durable = load_production_state(project)
    frame_row = durable["artifacts"]["frame_scene_0001_0001"]
    first_frame_payload = provider_calls[frame_call_start][1]
    assert frame_row["exact_provider_prompt"] == first_frame_payload.prompt
    assert frame_row["provider_reference_order"] == [
        str(path) for path in first_frame_payload.reference_images
    ]
    assert frame_row["provider_request_id"]
    assert frame_row["input_authoring_revision"] == REVISION

    # The frozen graph intentionally preserves Story Atom's video gaps. The
    # production executor must fail closed rather than invent clip semantics.
    before_clips = len(provider_calls)
    clips = await execute_packages(
        project,
        generate=recording_provider,
        kinds=["clip"],
        scope="short-film",
        expected_authoring_revision=REVISION,
        current_authoring_revision=REVISION,
    )
    assert clips.completed == []
    assert clips.failed == []
    assert len(clips.blocked_ids) == 30
    assert all(": waiting_for_story_atom (" in row for row in clips.blocked)
    assert any("authored_renderer_contract_invalid" in row for row in clips.blocked)
    assert any("leftover_video_v2_gap" in row for row in clips.blocked)
    assert len(provider_calls) == before_clips

    registry = PackageRegistry.load(
        project,
        scope="short-film",
        current_authoring_revision=REVISION,
        expected_authoring_revision=REVISION,
        require_current=True,
    )
    planned = {
        row.identity: row
        for row in plan_packages(
            project,
            registry,
            kinds=set(REFERENCE_KINDS),
            state=load_production_state(project),
        )
    }
    assert planned["pkg_cast_aqiao"].readiness == COMPLETE

    # A non-renderable state variant may defer to its exact authored age parent
    # (Reliability Contract rule 6), but never to another state or invented
    # prose. Because this frame already rendered with the state plate, changing
    # that binding invalidates its fingerprint and makes it stale.
    durable = load_production_state(project)
    missing_state = durable["artifacts"]["state_mei_pavilion_everyday"]
    missing_state_path = project / missing_state["image_artifact_id"]
    missing_state_bytes = missing_state_path.read_bytes()
    missing_state_path.unlink()
    missing_frame = plan_packages(
        project,
        registry,
        kinds={"frame"},
        only=["frame_scene_0001_0001"],
        state=durable,
    )[0]
    assert missing_frame.readiness == STALE
    assert missing_frame.reason == "reference_binding_hash_changed"
    fallback = next(
        row
        for row in missing_frame.bindings.items
        if row.get("role") == "cast"
        and row.get("requested_cid") == "state_mei_pavilion_everyday"
    )
    assert fallback["fallback"] == "parent"
    assert fallback["cid"] == "age_mei_adult"
    assert fallback["exists"] is True
    missing_state_path.write_bytes(missing_state_bytes)

    # Replacing one supplied source invalidates only its package tree. The base
    # rematerializes without a provider call; the state derivative edits the
    # rematerialized age plate, and dependent frames become stale by fingerprint.
    replacement = project / "smoke_assets" / "cast_aqiao.supplied.txt"
    replacement.write_bytes(b"replacement-cast-aqiao")
    replaced_plan = {
        row.identity: row
        for row in plan_packages(
            project,
            registry,
            kinds=set(REFERENCE_KINDS),
            state=load_production_state(project),
        )
    }
    assert replaced_plan["pkg_cast_aqiao"].readiness == STALE
    assert replaced_plan["pkg_cast_mei"].readiness == COMPLETE
    replacement_call_start = len(provider_calls)
    replacement_report = await execute_packages(
        project,
        generate=recording_provider,
        kinds=REFERENCE_KINDS,
        only=["cast_aqiao"],
        scope="short-film",
        expected_authoring_revision=REVISION,
        current_authoring_revision=REVISION,
    )
    assert replacement_report.failed == []
    replacement_calls = provider_calls[replacement_call_start:]
    assert len(replacement_calls) == 1
    assert replacement_calls[0][0] == "cast_image"
    assert all(payload.base_image is not None for _name, payload in replacement_calls)
    post_replacement_frames = plan_packages(
        project,
        registry,
        kinds={"frame"},
        state=load_production_state(project),
    )
    assert any(row.readiness == STALE for row in post_replacement_frames)
    assert any(row.readiness == COMPLETE for row in post_replacement_frames)
