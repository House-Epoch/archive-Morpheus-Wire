"""Schema-backed Story Atom owner requests and auditable response validation.

No provider call or local persistence is performed here. Morpheus must store
the exact prepared request and every returned receipt in Supabase/Storage and
retain its run fence and spend authorization when invoking the named owner.
"""
from __future__ import annotations

import hashlib
import json
from copy import deepcopy
from pathlib import Path

from jsonschema import Draft202012Validator

from . import ContractError, canonical_bytes, digest, require, schema, validate
from .direction import pointer

OWNERS = {'FrameIntent': 'frame_agent', 'ClipIntent': 'video_performance_agent'}
FORMAT = 'storyatom.intent_authoring/v1'
PROMPT_PATH = Path(__file__).resolve().parents[2] / 'agent_prompts/shared_context/ms_intent_authoring.md'


def response_schema(contract_type: str) -> dict:
    require(contract_type in OWNERS, 'WRONG_OWNER', '/contract_type', 'FrameIntent or ClipIntent author required')
    props = {
        'request_id': {'type': 'string', 'minLength': 1},
        'source_context_sha256': {'type': 'string', 'pattern': '^[a-f0-9]{64}$'},
        'status': {'enum': ['ready', 'needs_context', 'needs_replan', 'blocked']},
        'result': {'anyOf': [{'$ref': '#/$defs/' + contract_type}, {'type': 'null'}]},
        'missing_ids': {'type': 'array', 'items': {'type': 'string', 'minLength': 1}, 'uniqueItems': True},
        'errors': {'type': 'array', 'items': {'$ref': '#/$defs/Issue'}},
        'decision_summary': {'type': 'string', 'minLength': 1},
    }
    definitions = {}
    pending = [contract_type, 'Issue']
    def refs(value):
        if isinstance(value, dict):
            if '$ref' in value:
                yield value['$ref'].removeprefix('#/$defs/')
            for child in value.values():
                yield from refs(child)
        elif isinstance(value, list):
            for child in value:
                yield from refs(child)
    while pending:
        name = pending.pop()
        if name not in definitions:
            definitions[name] = deepcopy(schema()['$defs'][name])
            pending.extend(refs(definitions[name]))
    return {'$schema': schema()['$schema'], '$defs': definitions,
        'type': 'object', 'additionalProperties': False, 'properties': props, 'required': list(props),
        'allOf': [{'if': {'properties': {'status': {'const': 'ready'}}},
            'then': {'properties': {'result': {'$ref': '#/$defs/' + contract_type},
                'missing_ids': {'maxItems': 0}, 'errors': {'maxItems': 0}}},
            'else': {'properties': {'result': {'type': 'null'}, 'errors': {'minItems': 1}}}},
            {'if': {'properties': {'status': {'const': 'needs_context'}}},
             'then': {'properties': {'missing_ids': {'minItems': 1}}}}]}


