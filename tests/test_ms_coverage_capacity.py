"""Whole-plan bounds against a read-only real owner result; no provider calls."""

import json
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from pipeline.directing.coverage_capacity import (
    CHRONICLE_ATTACH,
    LINEAR_ATTACH,
    ROLLING_SCENE_ATTACH,
    catalog_selections,
    coverage_attach_format,
    check_runtime_coverage_capacity,
    coverage_capacity,
    coverage_constraints,
    validate_optional_reference_revision,
)
from pipeline.directing.prompts import DirectorInputError
from pipeline.directing.runtime import DirectorRuntime
from pipeline.production.board import digest
from pipeline.storyatom.contracts import contract_call


def captured():
    return json.loads(
        (
            Path(__file__).parent / "fixtures/ms_coverage/brass_key_capacity.json"
        ).read_text(encoding="utf-8")
    )


def constraints(value, maximum=14):
    return coverage_constraints(
        config={"limits": {"images": {"max_images": maximum}}},
        executor_reference=value["context"]["refs"]["executor_config"],
        catalog=value["catalog"],
        catalog_reference=value["catalog_reference"],
        plan=value["budget_plan"],
    )


def test_automatic_rolling_capacity_counts_all_originals_board_and_independent_retake():
    value = captured()
    frozen = constraints(value, 32)
    before = deepcopy(frozen)
    rolling = coverage_constraints(config={'limits': {'images': {'max_images': 32}}},
        executor_reference=value['context']['refs']['executor_config'], catalog=value['catalog'],
        catalog_reference=value['catalog_reference'], plan=value['budget_plan'], attach_format=ROLLING_SCENE_ATTACH)
    assert rolling['format'] == 'ms.coverage_observer_constraints/v2'
    report = coverage_capacity(value['coverage'], value['catalog'], rolling)
    assert [row['accepted_original_images'] for row in report['frames']] == [0,1,2,3,4,5]
    assert [row['rolling_analysis_board_images'] for row in report['frames']] == [0,1,1,1,1,1]
    assert [row['repair_observation_images'] for row in report['frames']] == [13,13,14,15,13,21]
    assert not report['blocked']
    assert frozen == before and frozen['format'] == 'ms.coverage_observer_constraints/v1'
    assert coverage_capacity(value['coverage'], value['catalog'], frozen)['frames'][-1]['repair_observation_images'] == 16
    assert coverage_constraints(
        config={"limits": {"images": {"max_images": 32}}},
        executor_reference=value["context"]["refs"]["executor_config"],
        catalog=value["catalog"],
        catalog_reference=value["catalog_reference"],
        plan={**value["budget_plan"], "repair_hold_micro_usd": 0, "per_image_attempt_cap": 1},
    )["latest_rejected_still_when_retakes_authorized"] == 1
    rolling['maximum_images'] = 20
    assert coverage_capacity(value['coverage'], value['catalog'], rolling)['blocked']


def test_rolling_context_keeps_cross_scene_immediate_predecessor_in_addition_to_current_scene_history():
    value = captured()
    coverage = deepcopy(value['coverage'])
    # Re-enter the first scene after an intervening scene: both old scene
    # originals and the immediate global predecessor remain relevant.
    coverage['frame_intents'][2]['scene_id'] = 'scene_other'
    rolling = coverage_constraints(config={'limits': {'images': {'max_images': 32}}},
        executor_reference=value['context']['refs']['executor_config'], catalog=value['catalog'],
        catalog_reference=value['catalog_reference'], plan=value['budget_plan'], attach_format=ROLLING_SCENE_ATTACH)
    rows = coverage_capacity(coverage, value['catalog'], rolling)['frames']
    assert (rows[2]['accepted_original_images'], rows[2]['rolling_analysis_board_images']) == (1,0)
    assert (rows[3]['accepted_original_images'], rows[3]['rolling_analysis_board_images']) == (3,1)


