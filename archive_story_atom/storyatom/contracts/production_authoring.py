"""Whole-story typed ownership before cloud media production.

Pure prepare/accept commands are driven by Morpheus's metered owner dispatcher.
They never call a provider or infer story facts from an old selected-frame list.
"""
from __future__ import annotations

import hashlib
import json
import re
from copy import deepcopy
from decimal import Decimal
from pathlib import Path

from jsonschema import Draft202012Validator

from storyatom.intake.grid import Grid
from storyatom.intake.span import Span, parse_spans
from storyatom.package.director_context import _explicit_ids, _source
from storyatom.package.projected_store import ProjectedStore
from storyatom.package.scoped import scoped

from . import ContractError, digest, require, schema, validate
from .direction import pointer
from .intent_authoring import _strict_object
from .director_semantics import VERSION, contract_type, selected_version

FORMAT = 'storyatom.production_authoring/v1'
PROMPT = Path(__file__).resolve().parents[2] / 'agent_prompts/shared_context/ms_production_authoring.md'
COVERAGE_IDENTITY_POLICY = 'storyatom.server_owned_coverage/v1'
COVERAGE_IDENTITY_FIELDS = ('coverage_revision', 'parent_revision', 'budget_revision', 'scene_allocations')


def _server_owned_coverage(runtime):
    policy = runtime.get('coverage_identity_policy')
    require(policy is None or policy == COVERAGE_IDENTITY_POLICY and runtime.get('phase') == 'coverage',
            'INVALID_COVERAGE_IDENTITY_POLICY', '/coverage_identity_policy', 'explicit coverage identity policy required')
    return policy == COVERAGE_IDENTITY_POLICY


def _sequential_coverage(runtime):
    # Explicit versioned opt-in: archived requests retain their exact policy.
    if runtime.get('coverage_policy') != 'ms.sequential_coverage/v1':
        return False
    spend = runtime.get('spend_authorization', {})
    scenes = [row['scene_id'] for row in runtime['assignment']['scene_allocations']]
    require(spend.get('format') == 'ms.spend_authorization/v1'
        and spend.get('budget_revision') == runtime['revision_stamp']['budget_revision']
        and spend.get('scene_ids') == scenes,
        'STALE_BUDGET', '/spend_authorization', 'sequential coverage requires the matching authorized scene roster')
    return True


def production_source(*, source_files: list, source_grid: dict) -> dict:
    """Bind exact extracted UTF-8 text files to the original intake grid."""
    from storyatom.intake.normalize import reflow
    require(bool(source_files), 'SOURCE_REQUIRED', '/source_files', 'complete source file ledger required')
    rows, texts, spans = [], [], []
    offset = 0
    for item in source_files:
        require(isinstance(item.get('name'), str) and isinstance(item.get('text'), str)
            and hashlib.sha256(item['text'].encode('utf-8')).hexdigest() == item.get('source_sha256'),
            'SOURCE_HASH', '/source_files', 'exact extracted source text hashes required')
        rows.extend(reflow(item['text'], item['name'], start_row=len(rows)+1))
        texts.append(item['text'])
        end = offset + len(item['text'].encode('utf-8'))
        spans.append({'name': item['name'], 'source_sha256': item['source_sha256'], 'start_offset': offset, 'end_offset': end})
        offset = end + 1  # the explicit file separator below
    grid = Grid.from_dict(source_grid)
    require(not grid.assets, 'SOURCE_VISUAL_OWNER_REQUIRED', '/source_grid/assets', 'visual source evidence needs explicit owner attachments')
    require(grid.rows == rows and grid.files == [item['name'] for item in source_files],
            'SOURCE_GRID_MISMATCH', '/source_grid', 'exact original text does not reproduce intake coordinates')
    text = '\n'.join(texts)
    return {'format': 'ms.production_source/v1', 'text': text, 'grid': source_grid,
        'source_sha256': hashlib.sha256(text.encode('utf-8')).hexdigest(), 'files': spans}


def _output_schema(phase, server_owned=False, director_contract_version=None):
    from . import director_v2_schema
    contract_type("FrameIntent", director_contract_version)
    source = director_v2_schema() if director_contract_version else schema()
    result = {'$ref': '#/$defs/' + contract_type('CoveragePlan', director_contract_version)} if phase == 'coverage' else {
        'type': 'object', 'additionalProperties': False,
        'properties': {'format': {'const': 'morpheus.clip_lane/v1'},
            'clip_intents': {'type': 'array', 'minItems': 1, 'items': {'$ref': '#/$defs/ClipIntent'}}},
        'required': ['format', 'clip_intents']}
    properties = {'request_id': {'type': 'string', 'minLength': 1},
        'status': {'enum': ['ready', 'needs_context', 'needs_replan', 'blocked']},
        'result': {'anyOf': [result, {'type': 'null'}]},
        'missing_ids': {'type': 'array', 'uniqueItems': True, 'items': {'type': 'string', 'minLength': 1}},
        'errors': {'type': 'array', 'items': {'$ref': '#/$defs/Issue'}},
        'decision_summary': {'type': 'string', 'minLength': 1}}
    definitions = deepcopy(source['$defs'])
    if phase == 'coverage' and server_owned:
        coverage = definitions[contract_type('CoveragePlan', director_contract_version)]
        for name in COVERAGE_IDENTITY_FIELDS:
            coverage['properties'].pop(name)
            coverage['required'].remove(name)
    return {'$schema': schema()['$schema'], '$defs': definitions, 'type': 'object',
        'additionalProperties': False, 'properties': properties, 'required': list(properties),
        'allOf': [{'if': {'properties': {'status': {'const': 'ready'}}},
            'then': {'properties': {'result': result, 'missing_ids': {'maxItems': 0}, 'errors': {'maxItems': 0}}},
            'else': {'properties': {'result': {'type': 'null'}, 'errors': {'minItems': 1}}}}]}


