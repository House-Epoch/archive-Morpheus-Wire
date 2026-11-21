"""Two typed source-owner stages for planning and performing accepted coverage.

Existing W10 clocks are preserved independently of obsolete frame handles.
New timing is authored by the performance owner, never by a compiler heuristic.
"""
import hashlib
import json
from copy import deepcopy
from decimal import Decimal
from pathlib import Path

from jsonschema import Draft202012Validator

from storyatom.package.director_context import _source

from . import ContractError, digest, require, schema, validate
from .intent_authoring import _strict_object
from .production_authoring import _intent_locks, _manifest, _source_context
from .director_semantics import VERSION, contract_type, selected_version, validate_duration_choice, duration_range_intersects

FORMAT = 'storyatom.clip_authoring/v1'
PLAN_FORMAT = 'storyatom.clip_plan/v1'
PROMPT = Path(__file__).resolve().parents[2] / 'agent_prompts/shared_context/ms_clip_authoring.md'


def plan_schema(director_contract_version=None):
    from . import director_v2_schema
    contract_type("ClipIntent", director_contract_version)
    source = director_v2_schema() if director_contract_version else schema()
    identity = {'type': 'string', 'minLength': 1}
    identities = {'type': 'array', 'uniqueItems': True, 'items': identity}
    fields = {key: identity for key in ('clip_id', 'delivery_plan_id', 'scene_id', 'lane_id', 'narrative_purpose')}
    fields.update(frame_ids={**identities, 'minItems': 1}, chr_ids={**identities, 'minItems': 1}, utterance_ids=identities,
        target_duration_ms={'type': 'integer', 'minimum': 1}, existing_clock_id={'anyOf': [identity, {'type': 'null'}]})
    if director_contract_version:
        fields['duration_authority'] = {'$ref': '#/$defs/DurationAuthorityV2'}
    props = {'format': {'const': 'storyatom.clip_plan/v2' if director_contract_version else PLAN_FORMAT}, 'plan_id': identity,
        'revision_stamp': {'$ref': '#/$defs/RevisionStamp'}, 'coverage_sha256': {'type': 'string', 'pattern': '^[a-f0-9]{64}$'},
        'clips': {'type': 'array', 'minItems': 1, 'items': {'type': 'object', 'additionalProperties': False,
            'properties': fields, 'required': list(fields)}}}
    if director_contract_version:
        props['director_contract_version'] = {'const': VERSION}
    return {'$schema': source['$schema'], '$defs': source['$defs'], 'type': 'object',
        'additionalProperties': False, 'properties': props, 'required': list(props)}


def _output_schema(phase, director_contract_version=None):
    from . import director_v2_schema
    source = director_v2_schema() if director_contract_version else schema()
    result = plan_schema(director_contract_version) if phase == 'clip_planning' else {'type': 'object', 'additionalProperties': False,
        'properties': {'format': {'const': 'morpheus.clip_lane/v2' if director_contract_version else 'morpheus.clip_lane/v1'},
            'clip_intents': {'type': 'array', 'minItems': 1, 'items': {'$ref': '#/$defs/' + contract_type('ClipIntent', director_contract_version)}}},
        'required': ['format', 'clip_intents']}
    if director_contract_version and phase != 'clip_planning':
        result['properties']['director_contract_version'] = {'const': VERSION}
        result['required'].append('director_contract_version')
    props = {'request_id': {'type': 'string', 'minLength': 1}, 'status': {'enum': ['ready', 'needs_context', 'needs_replan', 'blocked']},
        'result': {'anyOf': [result, {'type': 'null'}]}, 'missing_ids': {'type': 'array', 'uniqueItems': True, 'items': {'type': 'string'}},
        'errors': {'type': 'array', 'items': {'$ref': '#/$defs/Issue'}}, 'decision_summary': {'type': 'string', 'minLength': 1}}
    return {'$schema': source['$schema'], '$defs': source['$defs'], 'type': 'object', 'additionalProperties': False,
        'properties': props, 'required': list(props), 'allOf': [{'if': {'properties': {'status': {'const': 'ready'}}},
            'then': {'properties': {'result': result, 'missing_ids': {'maxItems': 0}, 'errors': {'maxItems': 0}}},
            'else': {'properties': {'result': {'type': 'null'}, 'errors': {'minItems': 1}}}}]}


