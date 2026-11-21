"""Explicit Director content composition; no workflow, provider or spend authority.

The envelope summary is authoritative. A ready direction's redundant summary is
server-composed. Existing direction schemas and validators remain unchanged.
"""
from copy import deepcopy
import hashlib
import json

from jsonschema import Draft202012Validator, FormatChecker

from . import ContractError, digest, director_v2_schema, require
from .director_semantics import VERSION

FORMAT = 'storyatom.director_content/v1'
ASSIGNED_FORMAT = 'storyatom.director_content/v2'


def _assigned_fields(kind: str, context: dict) -> dict:
    """Fields owned by the frozen assignment, never by the responding model."""
    intent, manifest = context['intent'], context['context']
    fields = {'decision_id': context['decision_id'], 'revision': manifest['revision'],
              'context_manifest_id': manifest['context_manifest_id'],
              'look_snapshot_id': intent['look_snapshot_id']}
    if kind == 'frame':
        fields.update(frame_id=intent['frame_id'], intent_sha256=digest(intent))
    else:
        fields.update(clip_id=intent['clip_id'], chr_ids=intent['chr_ids'])
    return fields


def _locked_fields(kind: str, context: dict) -> dict:
    intent = context['intent']
    baseline = intent['base_shot' if kind == 'frame' else 'base_design']
    allowed = set(intent['allowed_changes'])
    return {key: value for key, value in baseline.items()
            if key not in allowed or key == 'dialogue_timing'}


def _omit_fields(definition: dict, fields: dict) -> None:
    for key in fields:
        definition['properties'].pop(key, None)
        if key in definition.get('required', []):
            definition['required'].remove(key)


def _reject_nonfinite(value):
    raise ValueError('Nonfinite JSON is not Director content')


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('Duplicate JSON member is ambiguous')
        result[key] = value
    return result


def prepare_direction_content(*, kind: str, context: dict, policy: str) -> dict:
    require(policy in (FORMAT, ASSIGNED_FORMAT), 'DIRECTOR_CONTENT_POLICY_REQUIRED', '/policy',
            'composition requires explicit policy selection')
    require(kind in ('frame', 'video'), 'WRONG_ROLE', '/kind', 'frame or video required')
    require(isinstance(context, dict), 'INVALID_SHAPE', '/context', 'frozen context object required')
    require(context.get('director_contract_version') == VERSION,
            'DIRECTOR_CONTRACT_MISMATCH', '/director_contract_version',
            'this content extension requires explicitly authored Director semantics v2')
    source = deepcopy(director_v2_schema())
    for name in ('FrameDirectionV2', 'VideoDirectionV2'):
        definition = source['$defs'][name]
        definition['properties'].pop('decision_summary')
        definition['required'].remove('decision_summary')
    if policy == ASSIGNED_FORMAT:
        definition = source['$defs']['FrameDirectionV2' if kind == 'frame' else 'VideoDirectionV2']
        _omit_fields(definition, _assigned_fields(kind, context))
        design = definition
        if kind == 'frame':
            # Inline only the response's shot shape; leave the canonical shared
            # schema and intent definitions untouched.
            design = deepcopy(source['$defs']['ShotDesign'])
            definition['properties']['shot'] = design
        _omit_fields(design, _locked_fields(kind, context))
    name = 'AgentEnvelopeV2' if kind == 'frame' else 'VideoToolDecisionV2'
    response_schema = {'$schema': source['$schema'], '$defs': source['$defs'],
                       '$ref': '#/$defs/' + name}
    Draft202012Validator.check_schema(response_schema)
    prepared = {'format': policy, 'kind': kind, 'context': deepcopy(context),
            'context_sha256': digest(context), 'response_schema': response_schema,
            'instruction': 'Author one envelope decision_summary. Do not repeat it inside the ready '
                'direction result: the server composes that compatibility field. This does not '
                'grant permission to change assigned identity, revisions, references, story or timing.'}
    if policy == ASSIGNED_FORMAT:
        prepared['instruction'] += (' Assigned direction identities and locked design fields are absent '
            'from your response schema. Do not repeat them: the server composes them from the frozen '
            'assignment. Author only the permitted fields; reference constraints and inspection '
            'claims remain your responsibility and are validated without repair.')
    return prepared


def compose_direction_content(*, prepared: dict, raw_response: str) -> dict:
    """Validate a separately retained response and return an accepted derivative.

    Only newly prepared single-summary content is accepted. Historical dual
    summaries are never reconciled here, even when their strings agree.
    """
    require(isinstance(prepared, dict), 'INVALID_SHAPE', '/prepared', 'prepared contract required')
    expected = prepare_direction_content(kind=prepared.get('kind'), context=prepared.get('context', {}),
                                         policy=prepared.get('format'))
    require(prepared == expected, 'STALE_CONTEXT', '/prepared', 'frozen content contract changed')
    require(isinstance(raw_response, str), 'INVALID_SHAPE', '/raw_response', 'exact response text required')
    try:
        value = json.loads(raw_response, parse_constant=_reject_nonfinite, object_pairs_hook=_unique_object)
    except (ValueError, TypeError) as exc:
        raise ContractError('INVALID_JSON', '/raw_response', 'complete JSON required') from exc
    kind = prepared['kind']
    errors = sorted(Draft202012Validator(prepared['response_schema'], format_checker=FormatChecker()).iter_errors(value),
                    key=lambda error: str(list(error.path)))
    if errors:
        error = errors[0]
        path = '/' + '/'.join(str(v).replace('~', '~0').replace('/', '~1') for v in error.path)
        raise ContractError('INVALID_DIRECTOR_CONTENT', path, error.message)
    composed = deepcopy(value)
    envelope = composed if kind == 'frame' else composed['envelope']
    changes = []
    if envelope['status'] == 'ready':
        result = envelope['result']
        if prepared['format'] == ASSIGNED_FORMAT:
            prefix = '/result' if kind == 'frame' else '/envelope/result'
            for key, value in _assigned_fields(kind, prepared['context']).items():
                result[key] = deepcopy(value)
                changes.append(prefix + '/' + key)
            design = result['shot'] if kind == 'frame' else result
            for key, value in _locked_fields(kind, prepared['context']).items():
                design[key] = deepcopy(value)
                changes.append(prefix + ('/shot/' if kind == 'frame' else '/') + key)
        if result.get('decision_summary') != envelope['decision_summary']:
            changes.append('/result/decision_summary' if kind == 'frame' else '/envelope/result/decision_summary')
        result['decision_summary'] = envelope['decision_summary']
    # Full ordinary acceptance follows composition. V2 assigned fields come
    # only from frozen context; authored identities are forbidden by its schema.
    # V1 remains unchanged. A blocked result remains blocked, never ready.
    if kind == 'frame':
        from .direction import validate_direction
        require(envelope['agent_role'] == 'image_director', 'WRONG_ROLE', '/agent_role', 'image Director required')
        validate_direction(composed, **prepared['context'])
    else:
        from .video import validate_video_tool_decision
        validate_video_tool_decision(composed, **prepared['context'])
    return {'format': 'storyatom.composed_direction/v1', 'policy': prepared['format'],
            'prepared_sha256': digest(prepared),
            'raw_response_sha256': hashlib.sha256(raw_response.encode('utf-8')).hexdigest(),
            'decision_sha256': digest(composed), 'composed_pointers': changes,
            'decision': composed}