def prepare_intent_authoring(*, source_context: dict, contract_type: str,
        request_id: str, assignment: dict, context_manifest: dict,
        look_snapshot: dict, catalog: dict, budget_plan: dict) -> dict:
    require(contract_type in OWNERS, 'WRONG_OWNER', '/contract_type', 'unsupported intent owner')
    require(isinstance(request_id, str) and bool(request_id), 'ASSIGNED_ID_REQUIRED', '/request_id', 'runtime request ID required')
    source = deepcopy(source_context)
    claimed = source.pop('source_context_sha256', None)
    require(claimed == digest(source), 'STALE_SOURCE_CONTEXT', '/source_context_sha256', 'source projection hash mismatch')
    require(source.get('format') == 'storyatom.director_source_context/v1' and source.get('source_closure_complete') is True,
            'INCOMPLETE_CONTEXT', '/source_context', 'complete canonical source projection required')
    require(not source.get('unresolved_required_ids') and not source.get('gaps'),
            'INCOMPLETE_CONTEXT', '/source_context/gaps', 'source package and explicit coverage must be complete')
    source['source_context_sha256'] = claimed
    for name, value in (('ContextManifest', context_manifest), ('LookSnapshot', look_snapshot),
                        ('EntityCatalog', catalog), ('BudgetPlan', budget_plan)):
        validate(name, value)
    require(context_manifest['complete'] and not context_manifest['unresolved_required_ids'],
            'INCOMPLETE_CONTEXT', '/context_manifest', 'complete pinned runtime context required')
    require(set(source['required_ids']) <= set(context_manifest['loaded_ids']),
            'INCOMPLETE_CONTEXT', '/context_manifest/loaded_ids', 'all exact authored source dependencies must be loaded')
    target_key = 'frame_id' if contract_type == 'FrameIntent' else 'clip_id'
    required = {target_key, 'scene_id', 'chr_ids', 'look_snapshot_id', 'allowed_changes', 'locks',
                'required_variant_ids', 'eligible_variant_ids', 'offscreen_entity_ids'}
    required |= {'ordinal', 'evt_ids', 'beat_ids', 'story_time', 'dialogue_ids'} if contract_type == 'FrameIntent' else {
        'lane_id', 'selection_mode', 'required_frame_ids', 'opening_frame_id', 'delivery_plan_id', 'audio_plan_id'}
    require(isinstance(assignment, dict) and required <= set(assignment), 'ASSIGNMENT_INCOMPLETE', '/assignment',
            'runtime must pin identity, coverage, state, look and editing authority before authorship')
    definition = schema()['$defs'][contract_type]
    assignment_schema = {'$schema': schema()['$schema'], '$defs': schema()['$defs'], 'type': 'object',
        'additionalProperties': False, 'properties': definition['properties']}
    error = next(Draft202012Validator(assignment_schema).iter_errors(assignment), None)
    require(error is None, 'INVALID_ASSIGNMENT', '/assignment', 'assigned fields must obey canonical field shapes')
    require(assignment[target_key] == source['target_id'] == context_manifest['target_id'],
            'WRONG_TARGET', '/assignment/' + target_key, 'target must match source package and runtime context')
    require(assignment['look_snapshot_id'] == context_manifest['look_snapshot_id'] == look_snapshot['snapshot_id'],
            'STALE_LOOK', '/assignment/look_snapshot_id', 'look identity mismatch')
    require(look_snapshot['look_revision'] == context_manifest['revision']['look_revision']
            and catalog['catalog_revision'] == context_manifest['revision']['catalog_revision']
            and budget_plan['budget_revision'] == context_manifest['revision']['budget_revision'],
            'STALE_CONTEXT', '/context_manifest/revision', 'runtime inputs must share pinned revisions')
    authored_chr = []
    for edge in source['coverage_edges']:
        for identity in edge['chr_ids']:
            if identity not in authored_chr:
                authored_chr.append(identity)
    require(assignment['chr_ids'] == authored_chr, 'COVERAGE_CHANGED', '/assignment/chr_ids',
            'preserve all authored chronology in first-appearance order')
    variants = {variant['variant_id'] for entry in catalog['entries'] for variant in entry['variants']}
    require(set(assignment['required_variant_ids']) <= set(assignment['eligible_variant_ids']) <= variants,
            'INELIGIBLE_VARIANT', '/assignment/eligible_variant_ids', 'all assigned variants must belong to the pinned catalog')
    require(assignment['scene_id'] == look_snapshot['scene_id'], 'STALE_LOOK', '/assignment/scene_id', 'look belongs to another scene')
    if contract_type == 'FrameIntent':
        edge = source['coverage_edges'][0]
        require(assignment['ordinal'] == edge['delivery_order'] and assignment['scene_id'] == edge['container_id'],
                'COVERAGE_CHANGED', '/assignment', 'frame order and scene must match authored coverage')
        events = edge['evt_ids'] if edge.get('evt_ids') is not None else ([edge['evt_id']] if edge['evt_id'] else [])
        beats = edge['beat_ids'] if edge.get('beat_ids') is not None else ([edge['beat_id']] if edge['beat_id'] else [])
        require(assignment['evt_ids'] == events and assignment['beat_ids'] == beats,
                'COVERAGE_CHANGED', '/assignment', 'event and beat provenance must match authored coverage')
    if contract_type == 'ClipIntent':
        require('base_design' in assignment, 'ASSIGNMENT_INCOMPLETE', '/assignment/base_design',
                'clip ownership, accepted references and authored performance timing must be supplied')
        require(assignment['base_design']['selected_frame_ids'] == source['package']['frames_consumed'],
                'FRAME_SELECTION', '/assignment/base_design/selected_frame_ids', 'preserve the authored clip partition')
    instruction = PROMPT_PATH.read_text(encoding='utf-8')
    task = {'request_id': request_id, 'owner': OWNERS[contract_type], 'contract_type': contract_type,
        'source_context_sha256': claimed, 'assignment': deepcopy(assignment), 'source_context': source,
        'context_manifest': deepcopy(context_manifest), 'look_snapshot': deepcopy(look_snapshot),
        'catalog': deepcopy(catalog), 'budget_plan': deepcopy(budget_plan)}
    value = {'format': FORMAT, 'request_id': request_id, 'owner': OWNERS[contract_type],
        'contract_type': contract_type, 'instruction': instruction,
        'instruction_sha256': hashlib.sha256(instruction.encode()).hexdigest(),
        'task': task, 'response_schema': response_schema(contract_type)}
    return {**value, 'request_sha256': digest(value)}


