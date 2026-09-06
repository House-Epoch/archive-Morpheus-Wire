"""Recover already bought media/reasoning before current authoring validation.

No method here reserves, starts, repairs, accepts or re-submits a request. The
live worker claim and original durable paid identity remain mandatory.
"""
from __future__ import annotations

from uuid import UUID

from pipeline.directing.media import DirectorMediaLimits
from pipeline.directing.paid import PaidDirectorError, PaidImageDirector
from pipeline.directing.video_samples import VideoEvidenceLimits
from pipeline.production.budget import ProductionBudget
from pipeline.production.media_execution import PaidMediaExecution
from pipeline.production.tariffs import _integer


class _ReceiptOnlyReasoning(PaidImageDirector):
    ready_status = 'paid_response_recovered'

    def __init__(self, *args, target_suffix: str, **kwargs):
        if target_suffix not in {':director', ':observer', ':owner'}:
            raise PaidDirectorError('Unknown paid reasoning role cannot be recovered through this adapter')
        self.target_suffix = target_suffix
        super().__init__(*args, **kwargs)

    async def execute(self, **kwargs):
        await self.budget.snapshot(**{key: kwargs[key] for key in ('project_id','user_id','run_id')})
        attempt = (await self.budget.recover_attempt(**{
            key: kwargs[key] for key in ('run_id','user_id','attempt_id')}))['attempt']
        if not attempt.get('provider_request_id'):
            raise PaidDirectorError('Receipt-only recovery cannot submit a new reasoning request')
        return await super().execute(**kwargs)

    async def _restore(self, project_id, user_id, attempt):
        # The original paid payload has already been submitted. Current input
        # and output-contract validation belong to the later acceptance path.
        return None, None

    async def validate_output(self, prepared, envelope):
        return None


async def recover_paid_requests(persistence, *, project_id: str, user_id: str, run_id: str,
        project_dir, job_id: str, fence_token: str, fence_version: int,
        reasoning_transport, image_transport, video_transport,
        maximum_attempts: int = 20, after_attempt_id: str | None = None,
        namespace: str = 'production', limits: VideoEvidenceLimits | None = None,
        include_replaced: bool = True, av_transport=None) -> dict:
    """One bounded page, stable UUID cursor; terminal pages can be resumed.

    Credential transports are injected independently of new-work executor
    authorization. Revoked/expired tariff evidence never grants a new POST.
    """
    _integer(maximum_attempts, 'recovery page size', positive=True)
    _integer(fence_version, 'fence version', positive=True)
    if maximum_attempts > 100:
        raise PaidDirectorError('Paid recovery page must contain at most 100 attempts')
    identity = {'project_id': project_id, 'user_id': str(UUID(user_id)), 'run_id': str(UUID(run_id))}
    fence = {'job_id': str(UUID(job_id)), 'fence_token': str(UUID(fence_token)), 'fence_version': fence_version}
    budget = ProductionBudget(persistence, namespace=namespace)
    await budget.snapshot(**identity)
    async def validate_claim():
        value = await persistence.rpc('morpheuswire_validate_paid_recovery_claim', {
            'p_run_id': identity['run_id'], 'p_owner_user_id': identity['user_id'],
            **{'p_'+key: item for key, item in fence.items()}})
        if value.get('valid') is not True or value.get('project_id') != project_id:
            raise PaidDirectorError('Paid recovery requires the exact current project claim')
    await validate_claim()
    filters = {'run_id': 'eq.'+identity['run_id'], 'status': 'in.(submitted,reconcile_required,submitting)',
        'provider_request_id': 'not.is.null', 'order': 'id.asc', 'limit': str(maximum_attempts+1)}
    if after_attempt_id:
        filters['id'] = 'gt.'+str(UUID(after_attempt_id))
    attempts = await persistence.select_rows('morpheuswire_production_attempts', filters=filters)
    if type(include_replaced) is not bool:
        raise PaidDirectorError('Explicit replacement recovery mode required')
    replacements = {}
    if not include_replaced:
        from pipeline.production.replacements import ReasoningReplacements
        mappings = await ReasoningReplacements(persistence).list_for_run(**identity)
        replacements = {row['original_attempt_id']: row for row in mappings}
    limits = limits or VideoEvidenceLimits(DirectorMediaLimits(14,20_000_000,100_000_000,40_000_000))
    limits.validate()
    results = []
    for attempt in attempts[:maximum_attempts]:
        await validate_claim()
        if attempt['run_id'] != identity['run_id'] or not attempt.get('provider_request_id'):
            raise PaidDirectorError('Recovery result did not preserve the exact original paid identity')
        args = {**identity, **fence, 'attempt_id': attempt['id']}
        replacement = replacements.get(attempt['id'])
        if replacement:
            if attempt['category'] != 'agent' or replacement['revision_stamp'] != attempt['revision_stamp']:
                raise PaidDirectorError('Replacement mapping differs from its original paid liability')
            results.append({'attempt_id': attempt['id'], 'target_id': attempt['target_id'], 'category': attempt['category'],
                'result': {'status': 'operator_replaced_pending_reconciliation',
                    'authorization_id': replacement['authorization_id'],
                    'replacement_attempt_id': replacement['replacement_attempt_id'],
                    'retained_maximum_micro_usd': attempt['maximum_micro_usd']}})
            continue
        try:
            if attempt['category'] in {'image','video'}:
                category = attempt['category']
                service = PaidMediaExecution(persistence, category=category, namespace=namespace, limits=limits,
                    transport=image_transport if category == 'image' else video_transport)
                result = await service.execute(**args, project_dir=project_dir,
                    stage='frames' if category == 'image' else 'clips')
            elif attempt['category'] == 'agent' and attempt['target_id'].endswith(':av_audit'):
                from pipeline.production.autonomous_av import ProductionAVObservation
                service = ProductionAVObservation(persistence, transport=av_transport, namespace=namespace)
                # The recovery page contains only requests with saved provider IDs.
                result = await service.execute(**args)
            elif attempt['category'] == 'agent':
                suffix = next((suffix for suffix in (':director',':observer',':owner')
                    if attempt['target_id'].endswith(suffix)), '')
                service = _ReceiptOnlyReasoning(persistence, target_suffix=suffix, transport=reasoning_transport,
                    namespace=namespace, limits=limits.images)
                result = await service.execute(**args)
            else:
                raise PaidDirectorError('No installed recovery adapter for this paid category')
        except Exception as exc:  # noqa: BLE001 - bare-except-ok: return redacted failure and recover independent durable receipts
            from core.production_outcomes import exception_fields
            result = {'status': 'awaiting_reconciliation', 'reason': type(exc).__name__, **exception_fields(exc)}
        results.append({'attempt_id': attempt['id'], 'target_id': attempt['target_id'],
            'category': attempt['category'], 'result': result})
    return {'format': 'ms.paid_recovery/v1', 'run_id': run_id, 'results': results,
        'next_cursor': attempts[maximum_attempts-1]['id'] if len(attempts)>maximum_attempts else None}
