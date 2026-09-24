import asyncio
import io
import json
import logging
import sys
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import httpx
import pytest

from core.logging import StructuredFormatter
from core.production_outcomes import exception_fields, worker_outcome
from persistence.client import SupabaseRequestError

SECRET = "PRIVATE_SOURCE_CREDENTIAL_123456"
RUN = str(uuid4())
DIAGNOSTIC = str(uuid4())
BINDING = {"run_id": RUN, "operation": "frames"}


def terminal(status="needs_input"):
    return {
        "format": "ms.director_runtime_result/v1",
        "run_id": RUN,
        "stage": "frames",
        "status": status,
        "completed": 0,
        "total": 1,
        "diagnostic_reference": {
            "artifact_id": DIAGNOSTIC,
            "durable_uri": "supabase://private/" + SECRET,
            "sha256": SECRET,
        },
        "message": SECRET,
        "error_code": SECRET,
        "error_type": SECRET,
        "extra": {"api_key": SECRET},
    }


def sql_error(message, code="P0001"):
    exc = SupabaseRequestError(SECRET, status_code=400, database_code=code)
    response = httpx.Response(
        400,
        request=httpx.Request("POST", "https://private.invalid/" + SECRET),
        json={"code": code, "message": message, "details": SECRET, "hint": SECRET},
    )
    exc.__cause__ = httpx.HTTPStatusError(
        SECRET, request=response.request, response=response
    )
    return exc


@pytest.mark.parametrize(
    "message,expected",
    [
        (
            "production_media_original_usage_interval_not_unique",
            "production_media_original_usage_interval_not_unique",
        ),
        (
            "production_media_usage_attribution_required",
            "production_media_usage_attribution_required",
        ),
        ("production_run_purpose_limit", "production_run_purpose_limit"),
        (
            "production_media_usage_attribution_required_" + SECRET,
            "cloud_state_operation_failed",
        ),
        (SECRET, "cloud_state_operation_failed"),
        (["P0001", SECRET], "cloud_state_operation_failed"),
    ],
)
def test_sql_application_codes_are_exact_allowlist_not_identifier_or_prefix_matching(
    message, expected
):
    fields = exception_fields(sql_error(message))
    assert fields["error_code"] == expected and fields["database_code"] == "P0001"
    assert SECRET not in json.dumps(fields)


@pytest.mark.parametrize("state", ["55P03", "40001", "42703", "42883", "42P01", "ABCDE", SECRET, ["P0001"]])
def test_only_known_sqlstate_reaches_the_diagnostic(state):
    fields = exception_fields(sql_error(SECRET, state))
    assert fields["database_code"] == (state if state in ["55P03", "40001", "42703", "42883", "42P01"] else None)
    assert fields["error_code"] == (
        "cloud_transaction_retry"
        if state in ["55P03", "40001"]
        else "cloud_state_operation_failed"
    )
    assert SECRET not in json.dumps(fields)


@pytest.mark.parametrize('state', ['42703', '42883', '42P01'])
def test_schema_contract_failure_message_is_actionable_without_private_sql(state):
    from pipeline.directing.runtime import _cloud_failure_message
    message = _cloud_failure_message(sql_error(SECRET, state))
    assert 'align the deployed migration' in message
    assert SECRET not in message


@pytest.mark.parametrize("state", ["23505", SECRET])
def test_application_message_requires_the_exact_postgrest_application_sqlstate(state):
    fields = exception_fields(sql_error("production_run_purpose_limit", state))
    assert fields["error_code"] == "cloud_state_operation_failed"
    assert fields["outcome_class"] == "fault"


@pytest.mark.parametrize(
    "status,expected",
    [
        ("complete", "complete"),
        ("awaiting_provider", "controlled_pending"),
        ("needs_input", "needs_input"),
    ],
)
def test_controlled_outcomes_keep_their_distinct_status_without_private_fields(
    status, expected
):
    result = worker_outcome(BINDING, terminal(status), verified=True)
    assert result["status"] == status and result["outcome_class"] == expected
    assert result["run_id"] == RUN and result["diagnostic_artifact_id"] == DIAGNOSTIC
    assert SECRET not in json.dumps(result)
    assert all(value is None or isinstance(value, str) for value in result.values())


def test_exact_failed_recovery_has_fault_code_and_location_while_provider_wait_is_controlled():
    private = {
        "format": "ms.paid_recovery/v1",
        "run_id": RUN,
        "results": [
            {
                "result": {
                    "status": "awaiting_reconciliation",
                    "reason": "SupabaseRequestError",
                    **exception_fields(
                        sql_error("production_media_original_usage_interval_not_unique")
                    ),
                    "private": SECRET,
                }
            }
        ],
    }
    result = worker_outcome(BINDING, terminal(), diagnostic=private, verified=True)
    assert result["status"] == "needs_input" and result["outcome_class"] == "fault"
    assert result["error_code"] == "production_media_original_usage_interval_not_unique"
    assert result["database_code"] == "P0001" and result["location"] == "paid_recovery"
    private["results"][0]["result"] = {
        "status": "awaiting_same_response",
        "reason": SECRET,
    }
    waiting = worker_outcome(
        BINDING, terminal("awaiting_provider"), diagnostic=private, verified=True
    )
    assert (
        waiting["outcome_class"] == "controlled_pending"
        and waiting["error_code"] == "provider_response_pending"
    )
    assert SECRET not in json.dumps([result, waiting])


