"""Real source labels, synthetic accepted frames; no provider or live writes."""

import json
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from pipeline.directing import runtime as runtime_module
from pipeline.directing import video_compile
from pipeline.directing.prompts import DirectorInputError
from pipeline.directing.renderer_projection import POLICY, projection_prompt
from pipeline.directing.video_routes import (
    VideoProfileError,
    validate_compiled_video_request,
    video_payload_input,
)
from pipeline.production.board import canonical, digest
from tests.test_ms_director_runtime import setup_runtime
from tests.test_ms_video_projection import real_catalog_input, replace_task

SOURCES = Path(__file__).parent / "fixtures/ms_video/brass_key_component_sources.json"


async def named_input(monkeypatch):
    prepared, decision, task = await real_catalog_input(monkeypatch)
    task = deepcopy(task)
    task["EXECUTION"]["renderer_projection"] = deepcopy(POLICY)
    task["STORY_SLICE"].update(
        authored_sources=json.loads(SOURCES.read_text(encoding="utf-8")),
        source_reference={"artifact_id": "source-fixture", "sha256": "a" * 64},
        graph_reference={"artifact_id": "graph-fixture", "sha256": "b" * 64},
    )
    decision["envelope"]["result"]["revision"] = deepcopy(
        task["CALL"]["context_manifest"]["revision"]
    )
    return replace_task(prepared, task), decision, task


@pytest.mark.asyncio
async def test_named_projection_preserves_every_semantic_section_and_complete_mapping(
    monkeypatch,
):
    prepared, decision, task = await named_input(monkeypatch)
    original = prepared.record()
    projected = await video_compile.compile_video_direction(prepared, decision)
    legacy_task = deepcopy(task)
    legacy_task["EXECUTION"].pop("renderer_projection")
    legacy = await video_compile.compile_video_direction(
        replace_task(prepared, legacy_task), decision
    )
    named = json.loads(video_payload_input(projected)["prompt"])
    old = json.loads(video_payload_input(legacy)["prompt"])
    audit = projected["renderer_projection"]
    assert projected["format"] == "ms.compiled-video/3.0.0"
    assert (
        legacy["format"] == "ms.compiled-video/2.0.0"
        and "renderer_projection" not in legacy
    )
    for key in set(old) - {"visual_inputs_in_order"}:
        assert named[key] == old[key]
    assert audit["canonical_inputs"] == old["visual_inputs_in_order"]
    assert audit["catalog_snapshot"] == task["CATALOG"]["snapshot"]
    assert audit["authored_sources"] == task["STORY_SLICE"]["authored_sources"]
    assert audit["provenance"]["director_input_digest"] == prepared.input_digest
    assert audit["provenance"]["decision_digest"] == digest(decision)
    subjects = named["visual_inputs_in_order"][0]["subjects"]
    assert subjects[:3] == [
        {"subject": "S1", "name": "Mara", "age": "adult", "state": "harbor exchange"},
        {
            "subject": "S2",
            "name": "Ivo",
            "age": "adult",
            "state": "dusk counter holding key",
        },
        {
            "subject": "S3",
            "name": "the clerk",
            "age": "adult",
            "state": "working at the counter",
        },
    ]
    assert subjects[4] == {
        "subject": "S5",
        "name": "brass key with round blue tag",
        "mode": "held",
    }
    assert [row["alias"] for row in audit["aliases"]] == [f"S{i}" for i in range(1, 7)]
    assert audit["aliases"][2]["component_ids"] == [
        "cast_clerk",
        "age_clerk_adult",
        "state_clerk_working_at_counter",
    ]
    old_chars = len(video_payload_input(legacy)["prompt"])
    new_chars = len(video_payload_input(projected)["prompt"])
    assert new_chars < old_chars - 500 and new_chars <= 4096
    assert projected["references"] == legacy["references"]
    assert (
        projected["profile"] == legacy["profile"]
        and projected["timing"] == legacy["timing"]
    )
    assert prepared.record() == original
    assert (
        validate_compiled_video_request(json.loads(canonical(projected))) == projected
    )
    assert canonical(
        validate_compiled_video_request(json.loads(canonical(legacy)))
    ) == canonical(legacy)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "change", ["missing", "stale", "opaque", "duplicate_name", "ambiguous_variant"]
)
async def test_no_missing_or_ambiguous_source_labels_are_invented(monkeypatch, change):
    prepared, decision, task = await named_input(monkeypatch)
    source = next(
        row
        for row in task["STORY_SLICE"]["authored_sources"]
        if row["object_id"] == "state_mara_harbor_exchange"
    )
    if change == "missing":
        task["STORY_SLICE"]["authored_sources"].remove(source)
    elif change == "stale":
        source["stale"] = True
    elif change == "opaque":
        source["fields"]["name"] = source["object_id"]
    elif change == "duplicate_name":
        next(
            row
            for row in task["CATALOG"]["snapshot"]["entries"]
            if row["entity_id"] == "cast_ivo"
        )["display_name"] = "Mara"
    else:
        catalog = next(
            row
            for row in task["CATALOG"]["snapshot"]["entries"]
            if row["entity_id"] == "cast_mara"
        )
        duplicate = deepcopy(
            next(
                row
                for row in catalog["variants"]
                if row["variant_id"] == "state_mara_harbor_exchange"
            )
        )
        duplicate["variant_id"] = "state_mara_indistinguishable"
        catalog["variants"].append(duplicate)
        task["MEDIA"]["artifacts"][0]["variant_ids"].append(duplicate["variant_id"])
    with pytest.raises(DirectorInputError, match="label|ambiguous"):
        await video_compile.compile_video_direction(
            replace_task(prepared, task), decision
        )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "change",
    [
        "alias",
        "source",
        "canonical_variant",
        "order",
        "slot",
        "role",
        "reference",
        "revision",
        "semantic",
        "policy",
    ],
)
async def test_cold_compiled_validator_rejects_tampered_mapping_or_payload(
    monkeypatch, change
):
    prepared, decision, _ = await named_input(monkeypatch)
    result = await video_compile.compile_video_direction(prepared, decision)
    audit = result["renderer_projection"]
    if change == "alias":
        audit["aliases"][0]["entity_id"] = "cast_other"
    elif change == "source":
        audit["authored_sources"][0]["fields"]["band"] = "child"
    elif change == "canonical_variant":
        audit["canonical_inputs"][0]["pictured_subjects"][0]["variants"][0][
            "component_ids"
        ] = ["cast_mara"]
    elif change == "order":
        audit["canonical_inputs"][0]["input_index"] = 2
    elif change in {"slot", "role"}:
        audit["canonical_inputs"][0][
            "provider_input_path" if change == "slot" else "role"
        ] = "wrong"
    elif change == "reference":
        audit["provenance"]["reference_artifacts"][0]["sha256"] = "f" * 64
    elif change == "revision":
        audit["provenance"]["revision_stamp"]["board_revision"] = "foreign"
    elif change == "semantic":
        audit["semantic_body"]["visual_guidance"] = "Changed use of images."
    else:
        audit["policy"]["preserve_complete_semantic_content"] = False
    result["request_digest"] = digest(
        {key: value for key, value in result.items() if key != "request_digest"}
    )
    with pytest.raises((DirectorInputError, VideoProfileError)):
        validate_compiled_video_request(result)


