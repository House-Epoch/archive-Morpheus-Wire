from __future__ import annotations

from uuid import uuid4

import pytest

from pipeline.checkpoint_publication import GATE_BY_PRODUCER, terminal_publication


OWNER_ID = "c4af912e-4f25-4c61-b798-c2c88acd7b54"
JOB_ID = "51bfce74-709d-4fdb-84a8-e96ec7b8c612"
FENCE_TOKEN = "09e00e2a-9b8a-4c5e-aa4b-82c8b3739db7"
COMMAND_ID = "2a8ba157-8df1-4432-95f6-904bc3fcc74e"
PROJECT_ID = "project_story_publication"
SHA256 = "a" * 64


def _job(job_key: str = "script_generation", **updates):
    job = {
        "id": JOB_ID,
        "job_key": job_key,
        "project_id": PROJECT_ID,
        "owner_user_id": OWNER_ID,
        "project_fence_token": FENCE_TOKEN,
        "project_fence_version": 12,
        "expected_authoring_revision": "source-rev-17",
        "payload": {"approval_authority": {"command_id": COMMAND_ID}},
    }
    job.update(updates)
    return job


def _receipt(job_key: str = "script_generation", **updates):
    receipt = {
        "operation": job_key,
        "projectId": PROJECT_ID,
        "ownerUserId": OWNER_ID,
        "inputAuthoringRevision": "source-rev-17",
        "outputAuthoringRevision": "compiled-rev-18",
        "artifacts": {
            "story/package.json": {
                "assetId": str(uuid4()),
                "sha256": SHA256,
                "bytes": 128,
                "bucket": "morpheuswire-projects",
                "objectPath": f"{OWNER_ID}/{PROJECT_ID}/story/package.json",
            },
        },
    }
    receipt.update(updates)
    return receipt


def _checker(**updates):
    return {"passed": True, "kind": "story_graph", "scope": "story", **updates}


def test_producer_job_key_selects_exact_gate_even_when_phase_numbers_overlap() -> None:
    assert GATE_BY_PRODUCER["script_generation"] == "script"
    assert GATE_BY_PRODUCER["frame_generation"] == "timeline"
    assert GATE_BY_PRODUCER["preproduction_build"] == "pre_assets"

    script = terminal_publication(_job("script_generation"), _receipt("script_generation"), _checker())
    frames = terminal_publication(_job("frame_generation"), _receipt("frame_generation"), _checker())

    assert script["p_gate"] == "script"
    assert frames["p_gate"] == "timeline"
    assert script["p_consumed_command_id"] == COMMAND_ID
    assert frames["p_consumed_command_id"] == COMMAND_ID


def test_valid_owned_publication_keeps_producer_receipt_and_fence_identity() -> None:
    receipt = _receipt()
    job = _job()

    envelope = terminal_publication(job, receipt, _checker())

    assert envelope == {
        "p_project_id": PROJECT_ID,
        "p_owner_user_id": OWNER_ID,
        "p_job_id": JOB_ID,
        "p_fence_token": FENCE_TOKEN,
        "p_fence_version": 12,
        "p_gate": "script",
        "p_input_revision": "source-rev-17",
        "p_output_revision": "compiled-rev-18",
        "p_artifacts": [{
            "logicalPath": "story/package.json",
            "assetId": receipt["artifacts"]["story/package.json"]["assetId"],
            "sha256": SHA256,
            "byteSize": 128,
            "bucket": "morpheuswire-projects",
            "objectPath": f"{OWNER_ID}/{PROJECT_ID}/story/package.json",
        }],
        "p_checker": {"passed": True, "kind": "story_graph", "scope": "story"},
        "p_consumed_command_id": COMMAND_ID,
    }


def test_equal_input_and_output_revision_is_valid_parked_stage_proof() -> None:
    job = _job("reference_build", expected_authoring_revision="same-rev")
    receipt = _receipt(
        "reference_build",
        inputAuthoringRevision="same-rev",
        outputAuthoringRevision="same-rev",
    )

    envelope = terminal_publication(job, receipt, _checker(scope="references"))

    assert envelope["p_gate"] == "references"
    assert envelope["p_input_revision"] == envelope["p_output_revision"] == "same-rev"