def _clocks(nodes):
    result, utterance_owners = [], set()
    for node in nodes:
        planner = node.fields.get('video_clip_plan_v2')
        if not planner:
            continue
        require(not node.stale, 'STALE_VIDEO_CLOCK', '/video_clip_plan_v2', 'repair the old clip timing through its owner before reusing it')
        acting = node.fields.get('video_acting_plan_v2')
        require(isinstance(acting, dict) and isinstance(acting.get('dialogue_ownership'), list)
            and not acting.get('findings'), 'VIDEO_PERFORMANCE_REQUIRED', '/video_acting_plan_v2', 'existing clocks need complete authored timing before replanning')
        for clip in planner['clips']:
            require(type(clip['primary_duration_s']) is int and clip['primary_duration_s'] > 0
                and clip['extension_budget_s'] == 0, 'CLOCK_AUTHORIZATION_REQUIRED', '/existing_clocks', 'existing extension timing needs explicit source-owner replan')
            rows = [row for row in acting['dialogue_ownership'] if row['clip_id'] == clip['clip_id']]
            require(all(row['segment'] == 'primary' for row in rows + clip['speech'])
                and [row['dialogue_id'] for row in rows] == [row['dialogue_id'] for row in clip['speech']],
                'TIMING_CONFLICT', '/existing_clocks', 'existing planner and performance ownership must agree')
            timing = []
            duration = clip['primary_duration_s'] * 1000
            for row in rows:
                require(type(row.get('start_s')) in (int, float) and type(row.get('end_s')) in (int, float),
                        'TIMING_CONFLICT', '/existing_clocks', 'authored timing must contain numeric seconds')
                start, end = Decimal(str(row['start_s']))*1000, Decimal(str(row['end_s']))*1000
                require(start.is_finite() and end.is_finite() and start == int(start) and end == int(end)
                    and 0 <= start < end <= duration, 'TIMING_CONFLICT', '/existing_clocks', 'exact original milliseconds must fit the authored clock')
                require(row['dialogue_id'] not in utterance_owners, 'DIALOGUE_DUPLICATE', '/existing_clocks', 'existing utterance is assigned to more than one clock')
                utterance_owners.add(row['dialogue_id'])
                timing.append({'utterance_id': row['dialogue_id'], 'start_ms': int(start), 'end_ms': int(end), 'delivery': row['delivery']})
            result.append({'clock_id': clip['clip_id'], 'scene_id': planner['container_id'], 'duration_ms': duration,
                'original_frame_ids': [frame['frame_id'] for frame in clip['frames']], 'dialogue_timing': timing,
                'source_object_id': node.cid})
    require(len(result) == len({row['clock_id'] for row in result}), 'AMBIGUOUS_CLOCK', '/existing_clocks', 'existing clock identities must be unique')
    return result


