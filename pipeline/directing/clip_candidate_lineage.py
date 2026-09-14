"""Recover a candidate's exact paid prompt-rewrite identity, never its media."""
from uuid import UUID, uuid5

from pipeline.directing.prompts import DirectorInputError
from pipeline.production.spend_envelope import plan_contract_repair_call_cap


async def recover(runtime, row, candidate):
    acceptance = candidate['acceptance']
    actual = await runtime.client.select_rows('morpheuswire_production_attempts', filters={
        'run_id': 'eq.' + runtime.identity['run_id'], 'category': 'eq.agent',
        'target_id': 'eq.' + candidate['target_id'] + ':director', 'status': 'eq.complete',
        'outcome': 'eq.delivered', 'artifact_id': 'eq.' + acceptance['direction_reference']['artifact_id']})
    if len(actual) != 1:
        raise DirectorInputError('Clip candidate needs its exact settled director output')
    actual = actual[0]
    if actual['id'] == acceptance['director_attempt_id']:
        return row, candidate
    wrapper = await runtime.read(actual['input_manifest'], 'manifest')
    if (actual['revision_stamp'] != candidate['revision_stamp'] or actual.get('actual_micro_usd') is None
            or not actual.get('provider_request_id') or wrapper.get('input_reference') != acceptance['input_reference']):
        raise DirectorInputError('Rewritten clip direction differs from its paid input')
    cursor = actual['id']
    for _ in range(plan_contract_repair_call_cap(runtime.context['plan'])):
        links = await runtime.client.select_rows('morpheuswire_clip_director_rewrites',
            filters={'attempt_id': 'eq.' + cursor, 'limit': '1'})
        if len(links) != 1:
            break
        if cursor == actual['id'] and links[0]['input_reference'] != acceptance['input_reference']:
            raise DirectorInputError('Clip rewrite registration differs from its candidate input')
        cursor = links[0]['predecessor_id']
        if cursor == acceptance['director_attempt_id']:
            break
    if cursor != acceptance['director_attempt_id']:
        raise DirectorInputError('Clip candidate has no registered paid rewrite lineage')
    suffix = 'director-lineage:' + actual['id']
    repaired = {**candidate, 'acceptance': {**acceptance, 'director_attempt_id': actual['id'],
        'acceptance_id': str(uuid5(UUID(acceptance['acceptance_id']), suffix))},
        'lineage_recovery': {'actor': 'machine', 'prior_candidate_reference': row['candidate_reference'],
            'reason': 'Bind the exact already-paid prompt rewrite; media and observations are unchanged.'}}
    reference = await runtime.put(repaired)
    review_id = str(uuid5(UUID(row['id']), suffix))
    await runtime.runs.publish_review(**runtime.identity, **runtime.fence, review_id=review_id,
        stage='clips', target_id=candidate['target_id'], revision_stamp=candidate['revision_stamp'],
        candidate_reference=reference)
    return {**row, 'id': review_id, 'candidate_reference': reference}, repaired