def _check_source(nodes, source_text, grid_data, *, require_verbatim_text=False):
    require(isinstance(source_text, str) and bool(source_text), 'SOURCE_REQUIRED', '/source_text', 'complete original source text required')
    has_source_claim = any(any(key in node.fields for key in ('extent', 'source_quote', 'source_anchor_receipt'))
                           for node in nodes)
    require(not has_source_claim or isinstance(grid_data, dict) and bool(grid_data),
            'SOURCE_GRID_REQUIRED', '/source_grid', 'exact original coordinate grid required to check source evidence')
    if not grid_data:
        return
    require(grid_data.get('format') == 'storyatom.grid/v1.5', 'INVALID_SOURCE_GRID', '/source_grid/format', 'original grid format required')
    grid = Grid.from_dict(grid_data)
    require(bool(grid.rows) and [row.r for row in grid.rows] == list(range(1, len(grid.rows) + 1)),
                'INVALID_SOURCE_GRID', '/source_grid/rows', 'original source grid rows must be contiguous')
    require(all(len(row.text) == 72 for row in grid.rows), 'INVALID_SOURCE_GRID', '/source_grid/rows', 'source coordinates require exact width rows')
    for node in nodes:
        if 'source_quote' in node.fields or 'source_anchor_receipt' in node.fields:
            from storyatom.intake.source_anchor import FORMAT, resolve_source_quote
            receipt = node.fields.get('source_anchor_receipt')
            require(isinstance(receipt, dict) and receipt.get('format') == FORMAT,
                    'SOURCE_ANCHOR_INVALID', '/nodes/' + node.cid, 'persisted source quote requires its runtime receipt')
            authored = {key: value for key, value in node.fields.items()
                        if key not in {'extent', 'source_anchor_receipt'}}
            authored['cid'] = node.cid
            resolved = resolve_source_quote(authored, grid_data,
                                            expected_grid_digest=receipt.get('source_grid_digest'),
                                            occurrence=receipt.get('occurrence'))
            require(node.fields.get('extent') == resolved['extent'] and receipt == resolved['source_anchor_receipt'],
                    'SOURCE_ANCHOR_CONFLICT', '/nodes/' + node.cid, 'persisted source coordinates differ from quoted evidence')
        extent = node.fields.get('extent')
        if extent is None:
            continue
        if isinstance(extent, list) and len(extent) == 2 and all(type(value) is int for value in extent):
            spans = [Span(extent[0], None, extent[1], None)]
        elif isinstance(extent, list) and extent and all(isinstance(value, str) for value in extent):
            groups = [parse_spans(value) for value in extent]
            spans = [span for group in groups for span in group] if all(groups) else []
        else:
            spans = parse_spans(extent) if isinstance(extent, str) else []
        require(bool(spans), 'SOURCE_EXTENT_INVALID', '/nodes/' + node.cid + '/extent', 'source owner must repair malformed extent')
        for span in spans:
            require(1 <= span.r_from <= span.r_to <= len(grid.rows)
                and (span.c_from is None or 1 <= span.c_from <= 72)
                and (span.c_to is None or 1 <= span.c_to <= 72)
                and (span.r_from != span.r_to or span.c_from is None or span.c_to is None or span.c_from <= span.c_to),
                'SOURCE_EXTENT_BOUNDS', '/nodes/' + node.cid + '/extent', 'source owner must repair out-of-range extent before spending')
        # Dialogue tags locate a delivery; attribution and source formatting may
        # interrupt its words. Production consumes the author's extracted line.
        # Exact substring checks are opt-in for audited verbatim source repairs.
        if require_verbatim_text and node.cid.startswith('dlg_') and node.fields.get('mode') in ('quoted', 'thought', 'written', 'sung'):
            line = node.fields.get('line')
            text = ' '.join(grid.text_at(span) for span in spans)
            normalize = lambda value: re.sub(r'\s+', ' ', value).strip()
            require(isinstance(line, str) and normalize(line) in normalize(text), 'SOURCE_DIALOGUE_MISMATCH',
                    '/nodes/' + node.cid + '/line', 'verbatim dialogue is absent from its authored extent; return to dialogue owner')


def _source_context(projected_graph, source_text, source_grid, runtime):
    """Read complete scoped story, independent of any selected legacy frames."""
    validate('RevisionStamp', runtime['revision_stamp'])
    for key in ('source_reference', 'graph_reference'):
        validate('ArtifactRef', runtime[key])
    require(hashlib.sha256(source_text.encode('utf-8')).hexdigest() == runtime['source_sha256'],
            'SOURCE_HASH', '/source_sha256', 'original text differs from the cloud source wrapper')
    store = ProjectedStore(projected_graph)
    requested_scope = runtime['scope']
    if requested_scope and requested_scope.startswith(('scene_', 'page_', 'cut_')):
        candidates = [node for node in store.nodes() if node.cid == requested_scope]
        require(len(candidates) == 1, 'AMBIGUOUS_SCOPE', '/scope', 'scene must resolve to one explicit Story Atom medium scope')
        runtime['scope'] = candidates[0].scope
    view = scoped(store, runtime['scope'])
    nodes = view.nodes()
    # Replacement production is authored from story records. Older renderer
    # products remain inspectable history, including their stale flags, but do
    # not supply canonical source claims or new outgoing source requirements.
    story_nodes = [node for node in nodes if not node.cid.startswith(('frame_', 'image_', 'video_', 'media_'))]
    story_ids = {node.cid for node in story_nodes}
    require(nodes and not view.unfinished_authoring_calls(scope=runtime['scope']), 'AUTHORING_INCOMPLETE', '/projected_graph', 'finish existing authoring calls first')
    require(not any(node.stale for node in story_nodes), 'STALE_SOURCE', '/projected_graph', 'required authored records are stale')
    require(len({node.cid for node in nodes}) == len(nodes), 'AMBIGUOUS_SOURCE', '/projected_graph', 'scoped source handles must be unique')
    _check_source(story_nodes, source_text, source_grid)
    by_id = {node.cid: node for node in nodes}
    for node in nodes:
        if not node.cid.startswith('spk_'):
            continue
        parent = by_id.get(node.fields.get('parent'))
        line = node.fields.get('text', node.fields.get('line'))
        parent_line = parent.fields.get('line', parent.fields.get('text')) if parent else None
        normalize = lambda value: re.sub(r'\s+', ' ', value).strip()
        require(isinstance(line, str) and bool(line) and isinstance(parent_line, str)
            and normalize(line) in normalize(parent_line)
            and node.fields.get('speaker_id', node.fields.get('speaker')) == parent.fields.get('speaker_id', parent.fields.get('speaker')),
            'SOURCE_SPEECH_MISMATCH', '/nodes/' + node.cid,
            'speech tag must retain exact words from its authored parent')
    known = {node.cid for node in nodes}
    required = {node.cid for node in story_nodes}
    for node in story_nodes:
        required.update(_explicit_ids(node.fields))
    for edge in projected_graph.get('edges', []):
        require(isinstance(edge, dict), 'SOURCE_EDGE_INVALID', '/edges', 'authored graph edge must be an object')
        if edge.get('from_cid') in story_ids:
            require(isinstance(edge.get('to_cid'), str) and bool(edge['to_cid']), 'SOURCE_EDGE_INVALID', '/edges', 'authored edge endpoint must resolve')
            required.add(edge['to_cid'])
    require(not required - known, 'SOURCE_CLOSURE_MISSING', '/required_ids', 'missing exact authored objects: ' + ','.join(sorted(required-known)))
    # A derived record becomes an actual input when a canonical source names
    # it. Ignore unrelated history, but never claim this required input current
    # merely because its namespace normally belongs to renderer products.
    require(not any(node.stale and node.cid in required for node in nodes),
            'STALE_SOURCE', '/required_ids', 'a required source dependency is stale')
    require(any(node.cid.startswith('chr_') for node in story_nodes), 'CHRONOLOGY_REQUIRED', '/projected_graph', 'complete scoped chronology required')
    return nodes, sorted(required)


