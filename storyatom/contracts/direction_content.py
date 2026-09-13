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
    require(policy == FORMAT, 'DIRECTOR_CONTENT_POLICY_REQUIRED', '/policy',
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
    name = 'AgentEnvelopeV2' if kind == 'frame' else 'VideoToolDecisionV2'
    response_schema = {'$schema': source['$schema'], '$defs': source['$defs'],
                       '$ref': '#/$defs/' + name}
    Draft202012Validator.check_schema(response_schema)
    return {'format': FORMAT, 'kind': kind, 'context': deepcopy(context),
            'context_sha256': digest(context), 'response_schema': response_schema,
            'instruction': 'Author one envelope decision_summary. Do not repeat it inside the ready '
                'direction result: the server composes that compatibility field. This does not '
                'grant permission to change assigned identity, revisions, references, story or timing.'}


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
        if result.get('decision_summary') != envelope['decision_summary']:
            changes.append('/result/decision_summary' if kind == 'frame' else '/envelope/result/decision_summary')
        result['decision_summary'] = envelope['decision_summary']
    # Full ordinary acceptance follows composition. No identity field is filled,
    # rewritten or exempted. A blocked result remains blocked, never ready.
    if kind == 'frame':
        from .direction import validate_direction
        require(envelope['agent_role'] == 'image_director', 'WRONG_ROLE', '/agent_role', 'image Director required')
        validate_direction(composed, **prepared['context'])
    else:
        from .video import validate_video_tool_decision
        validate_video_tool_decision(composed, **prepared['context'])
    return {'format': 'storyatom.composed_direction/v1', 'policy': FORMAT,
            'prepared_sha256': digest(prepared),
            'raw_response_sha256': hashlib.sha256(raw_response.encode('utf-8')).hexdigest(),
            'decision_sha256': digest(composed), 'composed_pointers': changes,
            'decision': composed}
