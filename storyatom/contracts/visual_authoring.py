"""Source-owned visual drafts; a separate authorized reviewer records acceptance."""
import hashlib
import json
from copy import deepcopy
from pathlib import Path

from jsonschema import Draft202012Validator

from storyatom.package.director_context import _explicit_ids, _source

from . import ContractError, digest, require, schema, validate
from .intent_authoring import _strict_object
from .production_authoring import _source_context

FORMAT = 'storyatom.visual_authoring/v1'
PREFIXES = ('cast_', 'age_', 'state_', 'xtr_', 'crd_', 'prop_', 'mode_', 'loc_', 'subloc_', 'spc_',
    'cul_', 'vis_', 'aes_', 'syn_', 'exp_', 'culture_', 'style_', 'context_')
PROMPT = Path(__file__).resolve().parents[2] / 'agent_prompts/shared_context/ms_visual_authoring.md'


def production_catalog_sources(*, projected_graph, source_text, source_grid, runtime_context):
    from .catalog_projection import catalog_scaffold
    runtime = deepcopy(runtime_context)
    nodes, required = _source_context(projected_graph, source_text, source_grid, runtime)
    try:
        catalog, component_names = catalog_scaffold(nodes, runtime, edges=projected_graph.get('edges', []))
        issues = []
    except ContractError as exc:
        catalog, component_names = None, {}
        issues = [{'code': exc.code, 'pointer': exc.pointer, 'message': str(exc)}]
    records = [_source(node) for node in nodes if node.cid.startswith(PREFIXES)]
    links = [{'object_id': row['object_id'], 'source_ids': list(dict.fromkeys(_explicit_ids(row['fields'])))} for row in records]
    return {'format': 'storyatom.catalog_sources/v1', 'scope': runtime['scope'],
        'revision_stamp': runtime['revision_stamp'], 'records': records, 'links': links,
        'catalog': catalog, 'component_names': component_names, 'issues': issues,
        'required_ids': required, 'loaded_ids': required, 'unresolved_required_ids': [],
        'source_reference': runtime['source_reference'], 'graph_reference': runtime['graph_reference'],
        'authored_edges': [edge for edge in projected_graph.get('edges', []) if edge.get('from_cid') in required]}


def _output_schema():
    props = {'request_id': {'type': 'string', 'minLength': 1},
        'status': {'enum': ['ready', 'needs_context', 'needs_replan', 'blocked']},
        'result': {'anyOf': [{'$ref': '#/$defs/VisualBible'}, {'type': 'null'}]},
        'missing_ids': {'type': 'array', 'uniqueItems': True, 'items': {'type': 'string', 'minLength': 1}},
        'errors': {'type': 'array', 'items': {'$ref': '#/$defs/Issue'}},
        'decision_summary': {'type': 'string', 'minLength': 1}}
    return {'$schema': schema()['$schema'], '$defs': schema()['$defs'], 'type': 'object',
        'additionalProperties': False, 'properties': props, 'required': list(props),
        'allOf': [{'if': {'properties': {'status': {'const': 'ready'}}},
            'then': {'properties': {'result': {'$ref': '#/$defs/VisualBible'}, 'missing_ids': {'maxItems': 0}, 'errors': {'maxItems': 0}}},
            'else': {'properties': {'result': {'type': 'null'}, 'errors': {'minItems': 1}}}}]}