def _manifest(runtime, source_text, required, *, target_id, look_snapshot_id):
    observations = runtime.get('observations', [])
    for observation in observations:
        validate('ArtifactObservation', observation)
    prior = runtime.get('prior_accepted_artifact_ids', [])
    observation_ids = [row['observation_id'] for row in observations]
    require(len(prior) == len(set(prior)) and len(observation_ids) == len(set(observation_ids)),
            'AMBIGUOUS_CONTEXT', '/runtime_context', 'accepted artifacts and observations must be unique')
    catalog_ids = {entry['entity_id'] for entry in runtime['catalog']['entries']}
    catalog_ids.update(variant['variant_id'] for entry in runtime['catalog']['entries'] for variant in entry['variants'])
    identities = sorted(set(required) | set(prior) | set(observation_ids) | catalog_ids
        | set(runtime.get('visual_artifact_ids', []))
        | {target_id, look_snapshot_id, runtime['source_reference']['artifact_id'], runtime['graph_reference']['artifact_id']})
    context = {'schema_version': '1.0.0', 'context_manifest_id': runtime['context_manifest_id'],
        'revision': runtime['revision_stamp'], 'target_id': target_id, 'required_ids': identities, 'loaded_ids': identities,
        'unresolved_required_ids': [], 'optional_omissions': [],
        'source_spans': [{'source_id': runtime['source_reference']['artifact_id'], 'start_offset': 0,
            'end_offset': len(source_text.encode('utf-8')), 'unit': 'utf8_bytes'}],
        'prior_accepted_artifact_ids': prior, 'observation_ids': observation_ids, 'board_id': runtime['board_id'],
        'look_snapshot_id': look_snapshot_id, 'capability_id': runtime['capability_id'],
        'budget_snapshot_id': runtime['budget_snapshot_id'], 'complete': True}
    validate('ContextManifest', context)
    return context


def _listed_chr_ids(value):
    if isinstance(value, str) and value.startswith('chr_'):
        return [value]
    if isinstance(value, (list, tuple)):
        found = []
        for item in value:
            found.extend(_listed_chr_ids(item))
        return found
    return []


def _node_chr_ids(fields):
    found = []
    for key in ('chr_id', 'chr_ids', 'chr_events', 'applies', 'source_events', 'events', 'from_chr', 'to_chr'):
        found.extend(_listed_chr_ids((fields or {}).get(key)))
    return found


def _target_slice(intent, nodes):
    """Attention handle for the assigned chr_ coordinates, not a second graph."""
    assigned = list(intent['chr_ids'])
    wanted = set(assigned)
    entities = []
    motion = []
    dialogue = list(intent.get('dialogue_ids') or [])
    if 'clip_id' in intent:
        dialogue = [row['utterance_id'] for row in intent.get('base_design', {}).get('dialogue_timing', [])]
    for node in nodes:
        fields = node.fields or {}
        if node.cid in wanted:
            for participant in fields.get('participants') or []:
                if isinstance(participant, str) and participant:
                    entities.append(participant)
            entities.extend(
                cid for cid in _explicit_ids(fields)
                if cid.startswith(('cast_', 'prop_', 'loc_', 'xtr_', 'crd_'))
            )
        if node.cid.startswith('mov_') and wanted.intersection(_node_chr_ids(fields)):
            motion.append(node.cid)
    return {
        'chr_ids': assigned,
        'scene_id': intent['scene_id'],
        'beat_ids': list(intent.get('beat_ids') or []),
        'focus': {
            'required_entities': list(dict.fromkeys(entities)),
            'required_dialogue': dialogue,
            'required_motion': motion,
            'required_variant_ids': list(intent.get('required_variant_ids') or []),
        },
    }


def _intent_locks(intent, source_ids, look=None):
    for lock in intent['locks']:
        if look is not None and lock['source_id'] == look['snapshot_id']:
            require(lock['pointer'] == '/look_snapshot_id' and intent['look_snapshot_id'] == look['snapshot_id'],
                'LOOK_LOCK_AUTHORITY', '/locks', 'resolved scene look can lock only its exact snapshot binding')
        else:
            require(lock['source_id'] in source_ids, 'UNKNOWN_SOURCE_ID', '/locks', 'lock authority must resolve to an authored source')
        pointer(intent, lock['pointer'])