@pytest.mark.parametrize('status,reason', [
    ('replacement_required', 'provider_response_unavailable'),
    ('operator_reconciliation', 'provider_recovery_window_exhausted'),
])
def test_unavailable_paid_response_is_classified_without_leaking_provider_body(status, reason):
    diagnostic = {'format': 'ms.paid_recovery/v1', 'run_id': RUN, 'results': [{
        'result': {'status': status, 'reason': reason, 'private': SECRET}}]}
    outcome = worker_outcome(BINDING, terminal(), diagnostic=diagnostic, verified=True)
    assert outcome['error_code'] == reason
    assert outcome['outcome_class'] == 'needs_input' and outcome['location'] == 'paid_recovery'
    assert SECRET not in json.dumps(outcome)


@pytest.mark.parametrize("rows", [None, [None], {"secret": SECRET}])
def test_malformed_owned_recovery_diagnostic_does_not_become_controlled_pending(rows):
    result = worker_outcome(
        BINDING,
        terminal("awaiting_provider"),
        diagnostic={"format": "ms.paid_recovery/v1", "run_id": RUN, "results": rows},
        verified=True,
    )
    assert result["outcome_class"] == "fault"
    assert result["error_code"] == "paid_recovery_failed"
    assert SECRET not in json.dumps(result)


@pytest.mark.parametrize(
    "reason,kind,code",
    [
        (
            "submission_already_started",
            "controlled_pending",
            "provider_submission_pending",
        ),
        (
            "operator_reconciliation",
            "needs_input",
            "paid_request_reconciliation_required",
        ),
        (SECRET, "needs_input", "paid_request_reconciliation_required"),
    ],
)
def test_exact_owned_pending_target_uses_only_fixed_paid_statuses(reason, kind, code):
    value = {**terminal(), "target_id": "frame_one"}
    private = {
        "format": "ms.director_pending/v1",
        "target_id": "frame_one",
        "reason": reason,
        "provider_reason": SECRET,
    }
    result = worker_outcome(BINDING, value, diagnostic=private, verified=True)
    assert (result["outcome_class"], result["error_code"]) == (kind, code)
    assert result["location"] == "paid_request"
    assert SECRET not in json.dumps(result)
    private["target_id"] = "other_target"
    mismatch = worker_outcome(BINDING, value, diagnostic=private, verified=True)
    assert mismatch["location"] == "director_result"


@pytest.mark.parametrize("bad", [SECRET, ["P0001"], {"message": SECRET}, None, True])
def test_malformed_private_classification_and_identity_cannot_inject_fields_or_break_projection(
    bad,
):
    private = {
        "format": "ms.director_runtime_diagnostic/v1",
        "run_id": RUN,
        "stage": "frames",
        "error_code": bad,
        "database_code": bad,
        "error_type": bad,
        "message": SECRET,
    }
    result = worker_outcome(BINDING, terminal(), diagnostic=private, verified=True)
    assert result["outcome_class"] == "fault" and result["database_code"] is None
    assert SECRET not in json.dumps(result)
    assert (
        worker_outcome({"run_id": bad, "operation": bad}, terminal(), verified=True)[
            "run_id"
        ]
        is None
    )
    assert (
        worker_outcome(
            BINDING, {**terminal(), "diagnostic_reference": bad}, verified=True
        )["diagnostic_artifact_id"]
        is None
    )


@pytest.fixture
def logger_capture(monkeypatch):
    from workers import supabase_pipeline_worker as worker

    output = io.StringIO()
    logger = logging.getLogger("safe-worker-test-" + str(uuid4()))
    logger.setLevel(logging.DEBUG)
    logger.propagate = False
    handler = logging.StreamHandler(output)
    handler.setFormatter(StructuredFormatter(service_name="worker", as_json=True))
    logger.addHandler(handler)
    monkeypatch.setattr(worker, "LOGGER", logger)
    yield worker, output
    logger.removeHandler(handler)
    handler.close()