def prepare_clip_authoring(*, projected_graph, source_text, source_grid, runtime_context):
    runtime = deepcopy(runtime_context)
    version = selected_version(runtime)
    require(runtime['phase'] in ('clip_planning', 'clip_performance'), 'WRONG_OWNER', '/phase', 'clip planner or performance stage required')
    nodes, required = _source_context(projected_graph, source_text, source_grid, runtime)
    for kind, key in [('BudgetPlan', 'budget_plan'), ('EntityCatalog', 'catalog'), ('CoveragePlan', 'coverage_plan')]:
        validate(contract_type(kind, version) if kind == 'CoveragePlan' else kind, runtime[key])
    revision, coverage = runtime['revision_stamp'], runtime['coverage_plan']
    require(coverage['coverage_revision'] == revision['coverage_revision']
        and coverage['budget_revision'] == runtime['budget_plan']['budget_revision'] == revision['budget_revision']
        and not coverage['unmet_required_chr_ids'], 'STALE_CONTEXT', '/coverage_plan', 'complete accepted coverage at authorized revisions required')
    accepted = runtime['accepted_frames']
    require([row['frame_id'] for row in accepted] == [frame['frame_id'] for frame in coverage['frame_intents']],
            'FRAME_PARTITION', '/accepted_frames', 'complete ordered accepted coverage required')
    for row, intent in zip(accepted, coverage['frame_intents'], strict=True):
        require(row['intent'] == intent and bool(row.get('acceptance_id')), 'STALE_ACCEPTANCE', '/accepted_frames', 'accepted take must bind the exact authored FrameIntent')
        validate('ArtifactRef', row['record']['artifact'])
    looks = runtime['look_snapshots']
    for intent in coverage['frame_intents']:
        validate('LookSnapshot', looks[intent['scene_id']])
        require(looks[intent['scene_id']]['snapshot_id'] == intent['look_snapshot_id']
            and looks[intent['scene_id']]['look_revision'] == revision['look_revision'], 'STALE_LOOK', '/look_snapshots', 'current approved scene look required')
    slots = runtime['clip_slots']
    require(len(slots) == len(accepted) and len({row['clip_id'] for row in slots}) == len(slots)
        and len({row['delivery_plan_id'] for row in slots}) == len(slots), 'ASSIGNED_ID_REQUIRED', '/clip_slots', 'unique allocated clip and delivery IDs for accepted coverage required')
    require(set(runtime['clip_policy']) == {'allowed_changes', 'locks'}, 'DIRECTOR_POLICY_REQUIRED', '/clip_policy', 'explicit finite director authority required')
    clocks = _clocks(nodes)
    options = runtime.get('operation_options', [])
    eligible = []
    for option in options:
        validate('ProviderCapability', option['capability'])
        if option.get('enabled') is True and option.get('eligibility') == 'eligible':
            require(option['capability']['capability_revision'] == revision['capability_revision'],
                    'STALE_CAPABILITY', '/operation_options', 'planner requires current verified rendering capability')
            eligible.append(option)
    require(bool(eligible), 'VIDEO_CAPABILITY_REQUIRED', '/operation_options', 'at least one current eligible image-grounded rendering capability is required')
    required_dialogue = list(dict.fromkeys(identity for intent in coverage['frame_intents'] for identity in intent['dialogue_ids']))
    source = {node.cid: node for node in nodes}
    for identity in required_dialogue:
        utterance = source.get(identity)
        require(utterance is not None and isinstance(utterance.fields.get('text', utterance.fields.get('line')), str)
            and utterance.fields.get('speaker_id', utterance.fields.get('speaker')) in source,
            'DIALOGUE_OWNER_REQUIRED', '/utterance_ids', 'exact canonical spoken text and speaker must resolve')
    require(all(row['utterance_id'] in required_dialogue for clock in clocks for row in clock['dialogue_timing']),
            'DIALOGUE_COVERAGE_INCOMPLETE', '/coverage_plan', 'coverage cannot discard previously authored speech')
    context = _manifest(runtime, source_text, required, target_id=runtime['plan_id'],
        look_snapshot_id=coverage['frame_intents'][0]['look_snapshot_id'])
    task = {'runtime_context': runtime, 'source_text': source_text, 'source_grid': source_grid,
        'authored_sources': [_source(node) for node in nodes], 'context_manifest': context,
        'authored_edges': [edge for edge in projected_graph.get('edges', []) if edge.get('from_cid') in required],
        'required_utterance_ids': required_dialogue, 'existing_clocks': clocks}
    if runtime['phase'] == 'clip_performance':
        validate_clip_plan(runtime['clip_plan'], task=task)
    prepared = {'format': FORMAT, 'phase': runtime['phase'], 'request_id': runtime['request_id'],
        'owner': 'clip_planner_agent' if runtime['phase'] == 'clip_planning' else 'video_performance_agent',
        'instruction': PROMPT.read_text(encoding='utf-8'), 'response_schema': _output_schema(runtime['phase'], version), 'task': task}
    if version:
        prepared['director_contract_version'] = version
        prepared['instruction'] += '\n' + PROMPT.with_name('ms_director_semantics_v2.md').read_text(encoding='utf-8')
    return {**prepared, 'request_sha256': digest(prepared)}