def _target_clip_plan(runtime, intent):
    """Bind plan-owned timing locks to the exact accepted cloud plan."""
    from .clip_authoring import plan_schema
    plan, reference = runtime.get('clip_plan'), runtime.get('clip_plan_reference')
    require(isinstance(plan, dict) and isinstance(reference, dict),
            'CLIP_PLAN_REQUIRED', '/runtime_context/clip_plan', 'accepted clip plan and artifact reference required')
    require(not list(Draft202012Validator(plan_schema(selected_version(runtime))).iter_errors(plan)),
            'INVALID_CLIP_PLAN', '/runtime_context/clip_plan', 'accepted clip plan must satisfy its contract')
    validate('ArtifactRef', reference)
    require(reference['media_type'] == 'application/json' and digest(plan) == reference['sha256'],
            'CLIP_PLAN_HASH', '/runtime_context/clip_plan_reference', 'exact accepted clip plan hash required')
    require(all(value == runtime['revision_stamp'].get(key)
                for key, value in plan['revision_stamp'].items() if key != 'board_revision'),
            'STALE_CONTEXT', '/runtime_context/clip_plan/revision_stamp', 'clip plan source and authorization revisions must remain current')
    matches = [row for row in plan['clips'] if row['clip_id'] == intent['clip_id']]
    require(len(matches) == 1, 'CLIP_PLAN_TARGET', '/intent/clip_id', 'one exact planned target required')
    assigned = matches[0]
    require(all(intent[key] == assigned[key] for key in
                ('scene_id', 'lane_id', 'chr_ids', 'narrative_purpose', 'delivery_plan_id'))
            and intent['required_frame_ids'] == intent['base_design']['selected_frame_ids'] == assigned['frame_ids']
            and intent['base_design']['target_duration_ms'] == assigned['target_duration_ms'],
            'CLIP_PLAN_TARGET', '/intent', 'target must preserve accepted plan binding, frames and timing')
    for lock in intent['locks']:
        if lock['source_id'] == plan['plan_id']:
            require(lock['pointer'] in ('/base_design/target_duration_ms', '/base_design/selected_frame_ids'),
                    'CLIP_PLAN_AUTHORITY', '/locks', 'clip plan authority covers selected frames and duration')
    require(selected_version(plan) == selected_version(intent) == selected_version(runtime),
            'DIRECTOR_CONTRACT_MISMATCH', '/director_contract_version', 'plan, intent and runtime must share their frozen contract')
    if selected_version(runtime):
        require(intent['duration_authority'] == assigned['duration_authority'],
                'DURATION_AUTHORITY_CHANGED', '/duration_authority', 'target must retain exact accepted duration authority')
    return plan, reference


def production_target_context(*, projected_graph: dict, source_text: str, source_grid: dict,
                              runtime_context: dict, intent: dict) -> dict:
    """Project source for a newly authored typed target without package lookup.

    The cloud caller verifies runtime artifact identities and actual acceptance.
    This pure operation verifies source closure, exact utterances and revisions.
    """
    runtime = deepcopy(runtime_context)
    version = selected_version(runtime)
    kind, key = ('ClipIntent', 'clip_id') if 'clip_id' in intent else ('FrameIntent', 'frame_id')
    require(selected_version(intent) == version, 'DIRECTOR_CONTRACT_MISMATCH', '/director_contract_version', 'target must retain its authored contract')
    validate(contract_type(kind, version), intent)
    nodes, required = _source_context(projected_graph, source_text, source_grid, runtime)
    by_id = {node.cid: node for node in nodes}
    plan_evidence = None
    lock_sources = set(by_id)
    if kind == 'ClipIntent' and ('clip_plan' in runtime or 'clip_plan_reference' in runtime):
        plan, reference = _target_clip_plan(runtime, intent)
        plan_evidence = {'plan': plan, 'reference': reference}
        lock_sources.add(plan['plan_id'])
        required = sorted(set(required) | {plan['plan_id'], reference['artifact_id']})
    require(set(intent['chr_ids']) <= set(by_id), 'UNKNOWN_SOURCE_ID', '/intent/chr_ids', 'target chronology absent from complete source')
    look = runtime['look_snapshots'][intent['scene_id']]
    validate('LookSnapshot', look)
    validate('EntityCatalog', runtime['catalog'])
    require(look['snapshot_id'] == intent['look_snapshot_id'] and look['scene_id'] == intent['scene_id']
        and look['look_revision'] == runtime['revision_stamp']['look_revision']
        and runtime['catalog']['project_id'] == runtime['project_id']
        and runtime['catalog']['catalog_revision'] == runtime['revision_stamp']['catalog_revision'],
        'STALE_CONTEXT', '/runtime_context', 'target source snapshots differ from pinned context')
    _intent_locks(intent, lock_sources, look)
    utterances = []
    for node in nodes:
        if not node.cid.startswith(('dlg_', 'spk_', 'dlgx_')):
            continue
        fields = node.fields
        text = fields.get('line', fields.get('text'))
        speaker = fields.get('speaker_id', fields.get('speaker'))
        if isinstance(text, str) and text and isinstance(speaker, str) and speaker in by_id:
            utterances.append({'utterance_id': node.cid, 'text': text, 'speaker_id': speaker,
                'source_extent': deepcopy(fields.get('extent')), 'authored_by': node.authored_by})
    selected_dialogue = intent.get('dialogue_ids', []) if kind == 'FrameIntent' else [row['utterance_id'] for row in intent['base_design']['dialogue_timing']]
    require(set(selected_dialogue) <= {row['utterance_id'] for row in utterances}, 'DIALOGUE_OWNER_REQUIRED', '/intent/dialogue', 'exact authored text and canonical speaker must resolve before directing')
    context = _manifest(runtime, source_text, required, target_id=intent[key], look_snapshot_id=look['snapshot_id'])
    authored_sources = [_source(node) for node in nodes]
    authored_edges = [edge for edge in projected_graph.get('edges', []) if edge.get('from_cid') in required]
    chronology = [node.cid for node in nodes if node.cid.startswith('chr_')]
    cached = {'format': 'storyatom.cached_story_context/v1', 'scope': runtime['scope'],
        'authoring_revision': runtime['revision_stamp']['story_revision'],
        'source_reference': runtime['source_reference'], 'source_sha256': runtime['source_sha256'],
        'source_text': source_text, 'source_grid': source_grid, 'graph_reference': runtime['graph_reference'],
        'authored_sources': authored_sources, 'utterances': utterances, 'authored_edges': authored_edges,
        'complete_chronology_ids': chronology, 'required_ids': required,
        'graph_reading_contract': 'chr_spine_v1'}
    cached['graph_sha256'] = digest({
        'authored_sources': authored_sources, 'authored_edges': authored_edges,
        'complete_chronology_ids': chronology, 'source_sha256': runtime['source_sha256'],
        'graph_reference': runtime['graph_reference']})
    if plan_evidence is not None:
        cached['accepted_clip_plan'] = plan_evidence
    target = _target_slice(intent, nodes)
    story_slice = {key: cached[key] for key in (
        'scope', 'source_reference', 'source_sha256', 'source_text', 'source_grid',
        'graph_reference', 'authored_sources', 'utterances', 'authored_edges',
        'complete_chronology_ids', 'required_ids') if key in cached}
    story_slice.update(format='storyatom.production_story_slice/v1',
        target_chr_ids=intent['chr_ids'], cached_story_context=cached, target_slice=target)
    if 'accepted_clip_plan' in cached:
        story_slice['accepted_clip_plan'] = cached['accepted_clip_plan']
    return {'context_manifest': context, 'story_slice': story_slice, 'cached_story_context': cached,
            'target_slice': target}


