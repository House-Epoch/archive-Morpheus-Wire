"""Read-only, allowlisted recovery actions for an already authorized run.

No provider call, wallet transition or stage grant occurs here. Exact cloud
sources may be checked for a known handoff defect; ambiguous recovery stays blocked.
"""

from __future__ import annotations

import re
from uuid import UUID

from pipeline.production.artifacts import ArtifactError

OPERATOR_MESSAGE = "Morpheus needs to resolve this production issue before work can continue. Your existing requests and budget remain recorded."
SAVED_MESSAGE = (
    "Morpheus saved this request. Resume retrieves and records the same result before continuing; "
    "it does not request a replacement render for this saved request. "
    "Later work still follows your existing approvals, review policy and budget."
)
SAVED_OBSERVATION_MESSAGE = (
    "Morpheus saved this observation and its original response. Resume revalidates that same response "
    "before owner review; it does not purchase another observation or replacement image for this saved result. "
    "Later work still follows your existing approvals, review policy and budget."
)
_PENDING = {"submitting", "submitted", "reconcile_required"}


def saved_look_repair(*, run, job, result, detail, budget, reviews, project_id, user_id, replay_conflict=False):
    """Navigate past the retired repair-hold guard; worker/SQL still authorize spend."""
    context = run['context']
    stamp = context.get('revision_stamp')
    issues = detail.get('look_preflight', {}).get('issues')
    capacity = detail.get('renderer_capacity', {})
    if (run.get('status') != 'pending_preparation'
            or context.get('review_policy') != 'automatic_clear'
            or context.get('refs', {}).get('visual_bible')
            or job.get('status') != 'error' or job.get('job_key') != 'production_prepare'
            or result.get('stage') != 'prepare' or result.get('run_id') != run['run_id']
            or (result.get('reason') != 'automatic_look_repair_budget_exhausted' and not replay_conflict)
            or budget.get('state') != 'authorized'
            or budget.get('plan', {}).get('format') != 'ms.spend_authorization/v1'
            or budget.get('revision_stamp') != stamp
            or detail.get('format') != 'ms.machine_look_verdict/v1'
            or detail.get('run_id') != run['run_id']
            or detail.get('project_id') != project_id or detail.get('owner_user_id') != user_id
            or detail.get('revision_stamp') != stamp
            or detail.get('actor') != 'machine' or detail.get('decision') != 'repair'
            or detail.get('stage') != 'look' or detail.get('policy') != 'automatic_clear'
            or detail.get('unresolved_decisions') != []
            or not isinstance(issues, list) or not issues
            or any(not isinstance(issue, dict) or issue.get('code') != 'LOOK_APPEND' for issue in issues)
            or capacity.get('available') is not True or capacity.get('blocked') is not False
            or capacity.get('issues') != []
            or not any(review.get('stage') == 'look' and review.get('current')
                       and review.get('target_id') == detail.get('target_id')
                       and review.get('candidate_reference') == detail.get('candidate_reference')
                       for review in reviews)):
        return None
    return {'action': 'resume_authorized_look_repair', 'stage': 'prepare'}
_REASONS = {
    ("awaiting_reconciliation", "SupabaseRequestError"),
    ("awaiting_wallet_settlement", "SupabaseRequestError"),
    ("awaiting_wallet_settlement", "database_transaction_retry"),
}
_SAFE_CLOUD_MESSAGES = {
    'The remaining authorized budget or observation call allowance cannot cover full video/audio evaluation. No new clip was submitted.',
    (
        "This production plan has used its approved response-repair or creative-replan call allowance. "
        "No new request was submitted. Review the existing results and approve a revised plan before requesting another repair."
    ),
    (
        "Morpheus could not complete a cloud-state operation. "
        "A Morpheus operator must resolve the cloud-state error before this plan resumes."
    ),
}


def _operator_message(detail: dict, *, run_id: str, stage: str) -> str:
    """Preserve the worker's classified contract diagnosis, never raw HTTP errors."""
    if (stage in {'frames', 'clips'} and detail.get('format') == 'ms.director_pending/v1'
            and detail.get('repair_classification') == 'contract_repair'
            and detail.get('source_error') == {'system': 'story_atom', 'code': 'STALE_CONTEXT',
                                               'pointer': '/decision_summary'}):
        return ('Morpheus must repair the saved Director response: its two summaries disagree. '
                'The original response and cost are preserved. Resuming unchanged work cannot fix this.')
    message = detail.get("message")
    if (
        detail.get("format") != "ms.director_runtime_diagnostic/v1"
        or detail.get("run_id") != run_id
        or detail.get("stage") != stage
        or stage not in {"prepare", "frames", "clips"}
        or not isinstance(message, str)
        or not 1 <= len(message) <= 8000
    ):
        return OPERATOR_MESSAGE
    if detail.get("error_type") in {
        "DirectorInputError",
        "HandoffContractError",
        "VideoProfileError",
        "AVAuditError",
        "ClipAcceptanceError",
        "ProductionOutputError",
    }:
        # run_claimed explicitly keeps these source/contract/capacity messages;
        # transport and database exceptions cannot enter this category.
        return message
    if (
        detail.get("error_type") == "SupabaseRequestError"
        and message in _SAFE_CLOUD_MESSAGES
    ):
        return message
    return OPERATOR_MESSAGE


