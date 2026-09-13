"""Bounded source-owner repair before any clip has purchased direction or media."""
from __future__ import annotations

import json

from pipeline.directing.prompts import DirectorInputError
from pipeline.directing.video_compile import _fixed, _json
from pipeline.production.board import canonical, digest


class ClipCapacityError(DirectorInputError):
    def __init__(self, floors):
        self.floors = floors
        super().__init__('Repaired clip still exceeds its renderer allowance: ' + '; '.join(
            row['clip_id'] + '=' + str(row['characters']) + ' characters, maximum ' + str(row['maximum']) for row in floors))


def _binding_authority(rows):
    # Explanations are prose. IDs, roles, pointers, variants and ordering remain
    # exact, including any future binding fields other than the explanation.
    return [{key: value for key, value in row.items() if key != 'reason'} for row in rows]


def validate_repair(task, lane):
    runtime = task['runtime_context']
    repair = runtime['clip_capacity_repair']
    previous = repair['previous_lane']['clip_intents']
    updated = lane['clip_intents']
    if (digest(repair['previous_lane']) != repair['previous_reference']['sha256']
            or len(previous) != len(updated)):
        raise DirectorInputError('Clip repair differs from the exact prior lane')
    maximum = max(row['maximum_characters'] for row in repair['profiles']) - 700
    floors = []
    for old, new in zip(previous, updated, strict=True):
        editable = {'required_start_facts', 'required_progression', 'required_end_facts', 'constraints', 'base_design', 'locks'}
        if {k: v for k, v in old.items() if k not in editable} != {k: v for k, v in new.items() if k not in editable}:
            raise DirectorInputError('Clip capacity repair changed locked target authority')
        if (_binding_authority(old['locks']) != _binding_authority(new['locks'])
                or _binding_authority(old['base_design']['references']) != _binding_authority(new['base_design']['references'])):
            raise DirectorInputError('Clip capacity repair changed lock or reference bindings')
        prose = {'start_condition', 'end_condition', 'performance', 'transition', 'references'}
        if 'camera_motion' in old['allowed_changes']:
            prose.add('camera_motion')
        if ({k: v for k, v in old['base_design'].items() if k not in prose}
                != {k: v for k, v in new['base_design'].items() if k not in prose}):
            raise DirectorInputError('Clip capacity repair changed frames, timing, dialogue or operation')
        projected = {'TARGET_CLIP': {'intent': new}, 'LOOK': {'snapshot': runtime['look_snapshots'][new['scene_id']]},
            'CATALOG': {'snapshot': runtime['catalog']}, 'STORY_SLICE': {'utterances': [
                {'utterance_id': source['object_id'], 'text': source['fields'].get('line', source['fields'].get('text')),
                    'speaker_id': source['fields'].get('speaker_id', source['fields'].get('speaker'))}
                for source in task['authored_sources'] if source['object_id'].startswith(('dlg_', 'spk_', 'dlgx_'))],
                'authored_sources': task['authored_sources']}}
        design = {**new['base_design'], 'look_snapshot_id': new['look_snapshot_id']}
        creative = {key: value for key, value in design.items() if key in
            ('start_condition', 'end_condition', 'camera_motion', 'performance', 'transition') and key not in new['allowed_changes']}
        count = len(_json({**_fixed(projected, design, []), 'creative_direction': creative}))
        if count > maximum:
            floors.append({'clip_id': new['clip_id'], 'characters': count, 'maximum': maximum})
    if floors:
        raise ClipCapacityError(floors)


async def _capacity_feedback(runtime, result):
    """Interpret a settled invalid proposal without another provider request."""
    if result.get('status') != 'needs_input' or not result.get('diagnostic_reference'):
        return None
    pending = await runtime.read(result['diagnostic_reference'], 'manifest')
    if (pending.get('format') != 'ms.director_pending/v1'
            or pending.get('provider_reason') != 'paid_response_validation_failed'):
        return None
    rows = await runtime.client.select_rows('morpheuswire_production_attempts', filters={
        'run_id': 'eq.' + runtime.identity['run_id'], 'id': 'eq.' + pending['attempt_id']})
    if len(rows) != 1 or rows[0]['status'] != 'complete' or rows[0]['purpose'] != 'semantic_replan':
        return None
    attempt = rows[0]
    request = await runtime.read(attempt['input_manifest'], 'manifest')
    if request.get('request_digest') != attempt['request_digest']:
        raise DirectorInputError('Capacity repair request differs from its settled identity')
    record = await runtime.read(request['input_reference'], 'manifest')
    prepared = json.loads(record['task_json'])['OWNER_REQUEST']
    artifact, raw = await runtime.cloud.read(project_id=runtime.identity['project_id'], user_id=runtime.identity['user_id'],
        artifact_id=attempt['artifact_id'], maximum_bytes=runtime.limits.images.max_total_bytes)
    if artifact.role != 'observation' or artifact.media_type != 'application/json':
        raise DirectorInputError('Capacity repair result requires its exact paid observation artifact')
    value = json.loads(raw)
    from pipeline.storyatom.contracts import contract_call
    receipt = (await contract_call({'operation': 'accept_clip_authoring', 'prepared': prepared, 'raw_response': _json(value)}))['result']
    if receipt['status'] != 'accepted':
        return None
    try:
        validate_repair(prepared['task'], receipt['result'])
    except ClipCapacityError as exc:
        return {'previous_failed_attempt_id': attempt['id'], 'rejected_proposal_reference': artifact.reference(),
            'rejected_proposal': receipt['result'], 'measured_floor_failures': exc.floors}
    return None