def _clip_assignments(nodes, runtime):
    """Copy W10's actual clock/partition; never supply default silent timing."""
    assignment = runtime['assignment']
    policy = assignment.get('clip_policy')
    require(isinstance(policy, dict) and 'allowed_changes' in policy and 'locks' in policy,
        'DIRECTOR_POLICY_REQUIRED', '/assignment/clip_policy', 'explicit clip editing authority required')
    accepted = assignment.get('accepted_frames')
    require(isinstance(accepted, list) and bool(accepted), 'ACCEPTED_FRAMES_REQUIRED', '/assignment/accepted_frames', 'exact complete accepted frame records required')
    by_id = {}
    for row in accepted:
        validate('FrameIntent', row['intent'])
        validate('ArtifactRef', row['record']['artifact'])
        require(row['frame_id'] == row['intent']['frame_id'] and bool(row.get('acceptance_id'))
            and row['frame_id'] not in by_id, 'ACCEPTED_FRAMES_REQUIRED', '/assignment/accepted_frames', 'unique exact accepted intent/take binding required')
        by_id[row['frame_id']] = row
    source = {node.cid: node for node in nodes}
    result, flattened, spoken = [], [], []
    for allocation in assignment['scene_allocations']:
        scene = allocation['scene_id']
        plans = [node for node in nodes if node.cid.startswith('video_')
            and node.fields.get('video_clip_plan_v2', {}).get('container_id') == scene]
        require(len(plans) == 1, 'CLIP_PLANNER_REQUIRED', '/video_clip_plan_v2', 'one current authored W10 clip plan per scene required')
        require(not plans[0].stale, 'STALE_VIDEO_CLOCK', '/video_clip_plan_v2', 'repair the old clip timing through its owner before reusing it')
        fields = plans[0].fields
        planner, acting, motion = (fields.get(key) for key in ('video_clip_plan_v2', 'video_acting_plan_v2', 'video_motion_plan_v2'))
        require(isinstance(acting, dict) and isinstance(motion, dict) and not acting.get('findings')
            and acting.get('container_id') == scene and motion.get('container_id') == scene,
            'VIDEO_PERFORMANCE_REQUIRED', '/video_acting_plan_v2', 'current authored timing and motion with resolved findings required')
        require(planner['clip_count'] == len(planner['clips'])
            and [clip['sequence'] for clip in planner['clips']] == list(range(1, len(planner['clips'])+1)),
            'CLIP_PARTITION', '/video_clip_plan_v2/clips', 'authored contiguous clip sequence required')
        for planned in planner['clips']:
            selected = [row['frame_id'] for row in planned['frames']]
            require(bool(selected) and len(selected) == len(set(selected)) and set(selected) <= set(by_id)
                and all(by_id[identity]['intent']['scene_id'] == scene for identity in selected),
                'CLIP_PARTITION', '/video_clip_plan_v2/clips/frames', 'W10 partition must name exact currently accepted frames')
            require(type(planned['primary_duration_s']) is int and 2 <= planned['primary_duration_s'] <= 10
                and planned['extension_budget_s'] == 0, 'CLIP_CLOCK_REPLAN', '/video_clip_plan_v2/clips', 'unsupported extension clock needs authored replan')
            duration = planned['primary_duration_s'] * 1000
            rows = [row for row in acting['dialogue_ownership'] if row['clip_id'] == planned['clip_id']]
            require(all(row['segment'] == 'primary' for row in rows + planned['speech'])
                and [row['dialogue_id'] for row in rows] == [row['dialogue_id'] for row in planned['speech']],
                'TIMING_CONFLICT', '/video_acting_plan_v2', 'planner and performance must preserve exact spoken ownership')
            timing = []
            for row in rows:
                utterance = source.get(row['dialogue_id'])
                require(utterance is not None and row['speaker_id'] == utterance.fields.get('speaker_id', utterance.fields.get('speaker')),
                        'DIALOGUE_OWNER_REQUIRED', '/video_acting_plan_v2', 'canonical speaker must match authored timing')
                require(type(row.get('start_s')) in (int, float) and type(row.get('end_s')) in (int, float),
                        'TIMING_CONFLICT', '/video_acting_plan_v2', 'authored timing must contain numeric seconds')
                start, end = Decimal(str(row['start_s']))*1000, Decimal(str(row['end_s']))*1000
                require(start.is_finite() and end.is_finite() and start == start.to_integral_value() and end == end.to_integral_value()
                    and 0 <= start < end <= duration, 'TIMING_CONFLICT', '/video_acting_plan_v2', 'exact authored milliseconds must fit the clip clock')
                timing.append({'utterance_id': row['dialogue_id'], 'start_ms': int(start), 'end_ms': int(end), 'delivery': row['delivery']})
                spoken.append(row['dialogue_id'])
            motions = [row for row in motion['clips'] if row['clip_id'] == planned['clip_id']]
            require(len(motions) == 1 and isinstance(motions[0].get('primary', {}).get('direction'), str)
                and bool(motions[0]['primary']['direction']), 'VIDEO_PERFORMANCE_REQUIRED', '/video_motion_plan_v2', 'exact motion performance required')
            intents = [by_id[identity]['intent'] for identity in selected]
            lanes = {intent['story_time']['lane_id'] for intent in intents}
            require(len(lanes) == 1, 'CLIP_LANE_REPLAN', '/video_clip_plan_v2', 'one clip cannot cross independent chronology lanes')
            ordered = lambda values: list(dict.fromkeys(values))
            result.append({'clip_id': planned['clip_id'], 'scene_id': scene,
                'chr_ids': ordered(cid for intent in intents for cid in intent['chr_ids']), 'lane_id': next(iter(lanes)),
                'required_variant_ids': ordered(cid for intent in intents for cid in intent['required_variant_ids']),
                'eligible_variant_ids': ordered(cid for intent in intents for cid in intent['eligible_variant_ids']),
                'required_frame_ids': selected, 'opening_frame_id': selected[0], 'selection_mode': 'exact',
                'look_snapshot_id': runtime['look_snapshots'][scene]['snapshot_id'],
                'allowed_changes': policy['allowed_changes'], 'locks': policy['locks'],
                'base_design': {'selected_frame_ids': selected, 'target_duration_ms': duration,
                    'dialogue_timing': timing, 'performance': motions[0]['primary']['direction'],
                    'end_condition': planned['tail_state']['intent']}})
            flattened.extend(selected)
    require(flattened == [row['frame_id'] for row in accepted], 'CLIP_PARTITION', '/accepted_frames', 'complete accepted frame order must be covered exactly once')
    required_speech = {identity for row in accepted for identity in row['intent']['dialogue_ids']}
    require(len(spoken) == len(set(spoken)) and set(spoken) == required_speech,
            'DIALOGUE_COVERAGE_INCOMPLETE', '/video_acting_plan_v2', 'every covered speech unit must be performed exactly once')
    return result