def _strict_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ContractError('DUPLICATE_FIELD', '/' + key, 'duplicate JSON field')
        result[key] = value
    return result


def accept_intent_authoring(*, prepared: dict, raw_response: str) -> dict:
    """Return a durable receipt including the exact rejected response text.

    Acceptance here means a structurally valid authored intent, not successful
    generation or a media acceptance decision. Persist the receipt before
    advancing. Natural-language canon compliance still needs owner review.
    """
    require(isinstance(raw_response, str), 'INVALID_RESPONSE', '/', 'exact response text required')
    raw_hash = hashlib.sha256(raw_response.encode()).hexdigest()
    receipt = {'format': 'storyatom.intent_authoring_receipt/v1',
        'request_id': prepared.get('request_id'), 'request_sha256': prepared.get('request_sha256'),
        'raw_response': raw_response, 'raw_response_sha256': raw_hash, 'status': 'rejected', 'response': None,
        'intent': None, 'intent_sha256': None, 'diagnostic': None}
    try:
        request = deepcopy(prepared)
        claimed = request.pop('request_sha256', None)
        require(request.get('format') == FORMAT and claimed == digest(request),
                'STALE_AUTHORING_REQUEST', '/request_sha256', 'prepared request changed')
        contract_type, task = request['contract_type'], request['task']
        require(request['response_schema'] == response_schema(contract_type), 'SCHEMA_DRIFT', '/response_schema', 'canonical output schema changed')
        response = json.loads(raw_response, object_pairs_hook=_strict_object)
        canonical_bytes(response)  # reject NaN/Infinity before further validation
        error = next(Draft202012Validator(request['response_schema']).iter_errors(response), None)
        require(error is None, 'INVALID_SHAPE', '/', 'owner response does not match its exact output schema')
        require(response['request_id'] == request['request_id'] and response['source_context_sha256'] == task['source_context_sha256'],
                'STALE_SOURCE_CONTEXT', '/source_context_sha256', 'response belongs to another request or source revision')
        if response['status'] != 'ready':
            require(any(row['severity'] == 'blocking' for row in response['errors']), 'MISSING_ERROR', '/errors', 'non-ready response needs a blocking issue')
            require(set(response['missing_ids']) <= set(task['context_manifest']['required_ids']),
                    'UNKNOWN_REQUIRED_ID', '/missing_ids', 'missing IDs must be actual pinned required objects')
            receipt.update(status=response['status'], response=response)
            return receipt
        intent = response['result']
        validate(contract_type, intent)
        for key, expected in task['assignment'].items():
            require(intent[key] == expected, 'ASSIGNMENT_CHANGED', '/result/' + key, 'author cannot change a pinned field')
        for lock in intent['locks']:
            pointer(intent, lock['pointer'])
        receipt.update(status='accepted', response=response, intent=intent, intent_sha256=digest(intent))
    except (ContractError, KeyError, TypeError, ValueError) as exc:
        receipt['diagnostic'] = {'code': getattr(exc, 'code', 'INVALID_RESPONSE'),
                                 'pointer': getattr(exc, 'pointer', '/')}
    return receipt