@pytest.mark.asyncio
async def test_real_six_frame_eleven_moment_plan_retains_complete_canonical_coverage():
    value = captured()
    before = deepcopy(value)
    await contract_call(
        {"operation": "validate", "type": "CoveragePlan", "value": value["coverage"]}
    )
    await contract_call(
        {"operation": "validate", "type": "EntityCatalog", "value": value["catalog"]}
    )
    result = coverage_capacity(value["coverage"], value["catalog"], constraints(value))
    assert [len(row["catalog_artifacts"]) for row in result["frames"]] == [
        11,
        9,
        9,
        9,
        6,
        13,
    ]
    assert [len(row["required_catalog_artifacts"]) for row in result["frames"]] == [
        5,
        4,
        4,
        4,
        3,
        6,
    ]
    assert [row["initial_observation_images"] for row in result["frames"]] == [
        12,
        11,
        11,
        11,
        8,
        15,
    ]
    assert [row["repair_observation_images"] for row in result["frames"]] == [
        13,
        12,
        12,
        12,
        9,
        16,
    ]
    assert (
        len(result["issues"]) == 1
        and result["issues"][0]["frame_id"] == "frame_scene_0001_0006"
    )
    assert len(value["source_context"]["complete_chronology_ids"]) == 11
    assert not value["coverage"]["unmet_required_chr_ids"]
    assert value == before
    assert not coverage_capacity(
        value["coverage"], value["catalog"], constraints(value, 32)
    )["blocked"]


def test_catalog_union_matches_runtime_and_never_merges_changed_identity():
    value = captured()
    target = value["coverage"]["frame_intents"][-1]
    selections = catalog_selections(value["catalog"], target)
    assert len(selections) == 13
    changed = deepcopy(value["catalog"])
    eligible = set(target["eligible_variant_ids"])
    variant = next(
        v
        for e in changed["entries"]
        for v in e["variants"]
        if v["variant_id"] in eligible and v["assets"]
    )
    duplicate = deepcopy(variant["assets"][0])
    variant["assets"].append(duplicate)
    assert len(catalog_selections(changed, target)) == 13
    duplicate["artifact"]["sha256"] = "f" * 64
    with pytest.raises(DirectorInputError, match="different bytes"):
        catalog_selections(changed, target)


def test_retake_headroom_is_reserved_for_canonical_retry_not_repair_allotment():
    value = captured()
    last = value["coverage"]["frame_intents"][-1]
    optional = [
        item
        for item in last["eligible_variant_ids"]
        if item not in last["required_variant_ids"]
    ]
    # Explicit test-owner narrowing; no production reference is changed.
    for item in optional:
        last["eligible_variant_ids"].remove(item)
        evidence = coverage_capacity(
            value["coverage"], value["catalog"], constraints(value)
        )
        if evidence["frames"][-1]["initial_observation_images"] == 14:
            break
    assert evidence["frames"][-1]["initial_fits"]
    assert not evidence["frames"][-1]["repair_fits"]
    assert coverage_capacity(
        value["coverage"], value["catalog"], constraints(value)
    )["blocked"]
    assert not coverage_capacity(
        value["coverage"], value["catalog"], constraints(value, 16)
    )["blocked"]


@pytest.mark.parametrize(
    "mutation", ["required", "order", "fact", "moment", "parent", "no_change"]
)
def test_optional_revision_is_exact_and_cannot_rewrite_story_or_required_refs(mutation):
    value = captured()
    old = value["coverage"]
    revised = deepcopy(old)
    revised.update(
        coverage_revision="coverage-repair-1", parent_revision=old["coverage_revision"]
    )
    frame = revised["frame_intents"][-1]
    frame["eligible_variant_ids"] = list(frame["required_variant_ids"])
    # Restore original relative ordering in this explicitly narrowed test output.
    frame["eligible_variant_ids"] = [
        item
        for item in old["frame_intents"][-1]["eligible_variant_ids"]
        if item in frame["eligible_variant_ids"]
    ]
    validate_optional_reference_revision(old, revised, revision="coverage-repair-1")
    if mutation == "required":
        frame["eligible_variant_ids"].pop()
    elif mutation == "order":
        frame["eligible_variant_ids"].reverse()
    elif mutation == "fact":
        frame["narrative_purpose"] = "Changed purpose"
    elif mutation == "moment":
        revised["moment_accounts"] = revised["moment_accounts"][:-1]
    elif mutation == "parent":
        revised["parent_revision"] = "other"
    else:
        frame["eligible_variant_ids"] = old["frame_intents"][-1]["eligible_variant_ids"]
    with pytest.raises(DirectorInputError):
        validate_optional_reference_revision(old, revised, revision="coverage-repair-1")