def validate_clip_plan(plan, *, task):
    runtime = task['runtime_context']
    version = selected_version(runtime)
    require(not list(Draft202012Validator(plan_schema(version)).iter_errors(plan)), 'INVALID_SHAPE', '/', 'exact ClipPlan schema required')
    require(plan['plan_id'] == runtime['plan_id'] and plan['revision_stamp'] == runtime['revision_stamp']
        and plan['coverage_sha256'] == digest(runtime['coverage_plan']), 'STALE_CONTEXT', '/clip_plan', 'plan must bind the exact accepted coverage and revision')
    clips, frames = plan['clips'], runtime['coverage_plan']['frame_intents']
    require(len(clips) <= len(runtime['clip_slots']) and [(row['clip_id'], row['delivery_plan_id']) for row in clips]
        == [(row['clip_id'], row['delivery_plan_id']) for row in runtime['clip_slots'][:len(clips)]],
        'ASSIGNED_ID_REQUIRED', '/clips', 'preserve allocated clip IDs in order')
    require([identity for clip in clips for identity in clip['frame_ids']] == [frame['frame_id'] for frame in frames],
            'FRAME_PARTITION', '/clips/frame_ids', 'every accepted frame must appear exactly once in order')
    by_id = {frame['frame_id']: frame for frame in frames}
    clocks = {clock['clock_id']: clock for clock in task['existing_clocks']}
    claimed_clocks, spoken = [], []
    for clip in clips:
        owned = [by_id[identity] for identity in clip['frame_ids']]
        require({frame['scene_id'] for frame in owned} == {clip['scene_id']}
            and {frame['story_time']['lane_id'] for frame in owned} == {clip['lane_id']}, 'CLIP_SCOPE', '/clips', 'clip must remain inside its authored scene and chronology lane')
        require(clip['chr_ids'] == list(dict.fromkeys(identity for frame in owned for identity in frame['chr_ids'])),
                'CHRONOLOGY_CHANGED', '/clips/chr_ids', 'preserve complete many-to-many chronology coverage')
        require(set(clip['utterance_ids']) <= set(task['required_utterance_ids']), 'UNKNOWN_SOURCE_ID', '/utterance_ids', 'only canonical covered utterances may be performed')
        require(any(option.get('enabled') is True and option.get('eligibility') == 'eligible'
            and option['capability']['max_input_images'] >= len(clip['frame_ids'])
            and (duration_range_intersects(clip['duration_authority'], option['capability']) if version else
                (option['capability']['min_output_duration_ms'] is not None and option['capability']['min_output_duration_ms'] <= clip['target_duration_ms']
                 and option['capability']['max_output_duration_ms'] is not None and clip['target_duration_ms'] <= option['capability']['max_output_duration_ms']))
            for option in runtime['operation_options']), 'CAPABILITY_BLOCK' if version else 'VIDEO_CAPABILITY_REPLAN',
            '/clips', 'complete image-grounded clip must fit an actual eligible rendering capability')
        if clip['existing_clock_id'] is not None:
            clock = clocks.get(clip['existing_clock_id'])
            require(clock is not None and clock['scene_id'] == clip['scene_id'] and clock['duration_ms'] == clip['target_duration_ms']
                and [row['utterance_id'] for row in clock['dialogue_timing']] == clip['utterance_ids'],
                'CLOCK_CHANGED', '/clips', 'rebind current frames without changing an existing clock or its speech ownership')
            claimed_clocks.append(clip['existing_clock_id'])
        else:
            existing_speech = {row['utterance_id'] for clock in clocks.values() for row in clock['dialogue_timing']}
            require(not set(clip['utterance_ids']) & existing_speech, 'CLOCK_CHANGED', '/clips', 'existing spoken timing cannot become newly authored timing')
        if version:
            validate_duration_choice(clip['duration_authority'], clip['target_duration_ms'],
                dialogue_timing=clocks[clip['existing_clock_id']]['dialogue_timing'] if clip['existing_clock_id'] else ())
            require(not clip['existing_clock_id'] or clip['duration_authority']['mode'] == 'fixed',
                    'CLOCK_CHANGED', '/duration_authority', 'an existing authored clock cannot become delegated timing')
        spoken.extend(clip['utterance_ids'])
    require(len(claimed_clocks) == len(set(claimed_clocks)) and set(claimed_clocks) == set(clocks),
            'CLOCK_CHANGED', '/clips', 'preserve every existing authored clock exactly once, including silent intervals')
    require(len(spoken) == len(set(spoken)) and set(spoken) == set(task['required_utterance_ids']),
            'DIALOGUE_COVERAGE_INCOMPLETE', '/clips', 'complete spoken ownership must be placed exactly once')
    total = sum(clip['target_duration_ms'] for clip in clips)
    plan_budget = runtime['budget_plan']
    require(total <= plan_budget['generated_video_ms_cap'] and total <= plan_budget['delivered_video_ms_cap']
        and len(clips) <= plan_budget['video_attempt_cap'], 'BUDGET_REPLAN', '/clips', 'authored clocks exceed authorized duration or attempt budget')


