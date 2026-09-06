"""Mechanical frame decision checks against the images actually delivered."""
from __future__ import annotations

import json

from pipeline.directing.media import PreparedImageDirector
from pipeline.directing.prompts import DirectorInputError
from pipeline.storyatom.contracts import contract_call


async def validate_image_direction(prepared: PreparedImageDirector, envelope: dict) -> dict:
    task = json.loads(prepared.assembled.task_json)
    await contract_call({'operation': 'direction', 'envelope': envelope, 'context': {
        'intent': task['TARGET_FRAME']['intent'], 'context': task['CALL']['context_manifest'],
        'decision_id': task['CALL']['decision_id'], 'binding_ids': task['CALL']['reference_binding_ids'],
        'pinned_references': task['TARGET_FRAME'].get('pinned_references')}})
    if envelope['agent_role'] != 'image_director' or envelope['status'] != 'ready':
        raise DirectorInputError('Only a ready image director decision can produce an accepted take')
    result = envelope['result']
    attached = {item.artifact.artifact_id: item for item in prepared.attachments}
    if not set(result['observed_artifact_ids']).issubset(attached):
        raise DirectorInputError('Direction claims to observe an image absent from its actual input')
    for binding in result['references']:
        item = attached.get(binding['artifact_id'])
        if (item is None or binding['role'] not in item.allowed_reference_roles
                or binding['variant_id'] is not None and binding['variant_id'] not in item.source_ids):
            raise DirectorInputError('Direction selected an image or role absent from its actual input')
    if result['base_artifact_id'] is not None and result['base_artifact_id'] not in attached:
        raise DirectorInputError('Edit or reuse requires its exact attached base image')
    return result


async def validate_video_direction(prepared, decision: dict) -> dict:
    """Keep route selection and direction together through the shared boundary."""
    from pipeline.directing.prompts import VIDEO_RELEASE
    if prepared.assembled.prompt_release != VIDEO_RELEASE:
        raise DirectorInputError('Video tool decisions require their exact v2 prompt release')
    task = json.loads(prepared.assembled.task_json)
    await contract_call({'operation': 'video_direction', 'decision': decision, 'context': {
        'intent': task['TARGET_CLIP']['intent'], 'context': task['CALL']['context_manifest'],
        'decision_id': task['CALL']['decision_id'], 'binding_ids': task['CALL']['reference_binding_ids'],
        'operation_options': task['EXECUTION']['operation_options'],
        'media': task['MEDIA']['artifacts'], 'boards': task['BOARDS'].get('manifests', []),
        'continuity': task['CONTINUITY'],
        'pinned_references': task['TARGET_CLIP'].get('pinned_references')}})
    if decision['envelope']['status'] != 'ready':
        raise DirectorInputError('Only a ready video tool decision can dispatch a clip')
    return decision