def prepare_production_authoring(*, projected_graph: dict, source_text: str, runtime_context: dict) -> dict:
    runtime = deepcopy(runtime_context)
    version = selected_version(runtime)
    require(runtime.get('format') == 'storyatom.director_runtime/v1' and runtime.get('phase') in ('coverage', 'clips'),
            'INVALID_RUNTIME', '/runtime_context', 'explicit coverage or clips runtime required')
    phase = runtime['phase']
    for name, value in (('RevisionStamp', runtime['revision_stamp']), ('EntityCatalog', runtime['catalog']),
                        ('BudgetPlan', runtime['budget_plan']), ('ArtifactRef', runtime['source_reference']),
                        ('ArtifactRef', runtime['graph_reference'])):
        validate(name, value)
    nodes, source_required = _source_context(projected_graph, source_text, runtime.get('source_grid'), runtime)
    chronologies = [node.cid for node in nodes if node.cid.startswith('chr_')]
    require(bool(chronologies), 'CHRONOLOGY_REQUIRED', '/projected_graph', 'complete scoped chronology required')
    known = {node.cid for node in nodes}
    # Do not mark old frame/image/video references required for replacement
    # coverage. They remain inspectable history in the whole graph.
    story_nodes = [node for node in nodes if not node.cid.startswith(('frame_', 'image_', 'video_', 'media_'))]
    required = set(chronologies)
    for node in story_nodes:
        required.update(_explicit_ids(node.fields))
    missing = required - known
    require(not missing, 'SOURCE_CLOSURE_MISSING', '/required_ids', 'missing exact authored objects: ' + ','.join(sorted(missing)))
    revision, catalog, budget = runtime['revision_stamp'], runtime['catalog'], runtime['budget_plan']
    require(catalog['project_id'] == runtime['project_id'] and catalog['story_revision'] == revision['story_revision']
        and catalog['catalog_revision'] == revision['catalog_revision'] and catalog['look_revision'] == revision['look_revision']
        and budget['budget_revision'] == revision['budget_revision'], 'STALE_CONTEXT', '/runtime_context', 'runtime snapshots differ from assigned revisions')
    looks = runtime.get('look_snapshots')
    require(isinstance(looks, dict) and bool(looks), 'LOOK_REQUIRED', '/look_snapshots', 'resolved look per assigned scene required')
    for scene_id, look in looks.items():
        validate('LookSnapshot', look)
        require(scene_id == look['scene_id'] and look['look_revision'] == revision['look_revision'], 'STALE_LOOK', '/look_snapshots', 'look belongs to another scene or revision')
    assignment = runtime['assignment']
    require(set(assignment.get('approved_omission_chr_ids', [])) <= set(chronologies)
        and set(assignment.get('permitted_treatments_by_chr', {})) <= set(chronologies),
        'UNKNOWN_SOURCE_ID', '/assignment', 'treatment authority must refer to exact scoped chronology')
    catalog_sources = {identity for entry in catalog['entries'] for identity in [entry['entity_id'], *entry['source_ids'], *entry['context_ids']]}
    catalog_sources.update(identity for entry in catalog['entries'] for variant in entry['variants'] for identity in variant['component_ids'])
    require(catalog_sources <= known, 'CATALOG_SOURCE_MISSING', '/catalog', 'catalog identity and state components must resolve to authored sources')
    require(assignment['coverage_revision'] == revision['coverage_revision']
        and assignment['scene_allocations'] == budget['scene_allocations'], 'STALE_BUDGET', '/assignment', 'coverage IDs and numerical allocations are pinned')
    scene_ids = [row['scene_id'] for row in budget['scene_allocations']]
    require(set(scene_ids) <= known and set(scene_ids) <= set(looks), 'SCENE_CONTEXT_REQUIRED', '/scene_allocations', 'every allocated scene needs its authored record and resolved look')
    if phase == 'clips':
        projected_assignments = _clip_assignments(nodes, runtime)
        require('clip_assignments' not in assignment or assignment['clip_assignments'] == projected_assignments,
                'UNTRUSTED_CLIP_ASSIGNMENT', '/assignment', 'clip clock is projected from authored W10 records only')
        assignment['clip_assignments'] = projected_assignments
        require(bool(assignment.get('clip_assignments')) and bool(assignment.get('accepted_frames')),
                'CLIP_ASSIGNMENT_REQUIRED', '/assignment', 'exact authored clip assignments and accepted media required')
        for clip in assignment['clip_assignments']:
            require(isinstance(clip.get('base_design'), dict) and 'dialogue_timing' in clip['base_design']
                and 'allowed_changes' in clip and 'locks' in clip, 'CLIP_ASSIGNMENT_REQUIRED', '/assignment/clip_assignments', 'explicit authored timing, references and permissions required')
    # Assignment contains explicit director authority; absent policy cannot
    # silently become unrestricted permissions or default empty locks.
    require(phase != 'coverage' or isinstance(assignment.get('frame_policy'), dict) and all(
        key in assignment['frame_policy'] for key in ('allowed_changes', 'locks')),
        'DIRECTOR_POLICY_REQUIRED', '/assignment/frame_policy', 'coverage owner needs explicit director editing policy')
    require(isinstance(runtime.get('request_id'), str) and runtime['request_id'], 'ASSIGNED_ID_REQUIRED', '/request_id', 'durable owner request ID required')
    context = _manifest(runtime, source_text, source_required, target_id=runtime['request_id'],
        look_snapshot_id=looks[scene_ids[0]]['snapshot_id'])
    owned_identity = _server_owned_coverage(runtime)
    require(not version or phase == 'coverage', 'WRONG_OWNER', '/phase', 'new clip contracts use the accepted-frame clip authoring stages')
    output_schema = _output_schema(phase, owned_identity, version)
    task = {'projected_graph': projected_graph, 'source_text': source_text, 'runtime_context': runtime,
        'complete_chronology_ids': chronologies, 'authored_sources': [_source(node) for node in nodes],
        'authored_edges': [edge for edge in projected_graph.get('edges', []) if edge.get('from_cid') in source_required],
        'required_dialogue_ids': [node.cid for node in nodes if node.cid.startswith(('spk_', 'dlgx_'))],
        'context_manifest': context}
    instruction = PROMPT.read_text(encoding='utf-8')
    if _sequential_coverage(runtime):
        instruction = instruction.replace('within the supplied numerical scene\nallocations',
            'under the sequential coverage policy below').replace('multiple approved slots', 'multiple frames').replace(
            'an authorized frame budget too small\nto carry the required story needs_replan',
            'missing source authority requires explicit owner input')
        instruction += ('\nCoverage policy: sequential. The scene_allocations numbers and BudgetPlan frame counts '
            'are legacy schema padding, NOT scene quotas or production limits. Preserve scene_allocations '
            'unchanged only for wire compatibility. Author as many truthful frames as complete source coverage '
            'requires; do not return FrameBudgetTooSmall because of that padding. production_guidance.desired_frame_count '
            'is pacing guidance only. Combine compatible moments without inventing filler or omitting required moments. '
            'Morpheus reserves each actual provider request under the separate financial authorization.\n')
    if owned_identity:
        instruction = instruction.replace('Preserve scene_allocations unchanged only for wire compatibility.',
            'The server supplies scene_allocations for wire compatibility.')
        instruction += ('\nCoverage identity policy: server-owned. Author coverage content only. Do not emit '
            'coverage_revision, parent_revision, budget_revision or scene_allocations in result. '
            'The server composes those fields from the immutable assignment after semantic validation. '
            'Scene eligibility, source coverage, editing locks and all frame constraints still apply.\n')
    record = {'format': FORMAT, 'request_id': runtime['request_id'], 'phase': phase,
        'owner': 'coverage_planner' if phase == 'coverage' else 'video_performance_agent',
        'instruction': instruction, 'response_schema': output_schema, 'task': task}
    if version:
        record['director_contract_version'] = version
        record['instruction'] += '\n' + PROMPT.with_name('ms_director_semantics_v2.md').read_text(encoding='utf-8')
    return {**record, 'request_sha256': digest(record)}