def _validate_performance(result, task):
    runtime, plan = task['runtime_context'], task['runtime_context']['clip_plan']
    version = selected_version(runtime)
    clips = result['clip_intents']
    require([row['clip_id'] for row in clips] == [row['clip_id'] for row in plan['clips']], 'CLIP_PARTITION', '/clip_intents', 'preserve complete accepted clip plan order')
    clocks = {clock['clock_id']: clock for clock in task['existing_clocks']}
    frames = {frame['frame_id']: frame for frame in runtime['coverage_plan']['frame_intents']}
    known = set(task['context_manifest']['loaded_ids'])
    media = {row['frame_id']: row['record']['artifact']['artifact_id'] for row in runtime['accepted_frames']}
    accepted_order = list(media)
    catalog_artifacts = {asset['artifact']['artifact_id'] for entry in runtime['catalog']['entries'] for variant in entry['variants'] for asset in variant['assets']}
    sources = {row['object_id']: row['fields'] for row in task['authored_sources']}
    for clip, assigned in zip(clips, plan['clips'], strict=True):
        validate(contract_type('ClipIntent', version), clip)
        if version:
            require(clip['duration_authority'] == assigned['duration_authority'], 'DURATION_AUTHORITY_CHANGED',
                    '/duration_authority', 'performance must retain the exact accepted planner envelope')
        _intent_locks(clip, known)
        require(all(clip[key] == assigned[key] for key in ('clip_id', 'delivery_plan_id', 'scene_id', 'lane_id', 'chr_ids', 'narrative_purpose'))
            and clip['base_design']['selected_frame_ids'] == assigned['frame_ids'] == clip['required_frame_ids']
            and clip['selection_mode'] == 'exact' and clip['opening_frame_id'] == assigned['frame_ids'][0]
            and clip['base_design']['target_duration_ms'] == assigned['target_duration_ms'], 'PLAN_CHANGED', '/clip_intents', 'performance owner cannot change the accepted plan or clock')
        timing = clip['base_design']['dialogue_timing']
        require([row['utterance_id'] for row in timing] == assigned['utterance_ids'], 'DIALOGUE_COVERAGE_INCOMPLETE', '/dialogue_timing', 'preserve exact ordered utterance ownership')
        if assigned['existing_clock_id']:
            require(timing == clocks[assigned['existing_clock_id']]['dialogue_timing'], 'CLOCK_CHANGED', '/dialogue_timing', 'existing authored timing and delivery cannot be silently retimed')
        for index, first in enumerate(timing):
            for second in timing[index+1:]:
                if first['start_ms'] < second['end_ms'] and second['start_ms'] < first['end_ms']:
                    left, right = sources[first['utterance_id']], sources[second['utterance_id']]
                    left = sources.get(left.get('parent'), left)
                    right = sources.get(right.get('parent'), right)
                    require(second['utterance_id'] in left.get('overlaps', []) and first['utterance_id'] in right.get('overlaps', []),
                            'UNAUTHORIZED_OVERLAP', '/dialogue_timing', 'overlapping speech requires exact canonical overlap permission')
        owned = [frames[identity] for identity in assigned['frame_ids']]
        required_variants = {identity for frame in owned for identity in frame['required_variant_ids']}
        eligible_variants = {identity for frame in owned for identity in frame['eligible_variant_ids']}
        require(required_variants <= set(clip['required_variant_ids']) <= set(clip['eligible_variant_ids']) <= eligible_variants
            and clip['look_snapshot_id'] == runtime['look_snapshots'][clip['scene_id']]['snapshot_id'], 'CANON_CHANGED', '/clip_intents', 'preserve required visual identity/state and approved scene look')
        require(set(clip['allowed_changes']) <= set(runtime['clip_policy']['allowed_changes'])
            and all(lock in clip['locks'] for lock in runtime['clip_policy']['locks']), 'DIRECTOR_POLICY_CHANGED', '/clip_intents', 'performance owner cannot expand director authority')
        require(set(clip['offscreen_entity_ids']) <= known and (clip['audio_plan_id'] is None or clip['audio_plan_id'] in known),
                'UNKNOWN_SOURCE_ID', '/clip_intents', 'offscreen identities and audio plans must resolve to canonical source')
        artifacts = catalog_artifacts | {media[identity] for identity in assigned['frame_ids']}
        opening_position = accepted_order.index(assigned['frame_ids'][0])
        predecessor = media[accepted_order[opening_position-1]] if opening_position else None
        require(all(ref['artifact_id'] in artifacts or
                    (ref['role'] == 'previous_frame' and ref['artifact_id'] == predecessor)
                    for ref in clip['base_design']['references'])
            and all(ref['role'] != 'opening_anchor' or ref['artifact_id'] == media[assigned['frame_ids'][0]] for ref in clip['base_design']['references']),
            'UNKNOWN_SOURCE_ID', '/references', 'references must be exact accepted or catalog artifacts')