@pytest.mark.asyncio
async def test_first_lane_refuses_later_impossible_frame_before_registration_or_paid_work():
    value = captured()
    config = {"limits": {"images": {"max_images": 14}}}
    reads = {
        value["catalog_reference"]["artifact_id"]: value["catalog"],
        value["coverage_reference"]["artifact_id"]: value["coverage"],
        value["context"]["refs"]["executor_config"]["artifact_id"]: config,
    }
    runtime = SimpleNamespace(
        identity={},
        fence={},
        context={**value["context"], "plan": value["budget_plan"]},
        board=SimpleNamespace(
            snapshot=AsyncMock(side_effect=[
                {"lane": None, "revision_stamp": value["context"]["revision_stamp"]},
                {"lane": {"review_policy": "automatic_clear"}, "revision_stamp": value["context"]["revision_stamp"], "slots": []},
            ]),
            register=AsyncMock()
        ),
        read=AsyncMock(
            side_effect=lambda reference, role: deepcopy(
                reads[reference["artifact_id"]]
            )
        ),
    )
    await check_runtime_coverage_capacity(runtime)
    runtime.board.register.assert_not_awaited()
    assert {
        call.args[0]["artifact_id"] for call in runtime.read.await_args_list
    } == set(reads)
    # A different exact configuration may raise only this local resource bound.
    reads[value["context"]["refs"]["executor_config"]["artifact_id"]] = {
        "limits": {"images": {"max_images": 32}}
    }
    await check_runtime_coverage_capacity(runtime)


def test_constraint_hash_and_unknown_canonical_variant_fail_closed():
    value = captured()
    frozen = constraints(value)
    assert frozen["catalog_sha256"] == digest(value["catalog"])
    modified = deepcopy(value["catalog"])
    modified["entries"].pop()
    with pytest.raises(DirectorInputError, match="exact frozen catalog"):
        coverage_capacity(value["coverage"], modified, frozen)
    value["coverage"]["frame_intents"][0]["eligible_variant_ids"].append("var_unknown")
    with pytest.raises(DirectorInputError, match="canonical variants"):
        coverage_capacity(value["coverage"], value["catalog"], frozen)


@pytest.mark.asyncio
async def test_new_owner_constraints_restore_exact_cloud_bytes_and_reject_limit_tampering(
    monkeypatch,
):
    from pipeline.directing.intent_authoring import (
        prepare_story_owner,
        restore_story_owner,
    )
    from pipeline.directing.media import DirectorMediaLimits
    from pipeline.production.board import canonical
    from tests.test_ms_story_owner import inputs

    db, cloud, runtime, _sdk = await inputs(monkeypatch)
    value = captured()
    config = {"limits": {"images": {"max_images": 14}}}

    async def put(data, role):
        return (
            await cloud.put(
                project_id="test-project",
                user_id=db.user,
                role=role,
                media_type="application/json",
                content=canonical(data),
            )
        ).reference()

    config_ref, catalog_ref = (
        await put(config, "manifest"),
        await put(value["catalog"], "catalog"),
    )
    runtime.update(
        phase="coverage", catalog=value["catalog"], budget_plan=value["budget_plan"]
    )
    runtime["coverage_observer_constraints"] = coverage_constraints(
        config=config,
        executor_reference=config_ref,
        catalog=value["catalog"],
        catalog_reference=catalog_ref,
        plan=value["budget_plan"],
    )
    limits = DirectorMediaLimits(14, 1_000_000, 4_000_000, 1_000_000)
    prepared = await prepare_story_owner(
        cloud=cloud,
        project_id="test-project",
        user_id=db.user,
        runtime_context=runtime,
        limits=limits,
    )
    reference = await put(prepared.record(), "manifest")
    # Discard the prepared object; a replacement worker rebuilds solely from
    # exact cloud manifests. This SDK double tests transport, not authorship.
    expected = prepared.record()
    del prepared
    restored = await restore_story_owner(
        cloud=cloud,
        project_id="test-project",
        user_id=db.user,
        input_reference=reference,
        limits=limits,
    )
    assert restored.record() == expected
    assert "authorized rejected-take image slots" in restored.assembled.instruction
    runtime["coverage_observer_constraints"]["maximum_images"] = 100
    with pytest.raises(DirectorInputError, match="exact frozen input evidence"):
        await prepare_story_owner(
            cloud=cloud,
            project_id="test-project",
            user_id=db.user,
            runtime_context=runtime,
            limits=limits,
        )


