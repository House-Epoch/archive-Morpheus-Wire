"""Explicit, saved-request opt-in to Story Atom's source-owned composition."""
from pipeline.directing.contract_version import version_fields
from pipeline.storyatom.contracts import contract_call

POLICY = 'storyatom.director_content/v1'


def content_policy(task: dict) -> bool:
    from pipeline.directing.prompts import DirectorInputError
    call = task['CALL']
    if 'direction_content_contract' not in call:
        return False
    if call['direction_content_contract'] != POLICY or not call.get('director_contract_version'):
        raise DirectorInputError('Unsupported Director content contract')
    return True


async def prepare_content(task: dict, *, kind: str) -> None:
    if not content_policy(task):
        return
    call = task['CALL']
    target = task['TARGET_FRAME' if kind == 'frame' else 'TARGET_CLIP']
    context = {
        'intent': target['intent'], 'context': call['context_manifest'],
        'decision_id': call['decision_id'], 'binding_ids': call['reference_binding_ids'],
        'pinned_references': target.get('pinned_references'), **version_fields(call),
    }
    if kind == 'video':
        context.update(operation_options=task['EXECUTION']['operation_options'],
                       media=task['MEDIA']['artifacts'], boards=task['BOARDS'].get('manifests', []),
                       continuity=task['CONTINUITY'])
    content = (await contract_call({'operation': 'prepare_direction_content', 'context': {
        'kind': kind, 'context': context, 'policy': POLICY}}))['result']
    task['EXECUTION']['direction_content'] = content
    task['EXECUTION']['director_response_schema'] = content['response_schema']


async def compose_content(task: dict, decision: dict) -> dict:
    import json
    from pipeline.directing.prompts import DirectorInputError
    content = task['EXECUTION'].get('direction_content')
    if not isinstance(content, dict):
        raise DirectorInputError('Director content policy requires its frozen prepared contract')
    raw_response = json.dumps(decision, ensure_ascii=False, separators=(',', ':'), allow_nan=False)
    result = (await contract_call({'operation': 'compose_direction_content', 'prepared': content,
        'raw_response': raw_response
    }))['result']
    if not isinstance(result, dict) or not isinstance(result.get('decision'), dict):
        raise DirectorInputError('Story Atom returned an invalid composed direction receipt')
    receipt = {key: result[key] for key in (
        'format', 'policy', 'prepared_sha256', 'raw_response_sha256',
        'decision_sha256', 'composed_pointers'
    ) if key in result}
    if set(('format', 'policy', 'prepared_sha256', 'raw_response_sha256',
            'decision_sha256', 'composed_pointers')) - receipt.keys():
        raise DirectorInputError('Story Atom returned an incomplete composed direction receipt')
    task['EXECUTION']['direction_content_receipt'] = receipt
    return result['decision']