def accept_clip_authoring(*, prepared, raw_response):
    receipt = {'format': 'storyatom.clip_authoring_receipt/v1', 'request_id': prepared.get('request_id'),
        'raw_response': raw_response, 'raw_response_sha256': hashlib.sha256(raw_response.encode()).hexdigest(),
        'status': 'rejected', 'result': None, 'diagnostic': None}
    try:
        original = deepcopy(prepared)
        claimed = original.pop('request_sha256', None)
        require(original['format'] == FORMAT and digest(original) == claimed, 'STALE_OWNER_REQUEST', '/request_sha256', 'clip owner request changed')
        version = selected_version(original['task']['runtime_context'])
        require(selected_version(original) == version, 'DIRECTOR_CONTRACT_MISMATCH', '/director_contract_version', 'saved request version changed')
        require(original['response_schema'] == _output_schema(original['phase'], version), 'SCHEMA_DRIFT', '/response_schema', 'clip owner schema changed')
        value = json.loads(raw_response, object_pairs_hook=_strict_object)
        digest(value)
        require(not list(Draft202012Validator(original['response_schema']).iter_errors(value)), 'INVALID_SHAPE', '/', 'exact owner response schema required')
        require(value['request_id'] == original['request_id'], 'WRONG_REQUEST', '/request_id', 'clip owner request changed')
        if value['status'] != 'ready':
            require(any(row['severity'] == 'blocking' for row in value['errors']), 'MISSING_ERROR', '/errors', 'nonready output needs blocking source-owner issue')
            return {**receipt, 'status': value['status'], 'response': value}
        if original['phase'] == 'clip_planning':
            validate_clip_plan(value['result'], task=original['task'])
        else:
            _validate_performance(value['result'], original['task'])
        return {**receipt, 'status': 'accepted', 'result': value['result'], 'result_sha256': digest(value['result']), 'response': value}
    except (ContractError, ValueError, TypeError, KeyError) as exc:
        return {**receipt, 'diagnostic': {'code': getattr(exc, 'code', 'INVALID_RESPONSE'), 'pointer': getattr(exc, 'pointer', '/')}}