@pytest.mark.asyncio
async def test_publication_and_ready_dispatch_use_same_complete_cloud_plan_bound():
    from pipeline.production.runs import ProductionRunError, ProductionRuns

    value = captured()
    config = {
        "format": "ms.executor_config/v1",
        "limits": {"images": {"max_images": 14}},
    }
    refs = {
        key: value["context"]["refs"][key]
        for key in ("coverage", "catalog", "executor_config")
    }
    payloads = {
        refs["coverage"]["artifact_id"]: value["coverage"],
        refs["catalog"]["artifact_id"]: value["catalog"],
        refs["executor_config"]["artifact_id"]: config,
    }
    db = SimpleNamespace(enabled=True, select_rows=AsyncMock(return_value=[]))
    runs = ProductionRuns(db)
    runs._json = AsyncMock(
        side_effect=lambda project, user, reference, role, *args: deepcopy(
            payloads[reference["artifact_id"]]
        )
    )
    row = {
        "run_id": value["context"]["run_id"],
        "context": {**value["context"], "refs": refs},
        "context_reference": {"artifact_id": "exact-context"},
        "version": 5,
        "status": "ready",
    }
    runs.get = AsyncMock(return_value=row)
    runs.budget.snapshot = AsyncMock(return_value={"plan": value["budget_plan"]})
    args = {
        "project_id": value["catalog"]["project_id"],
        "user_id": "owner",
        "run_id": row["run_id"],
        "job_key": "frame_generation",
        "authoring_revision": row["context"]["authoring_revision"],
    }
    missing = await runs.validate_refs(
        project_id=args["project_id"],
        user_id=args["user_id"],
        revision_stamp=value["context"]["revision_stamp"],
        refs=refs,
        budget_plan=value["budget_plan"],
    )
    assert not any(item.startswith("coverage.observer_capacity:") for item in missing)
    assert all(
        call.args[0]
        in {"morpheuswire_pipeline_jobs", "morpheuswire_production_frame_lanes"}
        for call in db.select_rows.await_args_list
    )
    config["limits"]["images"]["max_images"] = 32
    assert (await runs.validate_dispatch(**args))["operation"] == "frames"


def test_chronicle_attach_charges_one_predecessor_and_one_board_not_scene_length():
    """Post-#816 the Chronicle attaches one predecessor + one board, whatever the scene length."""
    value = captured()
    chronicle = coverage_constraints(config={'limits': {'images': {'max_images': 32}}},
        executor_reference=value['context']['refs']['executor_config'], catalog=value['catalog'],
        catalog_reference=value['catalog_reference'], plan=value['budget_plan'],
        attach_format=CHRONICLE_ATTACH)
    assert chronicle['format'] == 'ms.coverage_observer_constraints/v3'
    assert 'rolling_scene_history' not in chronicle
    rolling = coverage_constraints(config={'limits': {'images': {'max_images': 32}}},
        executor_reference=value['context']['refs']['executor_config'], catalog=value['catalog'],
        catalog_reference=value['catalog_reference'], plan=value['budget_plan'],
        attach_format=ROLLING_SCENE_ATTACH)
    report = coverage_capacity(value['coverage'], value['catalog'], chronicle)
    # PDF page streams do not charge one image per original still.
    assert [row['accepted_original_images'] for row in report['frames']] == [0, 0, 0, 0, 0, 0]
    assert [row['rolling_analysis_board_images'] for row in report['frames']] == [0, 0, 0, 0, 0, 0]
    assert report['frames'][0]['repair_observation_images'] <= report['frames'][-1]['repair_observation_images']
    linear = coverage_capacity(value['coverage'], value['catalog'], constraints(value, 32))
    assert all(
        chronicle_row['repair_observation_images'] <= linear_row['repair_observation_images']
        for chronicle_row, linear_row in zip(report['frames'], linear['frames']))
    assert all(
        chronicle_row['repair_observation_images'] <= rolling_row['repair_observation_images']
        for chronicle_row, rolling_row in zip(
            report['frames'], coverage_capacity(value['coverage'], value['catalog'], rolling)['frames']))


def test_long_single_scene_coverage_registers_under_chronicle_but_not_pre_816_arithmetic():
    value = captured()
    coverage = deepcopy(value['coverage'])
    # One long scene: repeat the cheapest authored frame until the pre-#816
    # rolling charge alone exceeds the frozen executor limit.
    cheapest = min(coverage['frame_intents'], key=lambda item: len(item['eligible_variant_ids']))
    long_scene = []
    for index in range(12):
        frame = deepcopy(cheapest)
        frame['frame_id'] = f'frame_long_{index:04d}'
        frame['scene_id'] = cheapest['scene_id']
        long_scene.append(frame)
    coverage['frame_intents'] = long_scene
    limit = {'limits': {'images': {'max_images': 14}}}
    common = dict(executor_reference=value['context']['refs']['executor_config'], catalog=value['catalog'],
        catalog_reference=value['catalog_reference'], plan=value['budget_plan'])
    rolling = coverage_capacity(coverage, value['catalog'],
        coverage_constraints(config=limit, attach_format=ROLLING_SCENE_ATTACH, **common))
    chronicle = coverage_capacity(coverage, value['catalog'],
        coverage_constraints(config=limit, attach_format=CHRONICLE_ATTACH, **common))
    assert rolling['blocked'] and rolling['issues'][0]['code'] == 'COVERAGE_OBSERVER_CAPACITY'
    assert not chronicle['blocked'] and not chronicle['issues']
    charges = [row['repair_observation_images'] for row in chronicle['frames']]
    assert max(charges) - min(charges) <= 2
    assert max(charges) < rolling['frames'][-1]['repair_observation_images']