@pytest.mark.asyncio
async def test_board_geometry_and_exact_cell_binding_stay_losslessly_paired(
    monkeypatch,
):
    prepared, decision, _ = await named_input(monkeypatch)
    compiled = await video_compile.compile_video_direction(prepared, decision)
    record = deepcopy(compiled["renderer_projection"])
    binding = record["canonical_inputs"][0]
    binding["board"] = {
        "annotation_mode": "none",
        "cells_in_reading_order": [
            {
                "cell_id": "left",
                "frame_id": "frame_a",
                "chr_ids": ["chr_1", "chr_2"],
                "state_ids": ["state_mara_harbor_exchange"],
                "bbox": [0, 0, 0.5, 1],
                "pictured_subjects": binding["pictured_subjects"][:1],
            },
            {
                "cell_id": "right",
                "frame_id": "frame_b",
                "chr_ids": ["chr_3"],
                "state_ids": ["state_ivo_dusk_counter_holding_key"],
                "bbox": [0.5, 0, 0.5, 1],
                "pictured_subjects": binding["pictured_subjects"][1:2],
            },
        ],
    }
    # Exercise the pure projection on a synthetic board binding; actual board
    # acceptance/provenance validation is tested in test_ms_video_projection.
    from pipeline.directing.renderer_projection import _derive

    record["aliases"], record["projected_inputs"] = _derive(record)
    body = json.loads(projection_prompt(record))
    cells = body["visual_inputs_in_order"][0]["board"]["cells_in_reading_order"]
    assert [cell["bbox"] for cell in cells] == [[0, 0, 0.5, 1], [0.5, 0, 0.5, 1]]
    assert [cell["subjects"][0]["subject"] for cell in cells] == ["S1", "S2"]
    assert [cell["cell"] for cell in cells] == [1, 2]
    assert record["canonical_inputs"][0]["board"]["cells_in_reading_order"][0][
        "chr_ids"
    ] == ["chr_1", "chr_2"]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "change", ["run", "target", "category", "digest", "missing_digest"]
)
async def test_stored_request_requires_exact_attempt_target_and_reservation(change):
    runtime, _, _, _ = setup_runtime()
    row = {
        "id": "attempt",
        "run_id": runtime.context["run_id"],
        "target_id": "clip:director",
        "category": "agent",
        "request_digest": "a" * 64,
        "input_manifest": {"artifact_id": "immutable"},
    }
    request = {"request_digest": "a" * 64}
    if change == "run":
        row["run_id"] = "foreign"
    elif change in {"target", "category"}:
        row["target_id" if change == "target" else "category"] = "foreign"
    elif change == "digest":
        request["request_digest"] = "b" * 64
    else:
        row.pop("request_digest")
        request.pop("request_digest")
    runtime.client = SimpleNamespace(select_rows=AsyncMock(return_value=[row]))
    runtime.read = AsyncMock(return_value=request)
    with pytest.raises(DirectorInputError, match="Historical request"):
        await runtime._stored_request(
            "attempt", category="agent", target_id="clip:director"
        )


