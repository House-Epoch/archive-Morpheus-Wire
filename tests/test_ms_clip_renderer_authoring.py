"""Complete owner inputs and frozen prospective renderer budgets; no spend."""

import json
from copy import deepcopy
from unittest.mock import AsyncMock

import pytest

from pipeline.directing import intent_authoring as owner
from pipeline.directing.prompts import DirectorInputError
from pipeline.directing.renderer_projection import POLICY, clip_authoring_constraints
from pipeline.directing.video_compile import _json, renderer_envelope_floor
from pipeline.production.artifacts import CloudArtifacts
from pipeline.production.board import canonical
from tests.test_ms_director_media import fixture
from tests.test_ms_executor_config import config_fixture
from tests.test_ms_story_owner import LIMITS, inputs


@pytest.mark.asyncio
@pytest.mark.parametrize("phase", ["clip_planning", "clip_performance"])
@pytest.mark.parametrize("new", [False, True])
async def test_new_clip_owner_has_bound_profiles_look_headroom_and_historical_owner_is_unchanged(
    monkeypatch, phase, new
):
    db, cloud, runtime, _ = await inputs(monkeypatch)
    config = config_fixture()
    executor = (
        await cloud.put(
            project_id="test-project",
            user_id=db.user,
            role="manifest",
            media_type="application/json",
            content=canonical(config),
        )
    ).reference()
    runtime.update(
        phase=phase,
        budget_plan=fixture("budget"),
        coverage_plan={"required_chronology": ["chr_1", "chr_2"]},
        look_snapshots={"scene_01": fixture("look-snapshot")},
    )
    if new:
        runtime["renderer_authoring_constraints"] = clip_authoring_constraints(
            config, executor, runtime
        )

    async def sdk(request):
        assert request["operation"] == "prepare_clip_authoring"
        return {
            "ok": True,
            "result": {
                "request_id": "clip-owner",
                "instruction": "Preserve all story content.",
                "response_schema": {"type": "object"},
                "task": {
                    "runtime_context": request["context"]["runtime_context"],
                    "context_manifest": {"revision": fixture("context")["revision"]},
                },
            },
        }

    monkeypatch.setattr(owner, "contract_call", AsyncMock(side_effect=sdk))
    prepared = await owner.prepare_story_owner(
        cloud=cloud,
        project_id="test-project",
        user_id=db.user,
        runtime_context=runtime,
        limits=LIMITS,
    )
    reference = (
        await cloud.put(
            project_id="test-project",
            user_id=db.user,
            role="manifest",
            media_type="application/json",
            content=canonical(prepared.record()),
        )
    ).reference()
    recovered = await owner.restore_story_owner(
        cloud=CloudArtifacts(db, namespace=cloud.namespace),
        project_id="test-project",
        user_id=db.user,
        input_reference=reference,
        limits=LIMITS,
    )
    assert recovered.record() == prepared.record()
    actual = json.loads(prepared.assembled.task_json)["OWNER_REQUEST"]["task"][
        "runtime_context"
    ]
    assert actual["coverage_plan"] == runtime["coverage_plan"]
    assert actual["look_snapshots"] == runtime["look_snapshots"]
    if not new:
        assert "renderer_authoring_constraints" not in actual
        assert (
            prepared.assembled.instruction
            == 'Preserve all story content.\n\n{"type":"object"}'
        )
    else:
        evidence = actual["renderer_authoring_constraints"]
        assert evidence["renderer_projection"] == POLICY
        bound = evidence["scene_bounds"][0]
        floor = len(
            _json(
                renderer_envelope_floor(runtime["look_snapshots"]["scene_01"]["values"])
            )
        )
        assert bound["minimum_envelope_characters"] == floor
        assert (
            bound["remaining_characters_upper_bounds"][0]["remaining"] == 4096 - floor
        )
        assert evidence["frame_bindings_and_clip_content_excluded_from_bound"]
        assert (
            "never omit facts, truncate source text, alter dialogue timing or invent permissions to fit"
            in prepared.assembled.instruction
        )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "change", ["look", "coverage", "profile", "remaining", "projection"]
)
async def test_owner_cannot_receive_modified_capacity_evidence(monkeypatch, change):
    db, cloud, runtime, _ = await inputs(monkeypatch)
    config = config_fixture()
    executor = (
        await cloud.put(
            project_id="test-project",
            user_id=db.user,
            role="manifest",
            media_type="application/json",
            content=canonical(config),
        )
    ).reference()
    runtime.update(
        phase="clip_planning",
        budget_plan=fixture("budget"),
        coverage_plan={"complete": True},
        look_snapshots={"scene_01": fixture("look-snapshot")},
    )
    evidence = clip_authoring_constraints(config, executor, runtime)
    runtime["renderer_authoring_constraints"] = deepcopy(evidence)
    if change == "look":
        runtime["look_snapshots"]["scene_01"]["values"]["lighting_grammar"] = [
            "Changed."
        ]
    elif change == "coverage":
        runtime["coverage_plan"]["complete"] = False
    elif change == "profile":
        runtime["renderer_authoring_constraints"]["profile_constraints"]["profiles"][0][
            "maximum_characters"
        ] = 9000
    elif change == "remaining":
        runtime["renderer_authoring_constraints"]["scene_bounds"][0][
            "remaining_characters_upper_bounds"
        ][0]["remaining"] = 9000
    else:
        runtime["renderer_authoring_constraints"]["renderer_projection"][
            "projection"
        ] = "unverified"
    monkeypatch.setattr(
        owner,
        "contract_call",
        AsyncMock(
            return_value={
                "ok": True,
                "result": {
                    "request_id": "test",
                    "instruction": "Exact",
                    "response_schema": {},
                    "task": {"context_manifest": {}},
                },
            }
        ),
    )
    with pytest.raises(
        DirectorInputError, match="constraints differ from the exact frozen input"
    ):
        await owner.prepare_story_owner(
            cloud=cloud,
            project_id="test-project",
            user_id=db.user,
            runtime_context=runtime,
            limits=LIMITS,
        )