def test_attach_format_follows_the_regime_the_frames_lane_actually_performs():
    assert coverage_attach_format({}) == CHRONICLE_ATTACH
    assert coverage_attach_format({'review_policy': 'human_every_frame'}) == CHRONICLE_ATTACH
    assert coverage_attach_format({'review_policy': 'automatic_clear'}) == CHRONICLE_ATTACH
    assert coverage_attach_format({
        'review_policy': 'automatic_clear',
        'director_contract_version': 'storyatom.director_semantics/v2'}) == CHRONICLE_ATTACH
    # A Chronicle run without automatic_clear still builds the rolling board.
    assert coverage_attach_format({
        'director_contract_version': 'storyatom.director_semantics/v2'}) == CHRONICLE_ATTACH


def test_unknown_or_tampered_attach_contract_fails_closed():
    value = captured()
    with pytest.raises(DirectorInputError, match='explicit known attach format'):
        coverage_constraints(config={'limits': {'images': {'max_images': 14}}},
            executor_reference=value['context']['refs']['executor_config'], catalog=value['catalog'],
            catalog_reference=value['catalog_reference'], plan=value['budget_plan'],
            attach_format='ms.coverage_observer_constraints/v9')
    chronicle = coverage_constraints(config={'limits': {'images': {'max_images': 32}}},
        executor_reference=value['context']['refs']['executor_config'], catalog=value['catalog'],
        catalog_reference=value['catalog_reference'], plan=value['budget_plan'],
        attach_format=CHRONICLE_ATTACH)
    chronicle['chronicle_lineage']['analysis_board_when_lineage_nonempty'] = 0
    with pytest.raises(DirectorInputError, match='Chronicle lineage capacity contract'):
        coverage_capacity(value['coverage'], value['catalog'], chronicle)
    del chronicle['chronicle_lineage']
    with pytest.raises(DirectorInputError, match='Chronicle lineage capacity contract'):
        coverage_capacity(value['coverage'], value['catalog'], chronicle)


@pytest.mark.asyncio
async def test_chronicle_run_preflights_with_chronicle_arithmetic():
    from pipeline.directing.coverage_capacity import frozen_coverage_capacity

    value = captured()
    config = {'limits': {'images': {'max_images': 14}}}
    reads = {
        value['catalog_reference']['artifact_id']: value['catalog'],
        value['coverage_reference']['artifact_id']: value['coverage'],
        value['context']['refs']['executor_config']['artifact_id']: config,
    }

    async def read(reference, role):
        return deepcopy(reads[reference['artifact_id']])

    context = {**value['context'], 'plan': value['budget_plan'],
               'review_policy': 'automatic_clear',
               'director_contract_version': 'storyatom.director_semantics/v2'}
    evidence = await frozen_coverage_capacity(read, context)
    assert evidence['constraints']['format'] == CHRONICLE_ATTACH
    sequential = await frozen_coverage_capacity(
        read, {key: item for key, item in context.items() if key != 'director_contract_version'})
    assert sequential['constraints']['format'] == CHRONICLE_ATTACH
    assert sequential['frames'][1]['repair_observation_images'] == evidence['frames'][1]['repair_observation_images']


def test_catalog_survey_capacity_counts_all_plates_even_for_narrow_shot():
    value = captured()
    coverage = deepcopy(value['coverage'])
    first = coverage['frame_intents'][0]
    first['required_variant_ids'] = []
    first['eligible_variant_ids'] = []
    frozen = coverage_constraints(config={'limits': {'images': {'max_images': 32}}},
        executor_reference=value['context']['refs']['executor_config'], catalog=value['catalog'],
        catalog_reference=value['catalog_reference'], plan=value['budget_plan'], attach_format=CHRONICLE_ATTACH)
    report = coverage_capacity(coverage, value['catalog'], frozen)
    ids = {asset['artifact']['artifact_id'] for entry in value['catalog']['entries']
        for variant in entry['variants'] for asset in variant['assets']}
    from pipeline.export_archives import STORYBOARD_PANELS_PER_PAGE
    expected_pages = (len(ids) + STORYBOARD_PANELS_PER_PAGE - 1) // STORYBOARD_PANELS_PER_PAGE
    assert report['frames'][0]['initial_observation_images'] == expected_pages + 1
    assert report['frames'][0]['catalog_artifacts'] == []