def test_zero_optional_entities_is_valid_when_semantic_checker_passes() -> None:
    checker = _checker(scope="story", optionalEntityCount=0, optionalPropCount=0)

    envelope = terminal_publication(_job(), _receipt(), checker)

    assert envelope["p_checker"]["passed"] is True
    assert envelope["p_checker"]["optionalEntityCount"] == 0
    assert envelope["p_checker"]["optionalPropCount"] == 0


def test_missing_authentic_receipt_is_not_reconstructed_from_job_or_files() -> None:
    job = _job(payload={
        "approval_authority": {"command_id": COMMAND_ID},
        "artifacts": ["story/package.json"],
    })

    with pytest.raises(ValueError, match="checkpoint_publication_operation_mismatch"):
        terminal_publication(job, {}, _checker())


@pytest.mark.parametrize(
    ("receipt_patch", "checker_patch", "error"),
    [
        ({"ownerUserId": "11111111-1111-4111-8111-111111111111"}, {}, "owner_or_project_mismatch"),
        ({"projectId": "other-project"}, {}, "owner_or_project_mismatch"),
        ({"operation": "frame_generation"}, {}, "operation_mismatch"),
        ({"inputAuthoringRevision": "different-source"}, {}, "input_revision_mismatch"),
        ({"inputAuthoringRevision": ""}, {}, "revisions_required"),
        ({"artifacts": {}}, {}, "artifacts_required"),
        ({}, {"passed": False}, "semantic_checker_required"),
        ({}, {"kind": "", "scope": ""}, "semantic_checker_required"),
    ],
)
def test_missing_or_stale_publication_authority_is_not_inferred_from_files(
    receipt_patch, checker_patch, error,
) -> None:
    with pytest.raises(ValueError, match=f"checkpoint_publication_{error}"):
        terminal_publication(_job(), _receipt(**receipt_patch), _checker(**checker_patch))


def test_missing_consumed_gate_command_fails_closed_except_initial_outline() -> None:
    missing_command = _job(payload={})
    with pytest.raises(ValueError, match="checkpoint_publication_consumed_approval_required"):
        terminal_publication(missing_command, _receipt(), _checker())

    launch_id = str(uuid4())
    outline_job = _job("atom_outline", payload={
        "storyatom_launch_intent_id": launch_id,
    })
    launch_intent = {
        "id": launch_id,
        "project_id": PROJECT_ID,
        "owner_user_id": OWNER_ID,
        "input_revision": "source-launch-revision",
    }
    outline = terminal_publication(
        outline_job,
        _receipt("atom_outline"),
        _checker(scope="outline"),
        launch_intent=launch_intent,
    )
    assert outline["p_gate"] == "skeleton"
    assert outline["p_consumed_command_id"] is None
    assert outline["p_input_revision"] == "source-launch-revision"


def test_initial_outline_requires_matching_owned_launch_intent() -> None:
    job = _job("atom_outline", payload={
        "storyatom_launch_intent_id": str(uuid4()),
    })
    with pytest.raises(ValueError, match="checkpoint_publication_launch_intent_required"):
        terminal_publication(job, _receipt("atom_outline"), _checker(scope="outline"))


def test_authorized_compiler_publication_may_advance_output_revision() -> None:
    job = _job(
        expected_authoring_revision="previous-rev",
        payload={
            "approval_authority": {"command_id": COMMAND_ID},
            "authoringRevisionTransition": {"from": "source-rev-17", "to": "compiled-rev-18"},
        },
    )
    receipt = _receipt(
        inputAuthoringRevision="source-rev-17",
        outputAuthoringRevision="compiled-rev-18",
    )

    envelope = terminal_publication(job, receipt, _checker())

    assert envelope["p_input_revision"] == "source-rev-17"
    assert envelope["p_output_revision"] == "compiled-rev-18"


@pytest.mark.parametrize(
    "path,artifact_patch",
    [
        ("../outside.json", {}),
        ("story/package.json", {"sha256": "not-a-digest"}),
        ("story/package.json", {"bytes": 0}),
        ("story/package.json", {"assetId": "not-a-uuid"}),
    ],
)
def test_invalid_artifact_identity_cannot_create_a_publication(path, artifact_patch) -> None:
    receipt = _receipt(artifacts={path: {
        "assetId": str(uuid4()), "sha256": SHA256, "bytes": 1,
        "bucket": "morpheuswire-projects", "objectPath": "owner/project/file",
        **artifact_patch,
    }})

    with pytest.raises((ValueError, TypeError)):
        terminal_publication(_job(), receipt, _checker())