@pytest.mark.asyncio
async def test_real_child_stdout_capture_and_cloud_verification_emit_owned_scalar_outcome_only(
    monkeypatch, logger_capture
):
    from workers import director_result

    worker, logs = logger_capture
    value = terminal()
    private = {
        "format": "ms.paid_recovery/v1",
        "run_id": RUN,
        "results": [
            {
                "result": {
                    "status": "awaiting_reconciliation",
                    "reason": "SupabaseRequestError",
                    **exception_fields(
                        sql_error("production_media_usage_attribution_required")
                    ),
                    "body": SECRET,
                }
            }
        ],
    }
    cloud_reads = []

    async def read(**kwargs):
        assert kwargs == {
            "project_id": "project",
            "user_id": "owner",
            "artifact_id": DIAGNOSTIC,
        }
        cloud_reads.append(kwargs)
        return SimpleNamespace(
            reference=lambda: value["diagnostic_reference"]
        ), json.dumps(private).encode()

    service = SimpleNamespace(
        get=AsyncMock(return_value={"context": {"prerequisites": []}}),
        budget=SimpleNamespace(snapshot=AsyncMock(return_value={"revision_stamp": {}})),
        cloud=SimpleNamespace(read=read),
    )
    monkeypatch.setattr(director_result, "ProductionRuns", lambda _: service)
    monkeypatch.setattr(
        director_result,
        "durable_progress",
        AsyncMock(return_value={"done": 0, "expected": 1}),
    )
    # Exercise the actual child pipe and worker stream reader, not a logger mock.
    marker = '[ACTIVITY] label="' + SECRET + '"'
    assert worker._parse_marker(marker) is not None
    child = (
        "print("
        + repr(marker)
        + "); print("
        + repr(json.dumps(value))
        + "); raise SystemExit(75)"
    )
    process = await asyncio.create_subprocess_exec(
        sys.executable,
        "-c",
        child,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    tail = []
    progress = SimpleNamespace(
        absorb=lambda *args: pytest.fail(
            "Private marker cannot enter operational progress logs"
        )
    )
    await worker._stream_subprocess_output(
        process.stdout,
        level=logging.INFO,
        event="worker_pipeline_stdout",
        project_id="project",
        job_key="frame_generation",
        tail_buffer=tail,
        progress_state=progress,
        private_director=True,
    )
    await process.wait()
    parsed = worker._parse_director_outcome(
        tail, binding=BINDING, exit_code=process.returncode
    )
    counts = await worker._verify_director_outcome(
        None, project_id="project", user_id="owner", binding=BINDING, value=parsed
    )
    assert counts == {"done": 0, "expected": 1} and len(cloud_reads) == 1
    records = [json.loads(line) for line in logs.getvalue().splitlines()]
    outcome = [row for row in records if row.get("event") == "worker_director_outcome"]
    assert len(outcome) == 1
    fields = outcome[0]["fields"]
    assert {
        key: fields[key]
        for key in ("run_id", "stage", "status", "error_code", "diagnostic_artifact_id")
    } == {
        "run_id": RUN,
        "stage": "frames",
        "status": "needs_input",
        "error_code": "production_media_usage_attribution_required",
        "diagnostic_artifact_id": DIAGNOSTIC,
    }
    assert fields["outcome_class"] == "fault" and outcome[0]["level"] == "ERROR"
    assert SECRET not in logs.getvalue() and "supabase://" not in logs.getvalue()


@pytest.mark.asyncio
async def test_protocol_and_verification_faults_never_claim_unverified_artifacts(
    monkeypatch, logger_capture
):
    from workers import director_result

    worker, logs = logger_capture
    with pytest.raises(ValueError):
        worker._parse_director_outcome([SECRET], binding=BINDING, exit_code=75)
    monkeypatch.setattr(
        director_result,
        "verify_director_result",
        AsyncMock(side_effect=RuntimeError(SECRET)),
    )
    with pytest.raises(RuntimeError):
        await worker._verify_director_outcome(
            None,
            project_id="project",
            user_id="owner",
            binding=BINDING,
            value=terminal(),
        )
    records = [json.loads(line)["fields"] for line in logs.getvalue().splitlines()]
    assert [row["error_code"] for row in records] == [
        "result_protocol_invalid",
        "result_verification_failed",
    ]
    assert all(
        row["status"] == "fault" and row["diagnostic_artifact_id"] is None
        for row in records
    )
    assert SECRET not in logs.getvalue()


@pytest.mark.parametrize('code,expected', [
    ('storyatom_assignment_changed', 'storyatom_assignment_changed'),
    ('capability_block', 'capability_block'),
    ('storyatom_' + SECRET, 'source_contract_invalid'),
])
def test_runtime_cause_keeps_known_machine_code_without_logging_vendor_text(code, expected):
    value = terminal()
    diagnostic = {'format': 'ms.director_runtime_diagnostic/v1', 'run_id': RUN, 'stage': 'frames',
        'error_type': 'HandoffContractError', 'reason_code': code, 'message': SECRET,
        'source_error': {'system': 'story_atom', 'code': SECRET, 'pointer': SECRET}}
    result = worker_outcome(BINDING, value, diagnostic=diagnostic, verified=True)
    assert result['error_code'] == expected
    assert SECRET not in json.dumps(result)


def test_clip_commit_application_codes_surface_not_cloud_state():
    from core.cloud_errors import SupabaseRequestError
    from core.production_outcomes import exception_fields
    import httpx

    for message in (
        "production_clip_machine_verdict_required",
        "production_av_commitment_required",
        "machine_clip_verdict_required",
    ):
        response = httpx.Response(400, json={"code": "P0001", "message": message})
        request = httpx.Request("POST", "https://example.test/rest/v1/rpc/x")
        cause = httpx.HTTPStatusError("boom", request=request, response=response)
        exc = SupabaseRequestError("wrapped", status_code=400, database_code="P0001")
        exc.__cause__ = cause
        fields = exception_fields(exc)
        assert fields["error_code"] == message
        assert fields["database_code"] == "P0001"
