"""Opt-in Director semantics. Narrative authority never comes from a Director.

These pure checks do not select providers, normalize provider durations, grant
spend, or establish observed visual facts. Those remain consumer responsibilities.
"""
from copy import deepcopy

VERSION = 'storyatom.director_semantics/v2'
TYPES = frozenset({'ReferenceBindingV2', 'NegativeConstraintsV2', 'DurationAuthorityV2',
    'FrameIntentV2', 'CoveragePlanV2', 'ClipDesignV2', 'ClipIntentV2',
    'FrameDirectionV2', 'VideoDirectionV2', 'AgentEnvelopeV2', 'VideoToolDecisionV2'})


def selected_version(value):
    from . import require
    version = value.get('director_contract_version')
    require(version in (None, VERSION), 'UNKNOWN_DIRECTOR_CONTRACT',
            '/director_contract_version', 'explicit supported Director semantics version required')
    return version


def contract_type(name, version):
    from . import require
    require(version in (None, VERSION), 'UNKNOWN_DIRECTOR_CONTRACT',
            '/director_contract_version', 'unsupported Director semantics version')
    return name + 'V2' if version else name


def build_schema(components, legacy, video):
    """Reuse canonical definitions without mutating or widening any legacy type."""
    result = deepcopy(components)
    definitions = result['$defs']
    definitions.update(deepcopy(legacy['$defs']))
    for key, value in video['$defs'].items():
        definitions.setdefault(key, deepcopy(value))
    authority = {
        'type': 'object', 'additionalProperties': False,
        'properties': {'mode': {'enum': ['fixed', 'director_selectable']},
            'fixed_ms': {'anyOf': [{'type': 'integer', 'minimum': 1}, {'type': 'null'}]},
            'minimum_ms': {'type': 'integer', 'minimum': 1},
            'maximum_ms': {'type': 'integer', 'minimum': 1},
            'locked_dialogue_ms': {'type': 'integer', 'minimum': 0}},
        'required': ['mode', 'fixed_ms', 'minimum_ms', 'maximum_ms', 'locked_dialogue_ms']}
    definitions['DurationAuthorityV2'] = authority
    aliases = {name: name+'V2' for name in ('FrameIntent', 'CoveragePlan', 'ClipDesign',
        'ClipIntent', 'FrameDirection', 'VideoDirection', 'AgentEnvelope', 'ReferenceBinding')}

    def rewrite(value):
        if isinstance(value, dict):
            for key, item in list(value.items()):
                if key == '$ref' and item.removeprefix('#/$defs/') in aliases:
                    value[key] = '#/$defs/' + aliases[item.removeprefix('#/$defs/')]
                else:
                    rewrite(item)
        elif isinstance(value, list):
            for item in value:
                rewrite(item)
        return value

    for name, new_name in aliases.items():
        if name == 'ReferenceBinding':
            continue
        definition = rewrite(deepcopy(legacy['$defs'][name]))
        props = definition.get('properties', {})
        if 'schema_version' in props:
            props['schema_version'] = {'const': '2.0.0'}
        props['director_contract_version'] = {'const': VERSION}
        definition.setdefault('required', []).append('director_contract_version')
        definitions[new_name] = definition
    for name in ('FrameIntentV2', 'ClipIntentV2', 'FrameDirectionV2', 'VideoDirectionV2'):
        definitions[name]['properties']['negative_constraints'] = {'$ref': '#/$defs/NegativeConstraintsV2'}
        definitions[name]['required'].append('negative_constraints')
    definitions['ClipIntentV2']['properties']['duration_authority'] = {'$ref': '#/$defs/DurationAuthorityV2'}
    definitions['ClipIntentV2']['required'].append('duration_authority')
    definitions['VideoDirectionV2']['properties']['duration_reason'] = {
        'anyOf': [{'type': 'string', 'minLength': 1, 'pattern': r'\S'}, {'type': 'null'}]}
    definitions['VideoDirectionV2']['required'].append('duration_reason')
    definitions['FrameDirectionV2']['properties']['strategy'] = {'enum': [
        'new_generation', 'reference_guided_generation', 'edit_existing_frame',
        'angle_variation', 'state_variation', 'reuse_accepted_frame']}
    definitions['FrameDirectionV2']['required'].append('strategy')
    tool = rewrite(deepcopy(video))
    tool.pop('$defs', None)
    tool.pop('$id', None)
    tool.pop('$schema', None)
    tool['properties']['format'] = {'const': 'ms.video-tools/3.0.0'}
    tool['properties']['envelope'] = {'$ref': '#/$defs/AgentEnvelopeV2',
                                    'properties': {'agent_role': {'const': 'video_director'}}}
    tool['properties']['director_contract_version'] = {'const': VERSION}
    tool['required'].append('director_contract_version')
    definitions['VideoToolDecisionV2'] = tool
    return result


def validate_duration_authority(authority, *, dialogue_timing=()):
    from . import require, validate
    validate('DurationAuthorityV2', authority)
    require(authority['locked_dialogue_ms'] >= max((row['end_ms'] for row in dialogue_timing), default=0),
            'DURATION_AUTHORITY_CONFLICT', '/duration_authority/locked_dialogue_ms',
            'declared dialogue floor cannot understate the locked authored timeline')