async def _saved_observation(runs, *, project_id, user_id, run, result, detail):
    """Preview an archived completed observer, never turn invalid output into acceptance."""
    if (detail.get('format') != 'ms.director_pending/v1' or detail.get('reason') != 'needs_input'
            or detail.get('provider_reason') not in (None, 'observation_validation_failed')
            or not result.get('target_id') or detail.get('target_id') != result['target_id']):
        return None
    try:
        identity = str(UUID(detail['attempt_id']))
        rows = await runs.client.select_rows('morpheuswire_production_attempts', filters={
            'run_id': 'eq.' + run['run_id'], 'id': 'eq.' + identity, 'limit': '2'})
        if len(rows) != 1:
            return None
        attempt = rows[0]
        if (attempt['id'] != identity or attempt['run_id'] != run['run_id']
                or attempt['category'] != 'agent' or attempt['status'] != 'complete'
                or attempt['outcome'] != 'delivered' or not attempt.get('provider_request_id')
                or attempt['target_id'] != result['target_id'] + ':observer'
                or attempt['tariff_snapshot']['provider'] != 'xai'
                or attempt['tariff_snapshot']['operation'] != 'responses'
                or type(attempt.get('actual_micro_usd')) is not int or attempt['actual_micro_usd'] < 0
                or not re.fullmatch(r'[a-f0-9]{64}', attempt.get('request_digest') or '')
                or detail['output_reference']['artifact_id'] != attempt['artifact_id']):
            return None
        budget = await runs.budget.snapshot(project_id=project_id, user_id=user_id, run_id=run['run_id'])
        if budget['state'] != 'authorized' or attempt['revision_stamp'] != budget['revision_stamp']:
            return None
        for reference, role in ((attempt['input_manifest'], 'manifest'),
                                (attempt['response_manifest'], 'observation'),
                                (detail['output_reference'], 'observation')):
            artifact = await runs.cloud.describe(project_id=project_id, user_id=user_id,
                artifact_id=reference['artifact_id'], maximum_bytes=100_000_000)
            if artifact.reference() != reference or artifact.role != role or artifact.media_type != 'application/json':
                return None
        # The saved observer cannot excuse an unrelated uncertain purchase.
        # An explicitly replaced reasoning hold remains an audited liability.
        pending = await runs.client.select_rows('morpheuswire_production_attempts', filters={
            'run_id': 'eq.' + run['run_id'], 'status': 'in.(reserved,submitting,submitted,reconcile_required)',
            'limit': '101'})
        if len(pending) > 100:
            return None
        if pending:
            from pipeline.production.replacements import ReasoningReplacements
            mappings = await ReasoningReplacements(runs.client).list_for_run(
                project_id=project_id, user_id=user_id, run_id=run['run_id'])
            for item in pending:
                matches = [mapping for mapping in mappings
                    if mapping['original_attempt_id'] == item['id']
                    and mapping['revision_stamp'] == item['revision_stamp']
                    and mapping['original_request_digest'] == item['request_digest']
                    and mapping['original_provider_request_id'] == item['provider_request_id']
                    and mapping['original_maximum_micro_usd'] == item['maximum_micro_usd']]
                if item['run_id'] != run['run_id'] or item['category'] != 'agent' or item['status'] != 'submitted' or len(matches) != 1:
                    return None
    except (KeyError, TypeError, ValueError, AttributeError, ArtifactError, PermissionError, FileNotFoundError):
        return None
    return {'message': SAVED_OBSERVATION_MESSAGE,
        'resolution': {'action': 'resume_saved_work', 'stage': result['stage'], 'attempt_ids': [identity]}}