@pytest.mark.asyncio
async def test_reserved_historical_director_uses_recorded_input_not_new_projection(
    monkeypatch,
):
    from tests.test_ms_still_observer_capacity import lane_runtime
    from tests.test_ms_video_media import LIMITS, compiler_input

    prepared, _ = await compiler_input(monkeypatch)
    assert (
        "renderer_projection"
        not in json.loads(prepared.assembled.task_json)["EXECUTION"]
    )
    runtime = lane_runtime(prepared, LIMITS, stage="clips")
    runtime.context["revision_stamp"] = {"board_revision": "board-1"}
    runtime.board.director_moment_snapshot = AsyncMock(return_value={
        "revision_stamp": {"board_revision": "board-1"}, "finished": None, "moments": []
    })
    del runtime._restore_clip_director_input  # Use real runtime restoration.
    runtime.attempt_id = AsyncMock(return_value="director")
    runtime._attempt_exists = AsyncMock(return_value=True)
    runtime._attempt_is_reserved = AsyncMock(return_value=True)
    runtime._stored_request = AsyncMock(
        return_value={"input_reference": {"artifact_id": "old-input"}}
    )
    runtime.directors["clips"].restore_input = AsyncMock(return_value=prepared)
    monkeypatch.setattr(runtime_module, "preflight_video_renderer", lambda _: None)
    assert (await runtime.execute_lane("clips"))["status"] == "awaiting_provider"
    runtime._stored_request.assert_awaited_once_with(
        "director", category="agent", target_id="target-1:director"
    )
    runtime.directors["clips"].restore_input.assert_awaited_once_with(
        project_id=runtime.identity["project_id"],
        user_id=runtime.identity["user_id"],
        input_reference={"artifact_id": "old-input"},
    )
    runtime._prepare_target.assert_not_awaited()
    runtime.directors["clips"].reserve.assert_not_awaited()
    assert runtime.put.await_args.args[0] == prepared.record()


