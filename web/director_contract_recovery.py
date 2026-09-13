"""Read-only navigation to the bounded worker-owned contract repair path."""
from pipeline.production.artifacts import ArtifactError


async def saved_director_contract(runs, *, project_id, user_id, run, result, detail):
    if (run.get('context', {}).get('review_policy') != 'automatic_clear'
            or detail.get('format') != 'ms.director_pending/v1'
            or detail.get('repair_classification') != 'contract_repair'
            or detail.get('source_error') != {'system': 'story_atom', 'code': 'STALE_CONTEXT', 'pointer': '/decision_summary'}):
        return None
    try:
        rows = await runs.client.select_rows('morpheuswire_production_attempts', filters={
            'run_id': 'eq.' + run['run_id'], 'id': 'eq.' + detail['attempt_id'], 'limit': '2'})
        budget = await runs.budget.snapshot(project_id=project_id, user_id=user_id, run_id=run['run_id'])
        if len(rows) != 1:
            return None
        paid = rows[0]
        if (paid['status'] != 'complete' or paid['outcome'] != 'delivered' or paid['category'] != 'agent'
                or paid['target_id'] != result['target_id'] + ':director'
                or paid['revision_stamp'] != budget['revision_stamp'] or budget['state'] != 'authorized'
                or paid['artifact_id'] != detail['output_reference']['artifact_id']
                or type(paid.get('actual_micro_usd')) is not int or not paid.get('terminal_receipt')):
            return None
        response = await runs._json(project_id, user_id, detail['output_reference'], 'observation')
        envelope = response if result['stage'] == 'frames' else response['envelope']
        if (not isinstance(envelope.get('decision_summary'), str)
                or not isinstance(envelope['result'].get('decision_summary'), str)
                or envelope['decision_summary'] == envelope['result']['decision_summary']):
            return None
        # This is navigation, never a grant: the worker and SQL recheck the live
        # claim, unchanged target, unpurchased media, retry allowance and money.
        return {'message': 'Resume lets Morpheus repair the saved Director response within your existing '
                    'budget and retry limit. The original response and cost remain recorded.',
                'resolution': {'action': 'resume_authorized_contract_repair', 'stage': result['stage']}}
    except (KeyError, TypeError, ValueError, ArtifactError):
        return None
