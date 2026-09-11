"""Machine look decisions bound to a settled owner response and cloud drafts.

No provider submission or synthetic human approval occurs here. The original
provider text is revalidated before a separate machine verdict is journaled.
"""
from __future__ import annotations

import json
from uuid import UUID, uuid5

from pipeline.directing.prompts import DirectorInputError
from pipeline.production.board import canonical, digest
from pipeline.production.budget import ProductionBudget
from pipeline.storyatom.contracts import contract_call


async def _document(runtime, reference, role):
    artifact, raw = await runtime.cloud.read(**{
        key: runtime.identity[key] for key in ('project_id', 'user_id')},
        artifact_id=reference['artifact_id'], maximum_bytes=runtime.limits.images.max_total_bytes)
    if artifact.reference() != reference or artifact.role != role or artifact.media_type != 'application/json':
        raise DirectorInputError('Machine look evidence differs from its exact cloud identity')
    return json.loads(raw), raw.decode('utf-8')


async def verify_machine_look(runtime, candidate, bible):
    from pipeline.directing.intent_authoring import PaidStoryOwner

    try:
        attempt_id = str(UUID(candidate.get('owner_attempt_id', '')))
    except (ValueError, TypeError, AttributeError) as exc:
        raise DirectorInputError('Automatic look recovery requires the immutable original owner attempt identity') from exc
    rows = await runtime.client.select_rows('morpheuswire_production_attempts', filters={
        'id': 'eq.' + attempt_id, 'run_id': 'eq.' + runtime.identity['run_id'], 'limit': '2'})
    if (len(rows) != 1 or rows[0].get('id') != attempt_id
            or rows[0].get('run_id') != runtime.identity['run_id']
            or rows[0].get('status') != 'complete' or rows[0].get('outcome') != 'delivered'
            or rows[0].get('category') != 'agent'):
        raise DirectorInputError('Machine look review requires the exact settled owner attempt')
    attempt = rows[0]
    owner = PaidStoryOwner(runtime.client, transport=None, limits=runtime.limits.images,
        namespace=runtime.cloud.namespace)
    prepared, _ = await owner._restore(runtime.identity['project_id'], runtime.identity['user_id'], attempt)
    request = json.loads(prepared.assembled.task_json)['OWNER_REQUEST']
    bound = request['task']['runtime_context']
    if (request.get('phase') != 'visuals' or attempt['target_id'] != request['request_id'] + ':owner'
            or bound['bible_id'] != candidate['target_id']
            or bound['revision_stamp'] != candidate['revision_stamp']
            or bound['catalog_draft_reference'] != candidate['catalog_reference']):
        raise DirectorInputError('Machine look owner input belongs to a different frozen draft')
    paid_request, request_text = await _document(runtime, attempt['input_manifest'], 'manifest')
    _, input_text = await _document(runtime, paid_request['input_reference'], 'manifest')
    response, response_text = await _document(runtime, attempt['response_manifest'], 'observation')
    if (response.get('status') != 'completed' or response.get('id') != attempt.get('provider_request_id')
            or response.get('model') != attempt['tariff_snapshot']['model']):
        raise DirectorInputError('Machine look requires the original successful provider response')
    texts = [part.get('text') for item in response.get('output', []) if isinstance(item, dict)
        and item.get('type') == 'message' and item.get('role') == 'assistant' and isinstance(item.get('content'), list)
        for part in item['content'] if isinstance(part, dict) and part.get('type') == 'output_text']
    if len(texts) != 1 or not isinstance(texts[0], str):
        raise DirectorInputError('Machine look requires one exact archived owner response text')
    receipt, receipt_text = await _document(runtime, candidate['receipt_reference'], 'observation')
    verified = (await contract_call({'operation': 'accept_visual_development',
        'prepared': request, 'raw_response': texts[0]}))['result']
    if receipt != verified or (receipt.get('result') or receipt.get('draft_result')) != bible:
        raise DirectorInputError('Machine look receipt or draft differs from the revalidated paid response')
    artifact, raw = await runtime.cloud.read(project_id=runtime.identity['project_id'],
        user_id=runtime.identity['user_id'], artifact_id=attempt['artifact_id'],
        maximum_bytes=runtime.limits.images.max_total_bytes)
    if artifact.role != 'observation' or artifact.media_type != 'application/json' or json.loads(raw) != json.loads(texts[0]):
        raise DirectorInputError('Machine look settlement belongs to a different paid envelope')
    return {'receipt': receipt, 'receipt_text': receipt_text, 'response_text': response_text,
        'request_text': request_text, 'input_text': input_text, 'attempt_id': attempt_id}


