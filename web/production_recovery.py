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
    "Later work still follows your current stage authorization and budget."
)
SAVED_OBSERVATION_MESSAGE = (
    "Morpheus saved this observation and its original response. Resume revalidates that same response "
    "before owner review; it does not purchase another observation or replacement image for this saved result. "
    "Later work still follows your existing approvals, review policy and budget."
)
_PENDING = {"submitting", "submitted", "reconcile_required"}


def _same_frozen_revision(original: object, current: object) -> bool:
    """Board revisions advance with generated frames; other run facts do not."""
    return (isinstance(original, dict) and isinstance(current, dict)
        and {key: value for key, value in original.items() if key != 'board_revision'}
            == {key: value for key, value in current.items() if key != 'board_revision'})


_REASONS = {
    ("awaiting_reconciliation", "SupabaseRequestError"),
    ("awaiting_wallet_settlement", "SupabaseRequestError"),
    ("awaiting_wallet_settlement", "database_transaction_retry"),
}
_SAFE_CLOUD_MESSAGES = {
    ('The cloud database schema rejected a production operation. '
     'A Morpheus operator must align the deployed migration before this plan resumes.'),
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
        "GeneratedMediaClipError",
        "ProductionOutputError",
        "ProductionRunError",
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


async def _saved_clip_emit_repair(runs, *, project_id, user_id, run, job, result, detail):
    """Offer one new prompt for an exact settled malformed clip decision."""
    from pipeline.directing.prompts import SEMANTICS_RELEASE, LEGACY_SEMANTICS_RELEASE

    if (run.get('status') != 'ready' or job.get('job_key') != 'video_generation'
            or job.get('status') != 'error' or result.get('run_id') != run['run_id']
            or result.get('stage') != 'clips' or detail.get('format') != 'ms.director_pending/v1'
            or detail.get('reason') != 'needs_input'
            or detail.get('provider_reason') != 'paid_response_validation_failed'
            or detail.get('target_id') != result.get('target_id')
            or not isinstance(detail.get('output_reference'), dict)):
        return None
    try:
        identity = str(UUID(detail['attempt_id']))
        attempts = await runs.client.select_rows('morpheuswire_production_attempts', filters={
            'run_id': 'eq.' + run['run_id'], 'limit': '101'})
        if len(attempts) > 100:
            return None
        matching = [row for row in attempts if row['id'] == identity]
        pending = [row for row in attempts if row['status'] in _PENDING or row['status'] == 'reserved']
        successors = [row for row in attempts if row['target_id'] == detail['target_id'] + ':director']
        if (len(matching) != 1 or len(successors) != 1 or pending):
            return None
        attempt = matching[0]
        if (attempt['run_id'] != run['run_id'] or attempt['category'] != 'agent'
                or attempt['target_id'] != detail['target_id'] + ':director'
                or attempt['status'] != 'complete' or attempt['outcome'] != 'delivered'
                or not attempt.get('provider_request_id')
                or attempt['artifact_id'] != detail['output_reference']['artifact_id']):
            return None
        budget = await runs.budget.snapshot(project_id=project_id, user_id=user_id, run_id=run['run_id'])
        if (budget['state'] != 'authorized'
                or not _same_frozen_revision(run['context']['revision_stamp'], budget['revision_stamp'])
                or attempt['revision_stamp'] != budget['revision_stamp']):
            return None
        request = await runs._json(project_id, user_id, attempt['input_manifest'], 'manifest')
        supplied = await runs._json(project_id, user_id, request['input_reference'], 'manifest')
        import json
        task = json.loads(supplied['task_json'])
        if (request.get('format') != 'morpheus.paid_video_director/v2'
                or supplied.get('format') != 'morpheus.video_director_input/v2'
                or supplied.get('prompt_release') != LEGACY_SEMANTICS_RELEASE
                or task['CALL'].get('prompt_release') != LEGACY_SEMANTICS_RELEASE
                or task['CALL'].get('director_contract_version') != 'storyatom.director_semantics/v2'
                or task['CALL'].get('selected_moment_video_contract') != 'morpheus.selected_moment_video/v1'
                or task['TARGET_CLIP']['intent']['clip_id'] != detail['target_id']
                or SEMANTICS_RELEASE == LEGACY_SEMANTICS_RELEASE):
            return None
    except (KeyError, TypeError, ValueError, ArtifactError, PermissionError, FileNotFoundError):
        return None
    return {'message': ('The saved Video Director reply omitted required contract fields. '
            'Resume keeps that paid reply and requests one bounded contract repair under the current agent instructions.'),
        'resolution': {'action': 'resume_saved_work', 'stage': 'clips', 'attempt_ids': [identity]}}


async def _saved_clip_projection(runs, *, project_id, user_id, run, job, result, detail):
    """Preview a deterministic projection from settled bytes and frame facts."""
    if (run.get('status') != 'ready' or job.get('job_key') != 'video_generation'
            or job.get('status') != 'error' or result.get('run_id') != run['run_id']
            or result.get('stage') != 'clips' or detail.get('format') != 'ms.director_pending/v1'
            or detail.get('provider_reason') != 'storyatom_invalid_shape'
            or (detail.get('source_error') or {}).get('code') != 'INVALID_SHAPE'
            or (detail.get('source_error') or {}).get('pointer') not in {
                '/envelope/result/chr_ids', '/envelope/result/transition'}
            or detail.get('target_id') != result.get('target_id')):
        return None
    try:
        import json
        from types import SimpleNamespace
        from pipeline.directing.video_decision_projection import project_paid_video_decision
        from pipeline.storyatom.contracts import contract_call
        identity = str(UUID(detail['attempt_id']))
        attempts = await runs.client.select_rows('morpheuswire_production_attempts', filters={
            'run_id': 'eq.' + run['run_id'], 'limit': '101'})
        matching = [row for row in attempts if row['id'] == identity]
        directors = [row for row in attempts if row.get('target_id') == detail['target_id'] + ':director']
        if (len(attempts) > 100 or len(matching) != 1 or not 1 <= len(directors) <= 2
                or any(row.get('status') in _PENDING | {'reserved'} for row in attempts)
                or any(row.get('category') == 'video' and row.get('status') != 'canceled'
                       for row in attempts)):
            return None
        if len(directors) == 2:
            rewrites = await runs.client.select_rows('morpheuswire_clip_director_rewrites', filters={
                'attempt_id': 'eq.' + identity, 'limit': '2'})
            if (len(rewrites) != 1 or rewrites[0]['predecessor_id']
                    != next((row['id'] for row in directors if row['id'] != identity), None)):
                return None
        attempt = matching[0]
        budget = await runs.budget.snapshot(project_id=project_id, user_id=user_id,
            run_id=run['run_id'])
        if (attempt['run_id'] != run['run_id'] or attempt['category'] != 'agent'
                or attempt['target_id'] != detail['target_id'] + ':director'
                or attempt['status'] != 'complete' or attempt['outcome'] != 'delivered'
                or attempt['artifact_id'] != detail['output_reference']['artifact_id']
                or budget['state'] != 'authorized'
                or attempt['revision_stamp'] != budget['revision_stamp']
                or not _same_frozen_revision(run['context']['revision_stamp'], budget['revision_stamp'])):
            return None
        request = await runs._json(project_id, user_id, attempt['input_manifest'], 'manifest')
        supplied = await runs._json(project_id, user_id, request['input_reference'], 'manifest')
        raw = await runs._json(project_id, user_id, detail['output_reference'], 'observation')
        if (request.get('format') != 'morpheus.paid_video_director/v2'
                or supplied.get('format') != 'morpheus.video_director_input/v2'):
            return None
        prepared = SimpleNamespace(assembled=SimpleNamespace(
            prompt_release=supplied['prompt_release'], task_json=supplied['task_json']))
        projection = project_paid_video_decision(prepared, raw)
        if projection is None:
            return None
        await contract_call({'operation': 'validate', 'type': 'VideoToolDecisionV2',
            'value': projection[0]})
    except (KeyError, TypeError, ValueError, ArtifactError, PermissionError, FileNotFoundError):
        return None
    except Exception:
        # A schema subprocess failure or any ambiguous cloud state offers no retry.
        return None
    return {'message': ('The saved Video Director reply can be projected from the accepted frame chronology '
            'and the first-clip transition enum. Resume preserves its paid source and records both artifacts.'),
        'resolution': {'action': 'resume_saved_work', 'stage': 'clips', 'attempt_ids': [identity]}}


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
    clip_projection = await _saved_clip_projection(runs, project_id=project_id, user_id=user_id,
        run=run, job=job, result=result, detail=detail)
    if clip_projection:
        return clip_projection
    clip_emit = await _saved_clip_emit_repair(runs, project_id=project_id, user_id=user_id,
        run=run, job=job, result=result, detail=detail)
    if clip_emit:
        return clip_emit
    from web.frame_context_recovery import saved_frame_context
    frame_context = await saved_frame_context(runs, project_id=project_id, user_id=user_id,
        run=run, job=job, result=result, detail=detail)
    if frame_context:
        return frame_context
    # Older frame workers copied a catalog entity, variant and its components
    # into one attachment without removing repeated identities. This failed
    # during input preparation, before any paid renderer request. The current
    # worker canonicalizes those identities; resume only this exact saved
    # failure with no uncertain purchases and the same authorized revision.
    sites = (detail.get('failure_details') or {}).get('call_sites') or []
    frame_mapping_failure = (
        run.get('status') == 'ready' and stage == 'frames'
        and result.get('run_id') == run['run_id']
        and job.get('job_key') == 'frame_generation' and job.get('status') == 'error'
        and detail.get('format') == 'ms.director_runtime_diagnostic/v1'
        and detail.get('run_id') == run['run_id'] and detail.get('stage') == 'frames'
        and detail.get('error_type') == 'DirectorInputError'
        and detail.get('error_code') == 'authored_input_invalid'
        and detail.get('message') == 'Director media requires exact unique source and role mappings'
        and detail.get('paid_recovery') == {'format': 'ms.paid_recovery/v1',
            'run_id': run['run_id'], 'results': [], 'next_cursor': None}
        and any(site.get('path') == 'pipeline/directing/runtime.py'
                and site.get('function') == '_prepare_frame_turn' for site in sites)
        and any(site.get('path') == 'pipeline/directing/media.py'
                and site.get('function') == 'prepare_image_director' for site in sites)
    )
    if frame_mapping_failure:
        try:
            pending = await runs.client.select_rows('morpheuswire_production_attempts', filters={
                'run_id': 'eq.' + run['run_id'],
                'status': 'in.(reserved,submitting,submitted,reconcile_required)', 'limit': '101'})
            budget = await runs.budget.snapshot(project_id=project_id, user_id=user_id, run_id=run['run_id'])
            if (not pending and budget['state'] == 'authorized'
                    and budget['revision_stamp'] == run['context']['revision_stamp']
                    and detail['revision_stamp'] == budget['revision_stamp']):
                return {'message': 'The frame reference mapping was rejected before rendering. Resume rebuilds it from the saved catalog under the existing authorization.',
                    'resolution': {'action': 'resume_saved_work', 'stage': 'frames', 'attempt_ids': []}}
        except (KeyError, TypeError, ValueError, ArtifactError, PermissionError, FileNotFoundError):
            pass
    # An older clip loop referenced its per-slot intent without binding it.
    # The saved stack is after paid Director validation and before the video
    # decision append or any renderer reservation. Re-enter only that exact
    # cloud lane when no uncertain or purchased media can be duplicated.
    clip_intent_binding_fault = (
        run.get('status') == 'ready' and stage == 'clips'
        and result.get('run_id') == run['run_id']
        and job.get('job_key') == 'video_generation' and job.get('status') == 'error'
        and detail.get('format') == 'ms.director_runtime_diagnostic/v1'
        and detail.get('run_id') == run['run_id'] and detail.get('stage') == 'clips'
        and detail.get('error_type') == 'NameError' and detail.get('error_code') == 'runtime_failed'
        and detail.get('paid_recovery') == {'format': 'ms.paid_recovery/v1',
            'run_id': run['run_id'], 'results': [], 'next_cursor': None}
        and any(site.get('path') == 'pipeline/directing/runtime.py'
                and site.get('function') == 'execute_lane' and site.get('line') == 1107
                for site in sites)
    )
    if clip_intent_binding_fault:
        try:
            attempts = await runs.client.select_rows('morpheuswire_production_attempts', filters={
                'run_id': 'eq.' + run['run_id'], 'limit': '101'})
            decisions = await runs.client.select_rows('morpheuswire_production_video_decisions', filters={
                'run_id': 'eq.' + run['run_id'], 'limit': '1'})
            budget = await runs.budget.snapshot(project_id=project_id, user_id=user_id,
                run_id=run['run_id'])
            directors = [row for row in attempts if row.get('category') == 'agent'
                and str(row.get('target_id', '')).startswith('clip_')
                and str(row.get('target_id', '')).endswith(':director')]
            if (len(attempts) <= 100 and not decisions and 1 <= len(directors) <= 2
                    and all(row.get('run_id') == run['run_id'] and row.get('status') == 'complete'
                            and row.get('outcome') == 'delivered'
                            and row.get('revision_stamp') == budget['revision_stamp'] for row in directors)
                    and not any(row.get('status') in _PENDING | {'reserved'} for row in attempts)
                    and not any(row.get('category') == 'video' and row.get('status') != 'canceled'
                                for row in attempts)
                    and budget['state'] == 'authorized'
                    and _same_frozen_revision(run['context']['revision_stamp'], budget['revision_stamp'])
                    and detail['revision_stamp'] == budget['revision_stamp']):
                return {'message': 'The saved clip stopped after Director validation and before a video request. Resume reuses its paid decision and existing authorization.',
                    'resolution': {'action': 'resume_saved_work', 'stage': 'clips', 'attempt_ids': []}}
        except (KeyError, TypeError, ValueError, ArtifactError, PermissionError, FileNotFoundError):
            pass
    # A generated clip can commit before the final assembly pass. Resume from
    # current cloud facts when every authored slot and purchase is already
    # settled; the lane loop will skip generated slots and re-enter assembly.
    clip_assembly_fault = (
        run.get('status') == 'ready' and stage == 'clips'
        and result.get('run_id') == run['run_id']
        and job.get('job_key') == 'video_generation' and job.get('status') == 'error'
        and detail.get('format') == 'ms.director_runtime_diagnostic/v1'
        and detail.get('run_id') == run['run_id'] and detail.get('stage') == 'clips'
        and detail.get('error_type') == 'KeyError' and detail.get('error_code') == 'runtime_failed'
        and any(site.get('path') == 'pipeline/production/autonomous_output.py'
                and site.get('function') == 'assemble' for site in sites)
        and any(site.get('path') == 'pipeline/production/output.py'
                and site.get('function') == 'current' for site in sites)
    )
    if clip_assembly_fault:
        try:
            from pipeline.production.output import ProductionOutput
            budget = await runs.budget.snapshot(project_id=project_id, user_id=user_id,
                run_id=run['run_id'])
            attempts = await runs.client.select_rows('morpheuswire_production_attempts', filters={
                'run_id': 'eq.' + run['run_id'], 'limit': '101'})
            if (len(attempts) <= 100 and budget['state'] == 'authorized'
                    and _same_frozen_revision(run['context']['revision_stamp'], budget['revision_stamp'])
                    and detail['revision_stamp'] == budget['revision_stamp']
                    and not any(row.get('status') in _PENDING | {'reserved'} for row in attempts)
                    and all(row.get('status') == 'complete' and row.get('outcome') == 'delivered'
                            for row in attempts if row.get('category') == 'video')):
                projection = await ProductionOutput(runs.client).current(project_id=project_id,
                    user_id=user_id, authoring_revision=run['context']['authoring_revision'],
                    previews=False)
                if (projection and projection['run_id'] == run['run_id']
                        and not projection['stale'] and projection['frames_complete']
                        and projection['clips_complete'] and projection['clips']):
                    return {'message': 'Every generated clip is durable. Resume final assembly from the current cloud output without another media request.',
                        'resolution': {'action': 'resume_saved_work', 'stage': 'clips', 'attempt_ids': []}}
        except (KeyError, TypeError, ValueError, ArtifactError, PermissionError, FileNotFoundError):
            pass
    # A cloud failure at the reservation RPC occurs before that attempt can
    # submit to a provider. Once the cloud contract or dependency is repaired,
    # a stopped worker must be able to resume its exact durable lane. Require
    # the original diagnostic stack, no unresolved paid attempts, and the
    # unchanged authorized revision; never infer this from a generic 400.
    reservation_fault = (
        run.get('status') == 'ready' and stage in {'frames', 'clips'}
        and result.get('run_id') == run['run_id']
        and job.get('job_key') == {'frames': 'frame_generation', 'clips': 'video_generation'}.get(stage)
        and job.get('status') == 'error'
        and detail.get('format') == 'ms.director_runtime_diagnostic/v1'
        and detail.get('run_id') == run['run_id'] and detail.get('stage') == stage
        and detail.get('error_type') == 'SupabaseRequestError'
        and detail.get('error_code') == 'cloud_state_operation_failed'
        and detail.get('paid_recovery') == {'format': 'ms.paid_recovery/v1',
            'run_id': run['run_id'], 'results': [], 'next_cursor': None}
        and any(site.get('path') == 'pipeline/production/budget.py'
                and site.get('function') == 'reserve_attempt' for site in sites)
        and any(site.get('path') == 'pipeline/directing/paid.py'
                and site.get('function') == 'reserve' for site in sites)
    )
    if reservation_fault:
        try:
            pending = await runs.client.select_rows('morpheuswire_production_attempts', filters={
                'run_id': 'eq.' + run['run_id'],
                'status': 'in.(reserved,submitting,submitted,reconcile_required)', 'limit': '101'})
            budget = await runs.budget.snapshot(project_id=project_id, user_id=user_id, run_id=run['run_id'])
            if (not pending and budget['state'] == 'authorized'
                    and _same_frozen_revision(run['context']['revision_stamp'], budget['revision_stamp'])
                    and detail['revision_stamp'] == budget['revision_stamp']):
                return {'message': 'The cloud reservation stopped before a new paid request. Resume checks the saved production lane under the same authorization.',
                    'resolution': {'action': 'resume_saved_work', 'stage': stage, 'attempt_ids': []}}
        except (KeyError, TypeError, ValueError, ArtifactError, PermissionError, FileNotFoundError):
            pass
    # The 2.0.2 semantic video input lacks legacy authored-intent fields. An
    # older preflight classified it as a generic KeyError before any new call.
    # Resume only the exact pinned input and settled Director attempt after the
    # renderer has been updated to treat both semantic releases alike.
    old_semantics_preflight = (
        run.get('status') == 'ready' and stage == 'clips'
        and result.get('run_id') == run['run_id']
        and job.get('job_key') == 'video_generation' and job.get('status') == 'error'
        and detail.get('format') == 'ms.director_runtime_diagnostic/v1'
        and detail.get('run_id') == run['run_id'] and detail.get('stage') == 'clips'
        and detail.get('error_type') == 'KeyError' and detail.get('error_code') == 'runtime_failed'
        and detail.get('paid_recovery') == {'format': 'ms.paid_recovery/v1',
            'run_id': run['run_id'], 'results': [], 'next_cursor': None}
        and any(site.get('path') == 'pipeline/directing/video_compile.py'
                and site.get('function') == 'video_renderer_capacity' for site in sites)
        and any(site.get('path') == 'pipeline/directing/video_compile.py'
                and site.get('function') == '_fixed' for site in sites)
    )
    if old_semantics_preflight:
        try:
            from pipeline.directing.prompts import LEGACY_SEMANTICS_RELEASE
            import json
            attempts = await runs.client.select_rows('morpheuswire_production_attempts', filters={
                'run_id': 'eq.' + run['run_id'], 'limit': '101'})
            budget = await runs.budget.snapshot(project_id=project_id, user_id=user_id,
                run_id=run['run_id'])
            settled = [row for row in attempts if row.get('category') == 'agent'
                and str(row.get('target_id', '')).endswith(':director')
                and str(row.get('target_id', '')).startswith('clip_')]
            if (len(attempts) <= 100 and len(settled) == 1
                    and not any(row.get('status') in _PENDING | {'reserved'} for row in attempts)
                    and not any(row.get('category') == 'video' for row in attempts)
                    and budget['state'] == 'authorized'
                    and _same_frozen_revision(run['context']['revision_stamp'], budget['revision_stamp'])
                    and detail['revision_stamp'] == budget['revision_stamp']
                    and settled[0]['run_id'] == run['run_id']
                    and settled[0]['status'] == 'complete' and settled[0]['outcome'] == 'delivered'
                    and settled[0]['revision_stamp'] == budget['revision_stamp']):
                paid = await runs._json(project_id, user_id, settled[0]['input_manifest'], 'manifest')
                supplied = await runs._json(project_id, user_id, paid['input_reference'], 'manifest')
                task = json.loads(supplied['task_json'])
                if (paid.get('format') == 'morpheus.paid_video_director/v2'
                        and supplied.get('format') == 'morpheus.video_director_input/v2'
                        and supplied.get('prompt_release') == LEGACY_SEMANTICS_RELEASE
                        and task['CALL'].get('prompt_release') == LEGACY_SEMANTICS_RELEASE
                        and task['TARGET_CLIP']['intent']['clip_id'] + ':director' == settled[0]['target_id']):
                    return {'message': 'Video preparation stopped on an older pinned contract before a new request. Resume uses the saved lane and existing authorization.',
                        'resolution': {'action': 'resume_saved_work', 'stage': 'clips', 'attempt_ids': []}}
        except (KeyError, TypeError, ValueError, ArtifactError, PermissionError, FileNotFoundError):
            pass
    # Old visual owner runs could purchase and save a draft, then fail while
    # attaching it because the run requires an approved Bible. Re-enter only
    # from the same durable delivered owner attempt; the updated worker will
    # make a bounded Morpheus resolution attempt before any approval.
    visual_attach_failure = (
        run.get('status') == 'pending_preparation' and stage == 'prepare'
        and job.get('job_key') == 'production_prepare' and job.get('status') == 'error'
        and detail.get('format') == 'ms.director_runtime_diagnostic/v1'
        and detail.get('run_id') == run['run_id'] and detail.get('error_type') == 'ProductionRunError'
        and any(site.get('path') == 'pipeline/directing/intent_authoring.py'
                and site.get('function') == '_finish_owner' for site in sites)
        and any(site.get('path') == 'pipeline/production/runs.py'
                and site.get('function') == 'validate_refs' for site in sites)
    )
    if visual_attach_failure:
        try:
            attempts = await runs.client.select_rows('morpheuswire_production_attempts', filters={
                'run_id': 'eq.' + run['run_id'], 'limit': '101'})
            pending = [item for item in attempts if item['status'] in _PENDING or item['status'] == 'reserved']
            delivered = [item for item in attempts if item['category'] == 'agent'
                         and item['status'] == 'complete' and item['outcome'] == 'delivered']
            if len(attempts) <= 100 and not pending and len(delivered) == 1:
                record = await runs._json(project_id, user_id, delivered[0]['input_manifest'], 'manifest')
                prepared = await runs._json(project_id, user_id, record['input_reference'], 'manifest')
                import json
                owner = json.loads(prepared['task_json'])['OWNER_REQUEST']
                if owner.get('phase') == 'visuals':
                    return {'message': 'The saved visual draft can be reconsidered against the canonical story. Resume reuses the paid response and records a bounded Morpheus decision.',
                        'resolution': {'action': 'resume_saved_work', 'stage': 'prepare',
                                       'attempt_ids': [delivered[0]['id']]}}
        except (KeyError, TypeError, ValueError, ArtifactError, PermissionError, FileNotFoundError):
            pass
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
