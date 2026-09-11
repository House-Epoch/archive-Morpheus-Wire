"""Expose only the known, settled coverage truncation recovery."""
import json
from pipeline.production.artifacts import ArtifactError
from pipeline.production.coverage_output import truncated_coverage


async def saved_coverage_output(runs, *, project_id, user_id, run, job, result, detail):
    targets = {'authoring_coverage', 'authoring_coverage_sequential_v1'}
    if (run.get('status') != 'pending_preparation' or result.get('stage') != 'prepare'
            or job.get('job_key') != 'production_prepare' or job.get('status') != 'error'
            or result.get('run_id') != run['run_id'] or result.get('target_id') not in targets
            or detail.get('target_id') != result['target_id']
            or detail.get('format') != 'ms.director_pending/v1' or detail.get('reason') != 'needs_input'
            or detail.get('provider_reason') != 'paid_response_validation_failed'):
        return None
    try:
        rows = await runs.client.select_rows('morpheuswire_production_attempts', filters={
            'run_id': 'eq.' + run['run_id'], 'id': 'eq.' + detail['attempt_id'], 'limit': '2'})
        if len(rows) != 1 or not rows[0].get('response_manifest'):
            return None
        attempt = rows[0]
        budget = await runs.budget.snapshot(project_id=project_id, user_id=user_id, run_id=run['run_id'])
        if (budget['state'] != 'authorized' or attempt['category'] != 'agent'
                or attempt['revision_stamp'] != run['context']['revision_stamp']
                or budget['revision_stamp'] != attempt['revision_stamp']
                or attempt['artifact_id'] != detail['output_reference']['artifact_id']):
            return None
        paid = await runs._json(project_id, user_id, attempt['input_manifest'], 'manifest')
        supplied = await runs._json(project_id, user_id, paid['input_reference'], 'manifest')
        response = await runs._json(project_id, user_id, attempt['response_manifest'], 'observation')
        if truncated_coverage(budget['plan'], json.loads(supplied['task_json'])['OWNER_REQUEST'], attempt, response):
            return {'message': 'The saved coverage response reached its old output limit. Resume makes one bounded repair with room for the complete plan under your existing spending authorization.',
                'resolution': {'action': 'resume_authorized_coverage_repair', 'stage': 'prepare'}}
    except (KeyError, TypeError, ValueError, ArtifactError):
        return None
    return None