async def saved_media_recovery(
    runs,
    *,
    project_id: str,
    user_id: str,
    run: dict,
    job: dict,
    result: dict,
    detail: dict,
) -> dict:
    """The authenticated caller has already read the exact owned run/diagnostic.

    An old exception class alone proves nothing. Require the original immutable
    paid request plus its matching owned wallet, and account for every current
    unfinished attempt. Explicitly replaced reasoning holds remain liabilities.
    """
    stage = result.get("stage")
    blocked = {
        "message": _operator_message(detail, run_id=run["run_id"], stage=stage),
        "resolution": {"action": "operator_attention"},
    }
    from web.frame_context_recovery import saved_frame_context
    frame_context = await saved_frame_context(runs, project_id=project_id, user_id=user_id,
        run=run, job=job, result=result, detail=detail)
    if frame_context:
        return frame_context
    from web.coverage_output_recovery import saved_coverage_output
    coverage_output = await saved_coverage_output(runs, project_id=project_id, user_id=user_id,
        run=run, job=job, result=result, detail=detail)
    if coverage_output:
        return coverage_output
    if (run.get('status') == 'pending_preparation' and stage == 'prepare'
            and job.get('job_key') == 'production_prepare' and job.get('status') == 'error'
            and result.get('run_id') == run['run_id'] and result.get('target_id') == 'authoring_coverage'
            and detail.get('format') == 'ms.director_pending/v1'
            and detail.get('target_id') == 'authoring_coverage'
            and detail.get('reason') == 'needs_input' and detail.get('provider_reason') == 'paid_response_validation_failed'):
        from pipeline.production.coverage_recovery import legacy_coverage_rejection
        try:
            identity = str(UUID(detail['attempt_id']))
            rows = await runs.client.select_rows('morpheuswire_production_attempts', filters={
                'run_id': 'eq.' + run['run_id'], 'id': 'eq.' + identity, 'limit': '2'})
            budget = await runs.budget.snapshot(project_id=project_id, user_id=user_id, run_id=run['run_id'])
            if (len(rows) == 1 and rows[0]['status'] == 'complete' and rows[0]['outcome'] == 'delivered'
                    and rows[0]['category'] == 'agent' and rows[0]['revision_stamp'] == budget['revision_stamp']
                    and budget['state'] == 'authorized' and budget['revision_stamp'] == run['context']['revision_stamp']
                    and rows[0]['artifact_id'] == detail['output_reference']['artifact_id']):
                paid = await runs._json(project_id, user_id, rows[0]['input_manifest'], 'manifest')
                supplied = await runs._json(project_id, user_id, paid['input_reference'], 'manifest')
                response = await runs._json(project_id, user_id, detail['output_reference'], 'observation')
                import json
                request = json.loads(supplied['task_json'])['OWNER_REQUEST']
                if legacy_coverage_rejection(budget['plan'], request, response):
                    return {'message': 'The saved plan used an obsolete one-frame-per-scene limit. Resume replans coverage within the existing spending authorization.',
                        'resolution': {'action': 'resume_authorized_coverage_repair', 'stage': 'prepare'}}
        except (KeyError, TypeError, ValueError, ArtifactError):
            return blocked
        return blocked
    if (
        run.get("status") == "closed"
        or result.get("run_id") != run["run_id"]
        or stage not in {"frames", "clips"}
        or job.get("job_key")
        != {"frames": "frame_generation", "clips": "video_generation"}[stage]
        or job.get("status") != "error"
    ):
        return blocked
    if (detail.get('format') == 'ms.director_runtime_diagnostic/v1'
            and detail.get('run_id') == run['run_id'] and detail.get('stage') == stage
            and detail.get('error_type') == 'DirectorInputError'
            and detail.get('message') in {
                'Executor capability and tariff evidence expired or lacks bounded validity',
                'Run executor is no longer enabled by the server registry',
                'Executor capability or prices changed; run reapproval is required'}):
        return {'message': 'Review this production plan. Its provider evidence needs renewal; '
                    'after renewal, end this plan and approve a new one. Saved results and charges remain recorded.',
                'resolution': {'action': 'review_production_plan', 'stage': stage}}
    from web.director_contract_recovery import saved_director_contract
    contract = await saved_director_contract(runs, project_id=project_id, user_id=user_id,
        run=run, result=result, detail=detail)
    if contract:
        return contract
    saved = await _saved_observation(runs, project_id=project_id, user_id=user_id,
                                    run=run, result=result, detail=detail)
    if saved:
        return saved
    if (
        detail.get("format") != "ms.paid_recovery/v1"
        or detail.get("run_id") != run["run_id"]
        or detail.get("next_cursor") is not None
    ):
        return blocked
    records = detail.get("results")
    if not isinstance(records, list) or not 1 <= len(records) <= 100:
        return blocked
    # One bounded DB page includes even unknown submissions and reservations;
    # they cannot disappear merely because an older diagnostic omitted them.
    attempts = await runs.client.select_rows(
        "morpheuswire_production_attempts",
        filters={
            "run_id": "eq." + run["run_id"],
            "status": "in.(reserved,submitting,submitted,reconcile_required)",
            "limit": "101",
        },
    )
    if not attempts or len(attempts) > 100:
        return blocked
    try:
        by_id = {str(UUID(row["id"])): row for row in attempts}
        reported = {str(UUID(row["attempt_id"])): row for row in records}
        if len(by_id) != len(attempts) or len(reported) != len(records):
            return blocked
        # Completed rows may be present in a recovery page, but cannot justify
        # this action. Every still-open row must have exact diagnostic evidence.
        if not set(by_id).issubset(reported):
            return blocked
        pending = []
        replaced = []
        for attempt_id, attempt in by_id.items():
            row = reported[attempt_id]
            outcome = row["result"]
            if (
                attempt["run_id"] != run["run_id"]
                or attempt["status"] not in _PENDING
                or not isinstance(attempt.get("provider_request_id"), str)
                or not attempt["provider_request_id"].strip()
                or (row["target_id"], row["category"])
                != (attempt["target_id"], attempt["category"])
            ):
                return blocked
            if (
                outcome.get("status") == "operator_replaced_pending_reconciliation"
                and attempt["category"] == "agent"
            ):
                replaced.append((attempt, outcome))
            elif (outcome.get("status"), outcome.get("reason")) in _REASONS:
                pending.append(attempt)
            else:
                return blocked
        if (
            len(pending) != 1
            or pending[0]["category"] != {"frames": "image", "clips": "video"}[stage]
        ):
            return blocked
        if replaced:
            from pipeline.production.replacements import ReasoningReplacements

            mappings = await ReasoningReplacements(runs.client).list_for_run(
                project_id=project_id, user_id=user_id, run_id=run["run_id"]
            )
            for attempt, outcome in replaced:
                matching = [
                    item
                    for item in mappings
                    if item["original_attempt_id"] == attempt["id"]
                    and item["authorization_id"] == outcome.get("authorization_id")
                    and item["replacement_attempt_id"]
                    == outcome.get("replacement_attempt_id")
                    and item["revision_stamp"] == attempt["revision_stamp"]
                    and item["original_request_digest"] == attempt["request_digest"]
                    and item["original_provider_request_id"]
                    == attempt["provider_request_id"]
                    and item["original_maximum_micro_usd"]
                    == outcome.get("retained_maximum_micro_usd")
                    == attempt["maximum_micro_usd"]
                ]
                if len(matching) != 1:
                    return blocked
        attempt = pending[0]
        if not re.fullmatch(r"[a-f0-9]{64}", attempt.get("request_digest") or ""):
            return blocked
        binding = attempt.get("media_wallet")
        if not isinstance(binding, dict) or not binding.get("item_charge_id"):
            return blocked
        wallets = await runs.client.select_rows(
            "morpheuswire_media_item_charges",
            filters={
                "id": "eq." + str(UUID(binding["item_charge_id"])),
                "project_id": "eq." + project_id,
                "user_id": "eq." + user_id,
                "limit": "2",
            },
        )
        if len(wallets) != 1:
            return blocked
        wallet = wallets[0]
        metadata = wallet.get("metadata") or {}
        if (
            wallet["id"] != binding["item_charge_id"]
            or wallet["project_id"] != project_id
            or wallet["user_id"] != user_id
            or wallet["status"] not in {"reserved", "settled"}
            or wallet["item_id"] != attempt["target_id"]
            or wallet["input_hash"] != attempt["request_digest"]
            or wallet["stage"] != stage
            or metadata.get("production_attempt_id") != attempt["id"]
            or metadata.get("production_run_id") != run["run_id"]
            or metadata.get("request_digest") != attempt["request_digest"]
            or wallet.get("provider_request_id")
            not in {None, attempt["provider_request_id"]}
            or wallet["status"] == "settled"
            and wallet.get("provider_request_id") != attempt["provider_request_id"]
            or wallet["status"] == "reserved"
            and wallet.get("lease_token") != binding.get("lease_token")
        ):
            return blocked
        tariff = attempt["tariff_snapshot"]
        if (wallet["provider"], wallet["model"]) != (
            tariff["provider"],
            tariff["model"],
        ):
            return blocked
        # This is a saved-request preview, never a generated-output/charge claim.
        # Avoid downloading all embedded images on every GET. The worker still
        # re-reads and validates full original bytes before receipt recovery.
        reference = attempt["input_manifest"]
        artifact = await runs.cloud.describe(
            project_id=project_id,
            user_id=user_id,
            artifact_id=reference["artifact_id"],
            maximum_bytes=100_000_000,
        )
        if (
            artifact.reference() != reference
            or artifact.role != "manifest"
            or artifact.media_type != "application/json"
        ):
            return blocked
    except (
        KeyError,
        TypeError,
        ValueError,
        AttributeError,
        ArtifactError,
        PermissionError,
        FileNotFoundError,
    ):
        return blocked
    return {
        "message": SAVED_MESSAGE,
        "resolution": {
            "action": "resume_saved_work",
            "stage": stage,
            "attempt_ids": [pending[0]["id"]],
        },
    }