def accept_production_authoring(*, prepared: dict, raw_response: str) -> dict:
    return _accept_production_authoring(prepared=prepared, raw_response=raw_response)


def compose_coverage_content(*, prepared: dict, raw_response: str) -> dict:
    """Explicit deterministic projection of retained coverage content.

    Archived request/response bytes remain unchanged. This command claims no
    provider work: only server-owned identity is composed, followed by every
    normal schema, source, allocation, chronology and authority validation.
    The legacy acceptance command retains its strict assignment checks.
    """
    return _accept_production_authoring(prepared=prepared, raw_response=raw_response, compose_identity=True)


def _accept_production_authoring(*, prepared: dict, raw_response: str, compose_identity=False) -> dict:
    receipt = {'format': 'storyatom.production_authoring_receipt/v1', 'request_id': prepared.get('request_id'),
        'raw_response': raw_response, 'raw_response_sha256': hashlib.sha256(raw_response.encode()).hexdigest(),
        'status': 'rejected', 'result': None, 'diagnostic': None}
    try:
        original = deepcopy(prepared)
        claimed = original.pop('request_sha256', None)
        require(claimed == digest(original), 'STALE_OWNER_REQUEST', '/request_sha256', 'owner request changed')
        runtime = prepared['task']['runtime_context']
        version = selected_version(runtime)
        require(selected_version(prepared) == version, 'DIRECTOR_CONTRACT_MISMATCH', '/director_contract_version', 'saved request contract changed')
        native_owned = _server_owned_coverage(runtime)
        require(not compose_identity or prepared['phase'] == 'coverage',
                'INVALID_COVERAGE_IDENTITY_POLICY', '/phase', 'identity composition is coverage-only')
        require(prepared['response_schema'] == _output_schema(prepared['phase'], native_owned, version), 'SCHEMA_DRIFT', '/response_schema', 'canonical schema changed')
        value = json.loads(raw_response, object_pairs_hook=_strict_object)
        digest(value)
        owned = native_owned or compose_identity
        model_value = deepcopy(value)
        discarded = []
        if owned and isinstance(model_value, dict) and isinstance(model_value.get('result'), dict):
            discarded = [name for name in COVERAGE_IDENTITY_FIELDS if name in model_value['result']]
            for name in COVERAGE_IDENTITY_FIELDS:
                model_value['result'].pop(name, None)
        output_schema = _output_schema('coverage', True, version) if owned else prepared['response_schema']
        error = next(Draft202012Validator(output_schema).iter_errors(model_value), None)
        require(error is None, 'INVALID_SHAPE', '/', 'owner output must match the complete canonical schema')
        require(value['request_id'] == prepared['request_id'], 'WRONG_REQUEST', '/request_id', 'owner answered another assignment')
        if value['status'] != 'ready':
            require(any(error['severity'] == 'blocking' for error in value['errors']), 'MISSING_ERROR', '/errors', 'non-ready owner output needs blocking diagnostics')
            return {**receipt, 'status': value['status'], 'response': value}
        assignment, result = runtime['assignment'], deepcopy(model_value['result'])
        if owned:
            require(assignment['coverage_revision'] == runtime['revision_stamp']['coverage_revision']
                and runtime['budget_plan']['budget_revision'] == runtime['revision_stamp']['budget_revision']
                and assignment['scene_allocations'] == runtime['budget_plan']['scene_allocations'],
                'STALE_BUDGET', '/assignment', 'server assignment must match its frozen runtime')
            assigned = {name: deepcopy(assignment[name]) for name in COVERAGE_IDENTITY_FIELDS if name != 'budget_revision'}
            assigned['budget_revision'] = runtime['budget_plan']['budget_revision']
            result.update(assigned)
            receipt['coverage_identity_projection'] = {'format': COVERAGE_IDENTITY_POLICY,
                'source_request_sha256': claimed, 'source_response_sha256': receipt['raw_response_sha256'],
                'assigned': assigned, 'discarded_model_fields': discarded}
        variants = {variant['variant_id'] for entry in runtime['catalog']['entries'] for variant in entry['variants']}
        if prepared['phase'] == 'coverage':
            validate(contract_type('CoveragePlan', version), result)
            require(result['coverage_revision'] == assignment['coverage_revision'] and result['parent_revision'] == assignment['parent_revision']
                and result['budget_revision'] == runtime['budget_plan']['budget_revision'] and result['scene_allocations'] == assignment['scene_allocations'],
                'ASSIGNMENT_CHANGED', '/result', 'coverage revisions and numerical allocation changed')
            frames = result['frame_intents']
            require({frame['scene_id'] for frame in frames} <= {row['scene_id'] for row in assignment['scene_allocations']},
                    'FRAME_ALLOCATION', '/frame_intents', 'unallocated scene cannot receive extra frames')
            ids = [frame['frame_id'] for frame in frames]
            require(len(ids) == len(set(ids)), 'DUPLICATE_FRAME', '/frame_intents', 'coverage frame IDs must be unique')
            accounts = result['moment_accounts']
            chr_ids = prepared['task']['complete_chronology_ids']
            require(len(accounts) == len(chr_ids) and {row['chr_id'] for row in accounts} == set(chr_ids),
                    'COVERAGE_INCOMPLETE', '/moment_accounts', 'every complete-story chronology moment needs exactly one account')
            require(not result['unmet_required_chr_ids'], 'COVERAGE_INCOMPLETE', '/unmet_required_chr_ids', 'ready coverage cannot omit required story')
            for allocation in assignment['scene_allocations']:
                group = [frame for frame in frames if frame['scene_id'] == allocation['scene_id']]
                require((bool(group) if _sequential_coverage(runtime) else len(group) == allocation['target'])
                        and [frame['ordinal'] for frame in group] == list(range(1, len(group) + 1)),
                        'FRAME_ALLOCATION', '/frame_intents', 'scene count/order differs from authorized allocation')
            for frame in frames:
                validate(contract_type('FrameIntent', version), frame)
                _intent_locks(frame, set(prepared['task']['context_manifest']['loaded_ids']),
                    runtime['look_snapshots'].get(frame['scene_id']))
                require(frame['scene_id'] in runtime['look_snapshots'] and frame['look_snapshot_id'] == runtime['look_snapshots'][frame['scene_id']]['snapshot_id'],
                        'STALE_LOOK', '/frame_intents', 'frame must use resolved scene look')
                require(set(frame['chr_ids']) <= set(chr_ids) and set(frame['eligible_variant_ids']) <= variants,
                        'UNKNOWN_SOURCE_ID', '/frame_intents', 'unknown chronology or variant')
                source_ids = set(prepared['task']['context_manifest']['loaded_ids'])
                require(set(frame['evt_ids'] + frame['beat_ids'] + frame['dialogue_ids'] + frame['offscreen_entity_ids']) <= source_ids,
                        'UNKNOWN_SOURCE_ID', '/frame_intents', 'source references must resolve to authored records')
                require(frame['story_time']['checkpoint_chr_id'] in frame['chr_ids'] and frame['story_time']['lane_id'] in source_ids,
                        'UNKNOWN_SOURCE_ID', '/frame_intents/story_time', 'story checkpoint and lane must be authored')
                require(set(frame['allowed_changes']) <= set(assignment['frame_policy']['allowed_changes'])
                    and all(lock in frame['locks'] for lock in assignment['frame_policy']['locks']),
                        'DIRECTOR_POLICY_CHANGED', '/frame_intents', 'author cannot expand director editing authority')
            for account in accounts:
                mapped = [frame['frame_id'] for frame in frames if account['chr_id'] in frame['chr_ids']]
                require(account['frame_ids'] == mapped, 'COVERAGE_MAPPING', '/moment_accounts', 'account and frame chronology mappings disagree')
                require(account['treatment'] != 'uncovered' and (account['treatment'] != 'shown' or bool(mapped)), 'COVERAGE_INCOMPLETE', '/moment_accounts', 'ready coverage needs its declared depiction')
                require(account['treatment'] != 'approved_omission' or account['chr_id'] in assignment.get('approved_omission_chr_ids', []),
                        'OMISSION_UNAUTHORIZED', '/moment_accounts', 'omission needs prior explicit approval')
                require(account['treatment'] not in ('audio', 'implied') or account['treatment'] in assignment.get('permitted_treatments_by_chr', {}).get(account['chr_id'], []),
                        'OMISSION_UNAUTHORIZED', '/moment_accounts', 'implicit or audio-only coverage needs authored treatment authority')
                require(not account['clip_ids'], 'FUTURE_CLIP_CLAIM', '/moment_accounts/clip_ids', 'coverage preparation cannot claim clips before clip authoring')
            covered_dialogue = {identity for frame in frames for identity in frame['dialogue_ids']}
            require(set(prepared['task']['required_dialogue_ids']) <= covered_dialogue,
                    'DIALOGUE_COVERAGE_INCOMPLETE', '/frame_intents/dialogue_ids', 'complete scoped delivered speech must remain assigned to coverage')
        else:
            clips = result['clip_intents']
            expected = assignment['clip_assignments']
            require([clip['clip_id'] for clip in clips] == [clip['clip_id'] for clip in expected], 'CLIP_SELECTION', '/clip_intents', 'preserve complete authored ordered clip partition')
            for clip, pinned in zip(clips, expected, strict=True):
                validate('ClipIntent', clip)
                _intent_locks(clip, set(prepared['task']['context_manifest']['loaded_ids']))
                require(all(clip.get(key) == value for key, value in pinned.items() if key not in ('base_design', 'locks', 'allowed_changes'))
                    and all(clip['base_design'].get(key) == value for key, value in pinned['base_design'].items())
                    and set(clip['allowed_changes']) <= set(pinned['allowed_changes']) and all(lock in clip['locks'] for lock in pinned['locks']),
                    'ASSIGNMENT_CHANGED', '/clip_intents', 'pinned clip timing, partition or authority changed')
                artifacts = {row['record']['artifact']['artifact_id'] for row in assignment['accepted_frames']}
                artifacts.update(asset['artifact']['artifact_id'] for entry in runtime['catalog']['entries'] for variant in entry['variants'] for asset in variant['assets'])
                require(all(ref['artifact_id'] in artifacts for ref in clip['base_design']['references']),
                        'UNKNOWN_SOURCE_ID', '/clip_intents/base_design/references', 'clip reference must bind actual accepted take or canonical catalog asset')
        accepted_response = {**value, 'result': result} if owned else value
        return {**receipt, 'status': 'accepted', 'response': accepted_response, 'result': result, 'result_sha256': digest(result)}
    except (ContractError, ValueError, TypeError, KeyError) as exc:
        return {**receipt, 'diagnostic': {'code': getattr(exc, 'code', 'INVALID_RESPONSE'), 'pointer': getattr(exc, 'pointer', '/')}}