def prepare_visual_development(*, projected_graph, source_text, source_grid, runtime_context):
    runtime = deepcopy(runtime_context)
    nodes, required = _source_context(projected_graph, source_text, source_grid, runtime)
    validate('BudgetPlan', runtime['budget_plan'])
    require(runtime['budget_plan']['budget_revision'] == runtime['revision_stamp']['budget_revision'],
            'STALE_BUDGET', '/budget_plan', 'visual owner call requires its authorized numerical budget')
    require(all(isinstance(runtime.get(key), str) and bool(runtime[key]) for key in ('request_id', 'bible_id', 'context_manifest_id')),
            'ASSIGNED_ID_REQUIRED', '/runtime_context', 'durable assigned request, bible and source-context identities required')
    references = runtime.get('reference_artifact_ids', [])
    images = runtime.get('reference_images', [])
    known = {node.cid for node in nodes}
    catalog = runtime.get('visual_catalog')
    if catalog is not None:
        require(isinstance(catalog, dict) and catalog.get('format') == 'ms.visual_owner_catalog/v1',
                'VISUAL_REFERENCE_INPUT_REQUIRED', '/visual_catalog',
                'visual catalog delivery must be ms.visual_owner_catalog/v1')
        require(isinstance(catalog.get('document'), dict),
                'VISUAL_REFERENCE_INPUT_REQUIRED', '/visual_catalog/document',
                'visual catalog requires its PDF document ArtifactRef')
        validate('ArtifactRef', catalog['document'])
        panels = catalog.get('panels')
        require(isinstance(panels, list) and bool(panels),
                'VISUAL_REFERENCE_INPUT_REQUIRED', '/visual_catalog/panels',
                'visual catalog requires a non-empty panel survey')
        panel_ids = []
        for index, panel in enumerate(panels):
            require(isinstance(panel, dict),
                    'VISUAL_REFERENCE_INPUT_REQUIRED', f'/visual_catalog/panels/{index}',
                    'each catalog panel must be an object')
            artifact_id = panel.get('artifact_id')
            require(isinstance(artifact_id, str) and bool(artifact_id),
                    'VISUAL_REFERENCE_INPUT_REQUIRED', f'/visual_catalog/panels/{index}/artifact_id',
                    'each catalog panel needs a non-empty artifact_id')
            if 'artifact_reference' in panel:
                reference = panel.get('artifact_reference')
                require(isinstance(reference, dict) and reference.get('artifact_id') == artifact_id,
                        'VISUAL_REFERENCE_INPUT_REQUIRED',
                        f'/visual_catalog/panels/{index}/artifact_reference',
                        'panel artifact_reference must match panel artifact_id')
            panel_ids.append(artifact_id)
        require(len(panel_ids) == len(set(panel_ids)),
                'VISUAL_REFERENCE_INPUT_REQUIRED', '/visual_catalog/panels',
                'catalog panel artifact_ids must be unique')
        require(isinstance(images, list) and not images,
                'VISUAL_REFERENCE_INPUT_REQUIRED', '/reference_images',
                'visual catalog path forbids mixing individual reference_images plates')
        require(isinstance(references, list) and len(references) == len(set(references))
            and references == panel_ids,
            'VISUAL_REFERENCE_INPUT_REQUIRED', '/reference_artifact_ids',
            'every visual claim must have its exact attached cloud input')
    else:
        for image in images:
            validate('ArtifactRef', image['reference'])
            require(isinstance(image['source_ids'], list) and bool(image['source_ids']) and set(image['source_ids']) <= known,
                    'UNKNOWN_SOURCE_ID', '/reference_images/source_ids', 'pictured subject mapping must reference actual authored identities/states')
        require(isinstance(references, list) and len(references) == len(set(references))
            and references == [image['reference']['artifact_id'] for image in images],
            'VISUAL_REFERENCE_INPUT_REQUIRED', '/reference_artifact_ids', 'every visual claim must have its exact attached cloud input')
    ids = sorted(set(required) | set(references) | {runtime['source_reference']['artifact_id'], runtime['graph_reference']['artifact_id']})
    # This source owner context deliberately has no nonexistent approved look,
    # catalog, board or media acceptance claims. The metered caller binds revision.
    context = {'format': 'storyatom.source_owner_context/v1', 'context_manifest_id': runtime['context_manifest_id'],
        'revision': runtime['revision_stamp'], 'target_id': runtime['bible_id'], 'required_ids': ids,
        'loaded_ids': ids, 'unresolved_required_ids': [], 'complete': True}
    task = {'runtime_context': runtime, 'source_text': source_text, 'source_grid': source_grid,
        'authored_sources': [_source(node) for node in nodes], 'context_manifest': context,
        'authored_edges': [edge for edge in projected_graph.get('edges', []) if edge.get('from_cid') in required],
        'catalog_source_ids': [node.cid for node in nodes if node.cid.startswith(PREFIXES)]}
    # Morpheus production no longer has a review_policy selector. Every
    # visual owner call in this path uses the automatic production contract;
    # the caller decides whether a returned draft is safe to promote.
    prompt = PROMPT.with_name('ms_visual_authoring_automatic.md')
    prepared = {'format': FORMAT, 'request_id': runtime['request_id'], 'owner': 'visual_development',
        'phase': 'visuals', 'instruction': prompt.read_text(encoding='utf-8'),
        'response_schema': _output_schema(), 'task': task}
    return {**prepared, 'request_sha256': digest(prepared)}


