"""Video direction checks for Morpheus-selected generated frame moments."""
from __future__ import annotations

import json

from pipeline.directing.prompts import DirectorInputError


CONTRACT = 'morpheus.selected_moment_video/v1'


def validate_decision(prepared, decision: dict) -> dict:
    task = json.loads(prepared.assembled.task_json)
    if task['CALL'].get('selected_moment_video_contract') != CONTRACT:
        raise DirectorInputError('Video input does not declare the selected-moment authority contract')
    if not isinstance(decision, dict) or not isinstance(decision.get('selection'), dict):
        raise DirectorInputError('Video direction must include one offered renderer selection')
    envelope = decision.get('envelope')
    if not isinstance(envelope, dict) or envelope.get('agent_role') != 'video_director' or envelope.get('status') != 'ready':
        raise DirectorInputError('Only a ready Video Director decision can dispatch a clip')
    result = envelope.get('result')
    if not isinstance(result, dict):
        raise DirectorInputError('Video direction result must be an object')
    if task['CALL'].get('director_contract_version'):
        from pipeline.directing.contract_version import require_same_version
        require_same_version(task['CALL'], task['TARGET_CLIP']['intent'], decision, envelope, result)
    candidates = task['CALL'].get('available_video_moments')
    if not isinstance(candidates, list) or not candidates:
        raise DirectorInputError('Video direction has no completed generated moments to select')
    by_decision = {row['decision_id']: row for row in candidates}
    selected = result.get('selected_frame_ids')
    if (not isinstance(selected, list) or not selected
            or any(not isinstance(value, str) or value not in by_decision for value in selected)
            or len(selected) != len(set(selected))):
        raise DirectorInputError('Video direction must select distinct available Morpheus moment decision IDs')
    bindings = result.get('references')
    if not isinstance(bindings, list) or not bindings:
        raise DirectorInputError('Video direction must bind at least one generated moment artifact')
    required_fields = {'operation', 'selected_frame_ids', 'references', 'target_duration_ms', 'duration_reason', 'revision',
        'start_condition', 'end_condition', 'camera_motion', 'performance', 'transition', 'preserve',
        'change', 'authored_intent'}
    if not required_fields.issubset(result):
        raise DirectorInputError('Video direction omitted required creative or provider-bound fields')
    selected_artifacts = {by_decision[value]['artifact_reference']['artifact_id'] for value in selected}
    actual = {item.artifact.artifact_id: item for item in prepared.attachments}
    for binding in bindings:
        if not isinstance(binding, dict) or binding.get('artifact_id') not in selected_artifacts:
            raise DirectorInputError('Video reference must use an artifact from a selected generated moment')
        image = actual.get(binding['artifact_id'])
        if image is not None and binding.get('role') not in image.allowed_reference_roles:
            raise DirectorInputError('Video reference role or artifact is outside the prepared moment inputs')
    selection = decision['selection']
    if selection.get('visual_input_mode') not in {'single_frame', 'reference_set'} or selection.get('board_artifact_id') is not None:
        raise DirectorInputError('Video renderer inputs must be selected clean generated moments, not a storyboard board')
    options = task['EXECUTION'].get('operation_options') or []
    matches = [row for row in options if row.get('request_profile_id') == selection.get('request_profile_id')
        and row.get('route_id') == selection.get('route_id') and row.get('enabled') is True
        and row.get('eligibility') == 'eligible']
    if len(matches) != 1:
        raise DirectorInputError('Video route must match one enabled frozen executor capability')
    if result.get('operation') != matches[0]['capability'].get('operation'):
        raise DirectorInputError('Video operation differs from the selected renderer capability')
    if matches[0]['capability'].get('allowed_resolutions') != ['480p']:
        raise DirectorInputError('Video route must preserve the installed 480p production ceiling')
    duration = result.get('target_duration_ms')
    if type(duration) is not int or duration < 1:
        raise DirectorInputError('Video direction must include a positive integer target duration')
    if not isinstance(result.get('duration_reason'), str) or not result['duration_reason'].strip():
        raise DirectorInputError('Video direction must explain its duration choice')
    authored_duration = task['TARGET_CLIP']['intent'].get('target_duration_ms')
    if not task['CALL'].get('director_contract_version') and type(authored_duration) is int and duration != authored_duration:
        raise DirectorInputError('Video direction cannot change the authored clip duration')
    intent = task['TARGET_CLIP']['intent']
    if (intent.get('format') == 'morpheus.video_assignment/v1'
            and intent.get('duration_authority', {}).get('mode') == 'fixed'
            and duration != intent.get('base_design', {}).get('target_duration_ms')):
        raise DirectorInputError('Video direction cannot change the fixed Morpheus duration')
    if result.get('revision') != task['CALL']['context_manifest'].get('revision'):
        raise DirectorInputError('Video direction revision differs from its frozen context')
    selected_positions = [by_decision[value].get('position') for value in selected]
    if any(type(value) is not int for value in selected_positions) or selected_positions != sorted(set(selected_positions)):
        raise DirectorInputError('Selected frame moments must retain their exact chronological order')
    if task['CALL'].get('director_contract_version'):
        from pipeline.directing.reference_bindings import validate_selected_bindings
        validate_selected_bindings(task['CALL'], bindings)
    return decision
