"""Fenced recovery scheduling; unavailable receipts retain their original hold."""
from uuid import UUID


class ProviderRecovery:
    def __init__(self, client, *, ids: dict, job_id: str, fence_token: str, fence_version: int):
        self.client = client
        self.args = {'p_run_id': ids['run_id'], 'p_owner_user_id': ids['user_id'],
            'p_attempt_id': ids['attempt_id'], 'p_job_id': str(UUID(job_id)),
            'p_fence_token': str(UUID(fence_token)), 'p_fence_version': fence_version}
        self.token = None

    async def step(self, action: str, **observation):
        result = await self.client.rpc('morpheuswire_provider_recovery_step', {
            **self.args, 'p_action': action, 'p_observation': {**observation, 'check_token': self.token}})
        if not isinstance(result, dict):
            raise RuntimeError('Provider recovery schedule could not be verified')
        self.token = result.get('check_token')
        return result

    async def unavailable(self, evidence: dict, reference: dict):
        return await self.step('unavailable', provider_request_id=evidence['provider_request_id'],
            request_digest=evidence['request_digest'], first_unavailable_at=evidence['missing_since'],
            failure_class=evidence.get('failure_class'), diagnostic_reference=reference)

    @staticmethod
    def pending(schedule: dict, attempt: dict) -> dict:
        confirmed_unavailable = schedule.get('status') == 'response_unavailable'
        ambiguous = schedule.get('status') == 'reconciliation_required'
        return {'status': ('replacement_required' if confirmed_unavailable
                else 'operator_reconciliation' if ambiguous else 'awaiting_same_response'),
            'reason': ('provider_response_unavailable' if confirmed_unavailable
                else 'provider_recovery_window_exhausted' if ambiguous else 'provider_recovery_window_active'),
            'attempt': attempt, 'diagnostic_reference': schedule.get('diagnostic_reference'),
            'next_check_at': schedule.get('next_check_at')}