def accept_visual_development(*, prepared, raw_response):
    receipt = {'format': 'storyatom.visual_authoring_receipt/v1', 'request_id': prepared.get('request_id'),
        'raw_response': raw_response, 'raw_response_sha256': hashlib.sha256(raw_response.encode()).hexdigest(),
        'status': 'rejected', 'result': None, 'diagnostic': None}
    try:
        original = deepcopy(prepared)
        claimed = original.pop('request_sha256', None)
        require(original['format'] == FORMAT and claimed == digest(original), 'STALE_OWNER_REQUEST', '/request_sha256', 'visual owner input changed')
        require(original['response_schema'] == _output_schema(), 'SCHEMA_DRIFT', '/response_schema', 'canonical schema changed')
        value = json.loads(raw_response, object_pairs_hook=_strict_object)
        digest(value)
        require(not list(Draft202012Validator(_output_schema()).iter_errors(value)), 'INVALID_SHAPE', '/', 'visual output must match exact canonical schema')
        require(value['request_id'] == prepared['request_id'], 'WRONG_REQUEST', '/request_id', 'visual owner request identity mismatch')
        if value['status'] != 'ready':
            require(any(row['severity'] == 'blocking' for row in value['errors']), 'MISSING_ERROR', '/errors', 'nonready visual output needs blocking diagnostic')
            return {**receipt, 'status': value['status'], 'response': value}
        bible, runtime = value['result'], prepared['task']['runtime_context']
        validate('VisualBible', bible)
        require(bible['bible_id'] == runtime['bible_id'] and bible['look_revision'] == runtime['revision_stamp']['look_revision'],
                'ASSIGNMENT_CHANGED', '/result', 'visual identity and revision are assigned')
        require(bible['approval'] == 'draft', 'HUMAN_APPROVAL_REQUIRED', '/result/approval', 'model output cannot approve its own visual bible')
        require(bible['reference_artifact_ids'] == runtime.get('reference_artifact_ids', []), 'UNKNOWN_SOURCE_ID', '/reference_artifact_ids', 'visual owner cannot invent approved image evidence')
        known = set(prepared['task']['context_manifest']['loaded_ids'])
        require(bool(bible['source_ids']) and set(bible['source_ids']) <= known,
                'UNKNOWN_SOURCE_ID', '/source_ids', 'visual design must cite actual canonical source')
        require(all(override['scope_id'] in known for override in bible['overrides']),
                'UNKNOWN_SOURCE_ID', '/overrides', 'scene overrides must reference actual authored scopes')
        from .look import preflight_look
        checked = preflight_look(bible)
        if not checked['valid']:
            return {**receipt, 'response': value, 'draft_result': bible,
                'diagnostic': {'code': 'INVALID_LOOK_SEMANTICS', 'pointer': '/result',
                    'message': 'The visual development owner must repair these look semantics before approval.',
                    'issues': checked['issues'], 'preflight': checked}}
        return {**receipt, 'status': 'accepted', 'response': value, 'result': bible, 'result_sha256': digest(bible)}
    except (ContractError, ValueError, KeyError, TypeError) as exc:
        return {**receipt, 'diagnostic': {'code': getattr(exc, 'code', 'INVALID_RESPONSE'), 'pointer': getattr(exc, 'pointer', '/')}}
