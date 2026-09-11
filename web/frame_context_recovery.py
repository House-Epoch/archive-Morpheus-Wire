"""Read-only recovery for the verified pre-purchase look-lock projection defect."""
from pipeline.production.artifacts import ArtifactError


async def saved_frame_context(runs, *, project_id, user_id, run, job, result, detail):
    if (run.get('status') != 'ready' or job.get('job_key') != 'frame_generation' or job.get('status') != 'error'
            or result.get('run_id') != run['run_id'] or result.get('stage') != 'frames'
            or detail.get('format') != 'ms.director_runtime_diagnostic/v1'
            or detail.get('run_id') != run['run_id'] or detail.get('stage') != 'frames'
            or detail.get('error_type') != 'HandoffContractError'
            or detail.get('message') != 'UNKNOWN_SOURCE_ID at /locks'
            or detail.get('revision_stamp') != run['context']['revision_stamp']
            or not any(site.get('function') == '_prepare_target' and site.get('path') == 'pipeline/directing/runtime.py'
                for site in detail.get('failure_details', {}).get('call_sites', []))):
        return None
    budget = await runs.budget.snapshot(project_id=project_id, user_id=user_id, run_id=run['run_id'])
    if budget.get('state') != 'authorized' or budget.get('revision_stamp') != detail['revision_stamp']:
        return None
    attempts = await runs.client.select_rows('morpheuswire_production_attempts', filters={
        'run_id': 'eq.' + run['run_id'], 'limit': '101'}, columns='category,target_id')
    if len(attempts) > 100 or any(row['category'] != 'agent' or not row['target_id'].endswith(':owner') for row in attempts):
        return None
    try:
        refs = run['context']['refs']
        coverage = await runs._json(project_id, user_id, refs['coverage'], 'intent')
        graph = await runs._json(project_id, user_id, refs['graph'], 'graph')
        if coverage['coverage_revision'] != detail['revision_stamp']['coverage_revision']:
            return None
        known = {node['cid'] for node in graph['nodes']}
        looks = {scene: await runs._json(project_id, user_id, ref, 'look') for scene, ref in refs['looks'].items()}
        found = False
        for intent in coverage['frame_intents']:
            look = looks[intent['scene_id']]
            if look['snapshot_id'] != intent['look_snapshot_id'] or look['look_revision'] != detail['revision_stamp']['look_revision']:
                return None
            for lock in intent['locks']:
                if lock['source_id'] == look['snapshot_id'] and lock['pointer'] == '/look_snapshot_id':
                    found = True
                elif lock['source_id'] not in known:
                    return None
        if found:
            return {'message': 'The approved look binding is now supported by frame preparation. Resume from the saved coverage; no frame has been purchased.',
                'resolution': {'action': 'resume_verified_frame_context', 'stage': 'frames'}}
    except (KeyError, TypeError, ValueError, ArtifactError):
        return None
    return None