def duration_authority_semantics(authority):
    from . import require
    low, high, locked = (authority[key] for key in ('minimum_ms', 'maximum_ms', 'locked_dialogue_ms'))
    require(low <= high and locked <= high, 'DURATION_AUTHORITY_CONFLICT', '/duration_authority',
            'authorized envelope must contain its minimum and locked dialogue')
    if authority['mode'] == 'fixed':
        require(authority['fixed_ms'] == low == high, 'DURATION_AUTHORITY_CONFLICT',
                '/duration_authority/fixed_ms', 'fixed duration must equal both bounds')
    else:
        require(authority['fixed_ms'] is None, 'DURATION_AUTHORITY_CONFLICT',
                '/duration_authority/fixed_ms', 'delegated timing cannot declare another fixed value')


def validate_duration_choice(authority, target_ms, *, dialogue_timing=()):
    from . import require
    validate_duration_authority(authority, dialogue_timing=dialogue_timing)
    require(type(target_ms) is int and authority['minimum_ms'] <= target_ms <= authority['maximum_ms']
            and target_ms >= authority['locked_dialogue_ms'], 'DURATION_OUTSIDE_AUTHORITY',
            '/target_duration_ms', 'duration must preserve the exact Story Atom envelope and dialogue floor')


def duration_range_intersects(authority, capability):
    """Necessary range check only; discrete normalization remains in the compiler."""
    validate_duration_authority(authority)
    low, high = capability.get('min_output_duration_ms'), capability.get('max_output_duration_ms')
    return (type(low) is int and type(high) is int and low <= high
            and max(authority['minimum_ms'], authority['locked_dialogue_ms'], low)
            <= min(authority['maximum_ms'], high))


def validate_new_intent(name, value):
    from . import require, validate
    if name == 'CoveragePlanV2':
        for intent in value['frame_intents']:
            validate('FrameIntentV2', intent)
    if name == 'ClipIntentV2':
        design = value['base_design']
        authority = value['duration_authority']
        validate_duration_choice(authority, design['target_duration_ms'])
        require(max((row['end_ms'] for row in design['dialogue_timing']), default=0) <= design['target_duration_ms'],
                'DURATION_OUTSIDE_AUTHORITY', '/base_design/dialogue_timing',
                'spoken timeline must fit the authored clock')
        require(('target_duration_ms' in value['allowed_changes']) == (authority['mode'] == 'director_selectable'),
                'DURATION_AUTHORITY_CONFLICT', '/allowed_changes', 'duration editing must match explicit delegation')
        require(authority['mode'] == 'fixed' or not any(
            lock['pointer'] in ('/base_design', '/base_design/target_duration_ms') for lock in value['locks']),
            'DURATION_AUTHORITY_CONFLICT', '/duration_authority', 'explicitly locked duration cannot be delegated')
        for reference in design['references']:
            validate('ReferenceBindingV2', reference)


def validate_new_direction(result, intent, pinned_references=None):
    from . import require, validate
    require(set(intent['negative_constraints']) <= set(result['negative_constraints']),
            'NEGATIVE_CONSTRAINT_DROPPED', '/negative_constraints', 'mandatory authored prohibitions must survive direction')
    for reference in result['references']:
        validate('ReferenceBindingV2', reference)
        baselines = intent.get('base_design', {}).get('references', []) if pinned_references is None else pinned_references
        for baseline in baselines:
            if (baseline['artifact_id'], baseline['role']) != (reference['artifact_id'], reference['role']):
                continue
            for field in ('preserve', 'exclude_inheritance'):
                require(set(baseline.get(field, [])) <= set(reference.get(field, [])),
                        'REFERENCE_CONSTRAINT_DROPPED', '/references/' + field,
                        'selected references must retain their authored semantic constraints')
            if 'allow_change' in baseline:
                require(set(reference.get('allow_change', [])) <= set(baseline['allow_change']),
                        'REFERENCE_AUTHORITY_EXPANDED', '/references/allow_change',
                        'selected reference cannot expand its authored change authority')
    if 'clip_id' in intent:
        authority = intent['duration_authority']
        # Mirror ClipIntentV2 (#142): newly authored speech may sit above a copied
        # locked_dialogue_ms=0 floor; it must fit the directed clock instead.
        validate_duration_choice(authority, result['target_duration_ms'])
        require(max((row['end_ms'] for row in intent['base_design']['dialogue_timing']), default=0)
                <= result['target_duration_ms'],
                'DURATION_OUTSIDE_AUTHORITY', '/base_design/dialogue_timing',
                'spoken timeline must fit the directed clock')
        require(authority['mode'] != 'director_selectable' or isinstance(result['duration_reason'], str)
                and bool(result['duration_reason'].strip()), 'DURATION_REASON_REQUIRED',
                '/duration_reason', 'delegated pacing requires an explicit rationale')
    else:
        strategy, operation = result['strategy'], result['operation']
        permitted = {'new_generation': {'generate'}, 'reference_guided_generation': {'generate'},
            'edit_existing_frame': {'edit'}, 'angle_variation': {'generate', 'edit'},
            'state_variation': {'generate', 'edit'}, 'reuse_accepted_frame': {'reuse'}}
        require(operation in permitted[strategy], 'STRATEGY_OPERATION_CONFLICT', '/strategy',
                'strategy must preserve the selected generate/edit/reuse operation')
        require(strategy != 'reference_guided_generation' or bool(result['references']),
                'REFERENCE_REQUIRED', '/references', 'reference-guided generation requires an intentional reference')