@pytest.mark.asyncio
@pytest.mark.parametrize("marker", [None, POLICY, {"projection": "unknown"}])
async def test_marker_is_in_immutable_prepared_input_and_cold_restore_never_adds_it(
    monkeypatch, marker
):
    from pipeline.directing.video_media import (
        prepare_video_director,
        restore_video_director,
    )
    from pipeline.production.artifacts import CloudArtifacts
    from tests.test_ms_video_media import LIMITS, setup

    db, cloud, _, _, _, _, options, put = await setup(monkeypatch)
    if marker is not None:
        options["task"]["EXECUTION"]["renderer_projection"] = marker
    if marker is not None and marker != POLICY:
        with pytest.raises(
            DirectorInputError, match="Unknown or modified renderer projection"
        ):
            await prepare_video_director(**options)
        return
    prepared = await prepare_video_director(**options)
    reference = (await put(prepared.record(), "manifest")).reference()
    restored = await restore_video_director(
        cloud=CloudArtifacts(db, namespace=cloud.namespace),
        project_id="test-project",
        user_id=db.user,
        input_reference=reference,
        limits=LIMITS,
    )
    assert restored.record() == prepared.record()
    assert (
        json.loads(restored.assembled.task_json)["EXECUTION"].get("renderer_projection")
        == marker
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("status", ["reserved", "submitted", "complete"])
async def test_existing_media_restores_exact_compiled2_instead_of_recompiling(
    monkeypatch, status
):
    from tests.test_ms_still_observer_capacity import lane_runtime
    from tests.test_ms_video_media import LIMITS, compiler_input

    prepared, decision = await compiler_input(monkeypatch)
    compiled = await video_compile.compile_video_direction(prepared, decision)
    original = canonical(compiled)
    runtime = lane_runtime(prepared, LIMITS, stage="clips")
    runtime.context["revision_stamp"] = {"board_revision": "board-1"}
    runtime.board.director_moment_snapshot = AsyncMock(return_value={
        "revision_stamp": {"board_revision": "board-1"}, "finished": None, "moments": []
    })
    runtime.attempt_id = AsyncMock(
        side_effect=lambda _target, purpose, _revision: purpose
    )
    runtime._attempt_exists = AsyncMock(return_value=True)
    runtime._attempt_is_reserved = AsyncMock(
        side_effect=lambda identity: identity == "render" and status == "reserved"
    )
    runtime._stored_request = AsyncMock(return_value=json.loads(original))
    runtime.config = {
        "videos": [{"request_profile_id": compiled["request_profile_id"], "tariff": {}}]
    }
    runtime.directors["clips"].execute.return_value = {
        "status": "direction_ready",
        "output_reference": {"artifact_id": "old-direction"},
    }
    runtime.read.side_effect = [{"clip_intents": [{"clip_id": "target-1"}]}, decision]
    runtime.renderers["clips"].execute.return_value = {
        "status": "awaiting_same_artifact"
    }
    runtime.project_dir = None
    compile_again = AsyncMock(
        side_effect=AssertionError("Purchased request must not be recompiled")
    )
    monkeypatch.setattr(runtime_module, "compile_video_direction", compile_again)
    assert (await runtime.execute_lane("clips"))["status"] == "awaiting_provider"
    runtime._stored_request.assert_awaited_once_with(
        "render", category="video", target_id="target-1"
    )
    assert canonical(runtime.put.await_args_list[1].args[0]) == original
    assert runtime.put.await_args_list[1].args[0]["format"] == "ms.compiled-video/2.0.0"
    compile_again.assert_not_awaited()
    runtime.renderers["clips"].reserve.assert_not_awaited()
    runtime.renderers["clips"].execute.assert_awaited_once()


@pytest.mark.asyncio
async def test_named_projection_keeps_verbatim_speech_speaker_clock_and_explicit_source_lock(
    monkeypatch,
):
    prepared, decision, task = await named_input(monkeypatch)
    task["STORY_SLICE"]["utterances"] = [
        {"utterance_id": "dlg_2", "text": "I will be here.", "speaker_id": "cast_ivo"}
    ]
    timing = [
        {
            "utterance_id": "dlg_2",
            "start_ms": 500,
            "end_ms": 1500,
            "delivery": "Quiet and certain.",
        }
    ]
    task["TARGET_CLIP"]["intent"]["base_design"]["dialogue_timing"] = timing
    decision["envelope"]["result"]["dialogue_timing"] = timing
    task["STORY_SLICE"]["authored_sources"].append(
        {
            "object_id": "cast_ivo",
            "fields": {"eye_color": "gray"},
            "locked": ["eye_color"],
            "body": "",
        }
    )
    compiled = await video_compile.compile_video_direction(
        replace_task(prepared, task), decision
    )
    body = json.loads(video_payload_input(compiled)["prompt"])
    assert body["dialogue_verbatim"] == [
        {**timing[0], "text": "I will be here.", "speaker_id": "cast_ivo"}
    ]
    assert {"source_id": "cast_ivo", "field": "eye_color", "value": "gray"} in body[
        "render_locks"
    ]
    assert (
        body["render_locks"]
        == compiled["renderer_projection"]["semantic_body"]["render_locks"]
    )
    assert (
        body["authored_intent"]
        == compiled["renderer_projection"]["semantic_body"]["authored_intent"]
    )


@pytest.mark.asyncio
async def test_named_projection_never_compresses_overlong_required_content(monkeypatch):
    prepared, decision, task = await named_input(monkeypatch)
    constraint = "Preserve this exact authored constraint. " * 150
    task["TARGET_CLIP"]["intent"]["constraints"].append(constraint)
    trial = replace_task(prepared, task)
    original = trial.record()
    with pytest.raises(VideoProfileError, match="no content was dropped"):
        await video_compile.compile_video_direction(trial, decision)
    assert trial.record() == original and constraint in trial.assembled.task_json