async def repair_capacity(runtime, prepared, error):
    from pipeline.directing.intent_authoring import prepare_claimed_production
    from pipeline.directing.video_routes import get_video_profile
    task = json.loads(prepared.assembled.task_json)
    reference = runtime.context['refs']['clip_lane']
    # The SQL transaction repeats this guard under the budget lock. Do not buy
    # a replan when any clip already has paid direction, media or acceptance.
    slots = (await runtime.clips.snapshot(**runtime.identity))['slots']
    if any(row.get('accepted_take_id') for row in slots):
        raise error
    attempts = await runtime.client.select_rows('morpheuswire_production_attempts',
        filters={'run_id': 'eq.' + runtime.identity['run_id']}, columns='target_id')
    targets = {row['clip_id'] for row in slots}
    if any(row['target_id'].split(':')[0] in targets for row in attempts):
        raise error
    repair = {'format': 'ms.clip_capacity_repair/v1', 'actor': 'machine', 'previous_reference': reference,
        'previous_lane': await runtime.read(reference, 'intent'), 'reason': str(error),
        'profiles': [{'request_profile_id': row['request_profile_id'],
            'maximum_characters': get_video_profile(row['request_profile_id']).prompt_max_characters}
            for row in task['EXECUTION']['operation_options'] if row.get('enabled') and row.get('eligibility') == 'eligible']}
    # Each next identity includes its settled failed predecessor. A cold worker
    # walks the same chain; SQL budget purpose caps are enforced on reservation.
    from pipeline.production.retry_policy import repair_retry_limit
    for _ in range(repair_retry_limit(runtime.context['plan'], purpose='semantic_replan') + 1):
        result = await prepare_claimed_production(runtime, clip_capacity_repair=repair)
        result['stage'] = 'clips'
        feedback = await _capacity_feedback(runtime, result)
        if feedback is None:
            return result
        repair = {**repair, **feedback}
    reason = 'Clip performance repair exhausted its authorized replan allowance; saved proposals remain available'
    reference = await runtime.put({'format': 'ms.clip_capacity_blocked/v1', 'reason': reason, 'repair': repair})
    return runtime.result('needs_input', stage='clips', reason=reason, diagnostic_reference=reference)


async def commit_repair(runtime, prepared, attempt, receipt):
    task = json.loads(prepared.assembled.task_json)['OWNER_REQUEST']['task']
    repair = task['runtime_context']['clip_capacity_repair']
    lane = await runtime.read(receipt['result_reference'], 'intent')
    validate_repair(task, lane)
    row = await runtime.runs.get(**runtime.identity)
    context = json.loads(canonical(row['context']))
    context['refs']['clip_lane'] = receipt['result_reference']
    context['prerequisites'] = await runtime.runs.validate_refs(project_id=runtime.identity['project_id'],
        user_id=runtime.identity['user_id'], revision_stamp=context['revision_stamp'], refs=context['refs'],
        current_revision_stamp=runtime.context['revision_stamp'],
        director_contract_version=context.get('director_contract_version'))
    context_reference = await runtime.put(context)
    receipt_value = await runtime.read(receipt['receipt_reference'], 'observation')
    provider_response = await runtime.read(attempt['response_manifest'], 'observation')
    result = await runtime.client.rpc('morpheuswire_replan_unrendered_clip_lane', {
        'p_run_id': runtime.identity['run_id'], 'p_owner_user_id': runtime.identity['user_id'],
        'p_expected_version': row['version'], 'p_previous_reference': repair['previous_reference'],
        'p_context': context, 'p_context_reference': context_reference, 'p_attempt_id': attempt['id'],
        'p_receipt_reference': receipt['receipt_reference'],
        'p_receipt_canonical': canonical(receipt_value).decode('utf-8'),
        'p_context_canonical': canonical(context).decode('utf-8'),
        'p_lane_canonical': canonical(lane).decode('utf-8'),
        'p_response_canonical': canonical(provider_response).decode('utf-8'),
        'p_slots': [{'clip_id': item['clip_id'], 'scene_id': item['scene_id'], 'required_frame_ids': item['required_frame_ids'],
            'intent_sha256': digest(item), 'intent_canonical': canonical(item).decode('utf-8')} for item in lane['clip_intents']],
        'p_job_id': runtime.fence['job_id'], 'p_fence_token': runtime.fence['fence_token'],
        'p_fence_version': runtime.fence['fence_version']})
    runtime.context.update(result['context'], context_version=result['version'], context_reference=result['context_reference'])
    runtime.context['revision_stamp'] = task['runtime_context']['revision_stamp']
    runtime.clip_capacity_repair = None
    return runtime.result('repair_ready', stage='clips', reason='Clip performance shortened within the accepted plan')