async def record_machine_look(runtime, row, candidate, proof, checked, capacity, bible, promoted_refs,
                              classification=None):
    candidate_value, candidate_text = await _document(runtime, row['candidate_reference'], 'manifest')
    if candidate_value != candidate:
        raise DirectorInputError('Machine look candidate changed before its decision')
    accept = checked['valid'] and not capacity['blocked'] and not bible['unresolved_decisions']
    if accept != bool(promoted_refs):
        raise DirectorInputError('Machine look promotion must match its complete validation result')
    draft, draft_text = await _document(runtime, candidate['visual_bible_reference'], 'look')
    if draft != bible:
        raise DirectorInputError('Machine look draft changed before its decision')
    promoted_text = {}
    if promoted_refs:
        promoted_text = {
            'visual_bible': (await _document(runtime, promoted_refs['visual_bible'], 'look'))[1],
            'catalog': (await _document(runtime, promoted_refs['catalog'], 'catalog'))[1],
            'looks': {scene: (await _document(runtime, ref, 'look'))[1]
                for scene, ref in promoted_refs['looks'].items()}}
    verdict = {'format': 'ms.machine_look_verdict/v1',
        'verdict_id': str(uuid5(UUID(runtime.identity['run_id']), 'machine-look:' + digest(row['candidate_reference']))),
        'run_id': runtime.identity['run_id'], 'project_id': runtime.identity['project_id'],
        'owner_user_id': runtime.identity['user_id'], 'stage': 'look', 'target_id': candidate['target_id'],
        'revision_stamp': candidate['revision_stamp'], 'candidate_reference': row['candidate_reference'],
        'receipt_reference': candidate['receipt_reference'], 'owner_attempt_id': proof['attempt_id'],
        'policy': 'automatic_clear', 'decision': 'accept' if accept else 'repair',
        'actor': 'machine', 'reviewer_user_id': None,
        'reason': ('The exact paid visual draft preserves its supplied references and passes semantic and renderer checks.'
            if accept else 'Repair the recorded semantic, renderer-capacity or unresolved visual constraints within the approved limits; preserve the complete creative brief and locks.'),
        'look_preflight': checked, 'renderer_capacity': capacity,
        'unresolved_decisions': bible['unresolved_decisions'], 'promoted_refs': promoted_refs,
        'repair_causes': (classification or {}).get('repair_causes') or [],
        'repairability': (classification or {}).get('repairability')}
    reference = await runtime.put(verdict, 'observation')
    result = await runtime.client.rpc('morpheuswire_record_machine_look_verdict', {
        **ProductionBudget._ids(runtime.identity['run_id'], runtime.identity['user_id']),
        'p_verdict_id': verdict['verdict_id'], 'p_candidate_reference': row['candidate_reference'],
        'p_candidate_canonical': candidate_text, 'p_receipt_reference': candidate['receipt_reference'],
        'p_receipt_canonical': proof['receipt_text'], 'p_owner_response_canonical': proof['response_text'],
        'p_owner_request_canonical': proof['request_text'], 'p_owner_input_canonical': proof['input_text'],
        'p_visual_bible_canonical': draft_text, 'p_promoted_canonical': promoted_text,
        'p_owner_attempt_id': proof['attempt_id'], 'p_verdict_reference': reference,
        'p_verdict_canonical': canonical(verdict).decode('utf-8'),
        **{'p_' + key: value for key, value in runtime.fence.items()}})
    if result.get('id') != verdict['verdict_id'] or result.get('verdict') != verdict or result.get('verdict_reference') != reference:
        raise DirectorInputError('Durable machine look verdict differs from verified evidence')
    return result
