"""Explicit, saved-request opt-in to Story Atom's source-owned composition."""
from pipeline.directing.contract_version import version_fields
from pipeline.storyatom.contracts import contract_call

POLICY = 'storyatom.director_content/v1'
# Server composes assigned identities and locked design fields. The agent
# authors the creative decision and the painter prompt; it does not have to
# restate frozen ids to be allowed to run.
ASSIGNED_POLICY = 'storyatom.director_content/v2'
_POLICIES = frozenset({POLICY, ASSIGNED_POLICY})


def content_policy(task: dict) -> bool:
    from pipeline.directing.prompts import DirectorInputError
    call = task['CALL']
    if 'direction_content_contract' not in call:
        return False
    if call['direction_content_contract'] not in _POLICIES or not call.get('director_contract_version'):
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
        'kind': kind, 'context': context, 'policy': call['direction_content_contract']}}))['result']
    task['EXECUTION']['direction_content'] = content
    task['EXECUTION']['director_response_schema'] = content['response_schema']


def _lift_renderer_prompt(decision: dict) -> tuple[dict, object]:
    """Keep the Morpheus painter prompt out of Story Atom's schema.

    FrameDirection forbids additional properties. The agent still writes
    renderer_prompt; Morpheus submits it and Story Atom never validates it.
    """
    from copy import deepcopy
    value = deepcopy(decision)
    envelope = value.get('envelope') if isinstance(value.get('envelope'), dict) else value
    result = envelope.get('result') if isinstance(envelope, dict) else None
    prompt = None
    if isinstance(result, dict) and 'renderer_prompt' in result:
        prompt = result.pop('renderer_prompt')
    return value, prompt


def _restore_renderer_prompt(decision: dict, prompt, *, kind: str) -> None:
    if prompt is None:
        return
    envelope = decision if kind == 'frame' else decision.get('envelope') if isinstance(decision, dict) else None
    result = envelope.get('result') if isinstance(envelope, dict) else None
    if isinstance(result, dict):
        result['renderer_prompt'] = prompt


async def compose_content(task: dict, decision: dict) -> dict:
    import json
    from pipeline.directing.prompts import DirectorInputError
    content = task['EXECUTION'].get('direction_content')
    if not isinstance(content, dict):
        raise DirectorInputError('Director content policy requires its frozen prepared contract')
    stripped, renderer_prompt = _lift_renderer_prompt(decision)
    raw_response = json.dumps(stripped, ensure_ascii=False, separators=(',', ':'), allow_nan=False)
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
    composed = result['decision']
    _restore_renderer_prompt(composed, renderer_prompt, kind=content.get('kind') or 'frame')
    return composed
