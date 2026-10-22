"""Pinned Story Atom semantics evaluated under the local project transaction.

Rows and their graph projection live together in project_graph.json. SQLite
serializes writers; it never owns canonical Story Atom state. No network calls.
"""
from __future__ import annotations

import copy
from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
import subprocess
from uuid import uuid4

from jsonschema import Draft202012Validator
from contracts.local_mcp_runtime import ContractError, confined

CORE = frozenset('story_atom_start story_atom_next story_atom_submit story_atom_change story_atom_find story_atom_node story_atom_window story_atom_source story_atom_add_source story_atom_run story_atom_projects story_atom_workspace story_atom_flags story_atom_rebase story_atom_skill'.split())
CORE |= frozenset({'get_skill', 'list_projects', 'list_documents', 'open_project', 'get_project_state'})
STATE_ID = '__story_atom_core__'
STATE_TYPE = 'story_atom_core_state'
BRIDGE = Path(__file__).parent / 'story_atom_core/bridge.mjs'


def state_of(doc):
    records = [n for n in doc['nodes'] if n['id'] == STATE_ID]
    if not records:
        return {'tables': {}, 'jobLease': None}
    if len(records) != 1 or records[0]['type'] != STATE_TYPE:
        raise ContractError('invalid Story Atom state record')
    state = records[0]['fields']
    if state.get('format') != 1:
        raise ContractError('unsupported Story Atom state format')
    return copy.deepcopy(state)


def schema_for(name, snapshot):
    schema = copy.deepcopy(snapshot['tools'][name]['sourceInputSchema'])
    schema.setdefault('properties', {})['expectedRevision'] = {'type': 'integer', 'minimum': 0}
    if name == 'story_atom_submit':
        schema['properties']['leaseId'] = {'type': 'string', 'minLength': 1}
    return schema


def is_write(name, args):
    if name in {'story_atom_start', 'story_atom_add_source', 'story_atom_change', 'story_atom_submit'}:
        return True
    if name == 'story_atom_projects':
        return args.get('action') == 'create'
    if name == 'story_atom_workspace':
        return args.get('action') not in {'list', 'read', 'form'}
    if name == 'story_atom_flags':
        return bool(args.get('entries'))
    return name == 'story_atom_rebase' and bool(args.get('rebase'))


def _source_text(root, args):
    """Local source paths only; cloud upload URLs are outside the local contract."""
    if sum(k in args for k in ('text', 'source_path', 'file')) != 1:
        raise ContractError('choose exactly one source: text or local source_path')
    if 'file' in args:
        raise ContractError('remote upload objects are disabled; use a project-local source_path')
    if 'text' in args:
        return args['text']
    path = confined(root, args['source_path'])
    if path.suffix.lower() == '.pdf':
        from pypdf import PdfReader
        return '\n'.join(page.extract_text() or '' for page in PdfReader(path).pages)
    if path.suffix.lower() == '.docx':
        completed = subprocess.run(['node', str(BRIDGE.with_name('extract_docx.mjs'))],
                                   input=path.read_bytes(), capture_output=True,
                                   timeout=30, env=_node_env(),
                                   creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0)
        if completed.returncode:
            raise ContractError(completed.stderr.decode('utf-8').strip())
        return completed.stdout.decode('utf-8')
    if path.suffix.lower() not in {'.txt', '.md', '.fountain', '.fdx'}:
        raise ContractError('unsupported local source format')
    return path.read_text(encoding='utf-8-sig')


def _node_env():
    return {k: v for k, v in os.environ.items() if k.upper() in {'PATH', 'SYSTEMROOT', 'WINDIR', 'TEMP', 'TMP', 'PATHEXT'}}


def _evaluate(name, args, tables, source_info=None):
    # Do not inherit provider credentials or Node preload options into the core.
    env = _node_env()
    flags = subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0
    completed = subprocess.run(['node', str(BRIDGE)], input=json.dumps({'operation': name, 'arguments': args, 'tables': tables, 'sourceInfo': source_info}),
                               text=True, encoding='utf-8', capture_output=True, timeout=120, env=env, creationflags=flags)
    try:
        out = json.loads(completed.stdout)
    except ValueError as exc:
        raise ContractError('local Story Atom evaluator failed: ' + completed.stderr[-2000:]) from exc
    if completed.returncode or 'error' in out:
        raise ContractError(out.get('error', 'local evaluator failed') + (': ' + json.dumps(out['problems']) if out.get('problems') else ''))
    return out


def _project(doc, state):
    """Rebuild navigator projection from the same canonical transaction rows."""
    tables = state['tables']
    prior_ids = {n['id'] for n in doc['nodes'] if n.get('fields', {}).get('_storyAtomProjection')}
    nodes = [n for n in doc['nodes'] if n['id'] not in prior_ids and n['id'] != STATE_ID]
    # Native state cannot silently hide or overwrite legacy graph content.
    if nodes and not any(n['id'] == STATE_ID for n in doc['nodes']):
        raise ContractError('legacy graph migration required: native project must start in an empty project folder')
    auxiliary_ids = {n['id'] for n in nodes}
    for table, typ in [('sa_nodes', None), ('sa_time_points', 'time_point'), ('sa_sources', 'source'), ('sa_workspaces', 'workspace'), ('sa_flags', 'flag'), ('sa_runs', 'ingest_run')]:
        for row in tables.get(table, []):
            if row['id'] in auxiliary_ids:
                raise ContractError('native node ID collides with auxiliary record')
            nodes.append({'id': row['id'], 'type': typ or row['kind'], 'fields': {**row, '_storyAtomProjection': True}})
    nodes.append({'id': STATE_ID, 'type': STATE_TYPE, 'fields': {'format': 1, **state}})
    doc['nodes'] = nodes
    ids = {n['id'] for n in nodes}
    for edge in tables.get('sa_edges', []):
        if edge['parent_id'] not in ids:
            nodes.append({'id':edge['parent_id'], 'type':'pending_reference', 'fields':{'_storyAtomProjection':True}})
            ids.add(edge['parent_id'])
    auxiliary_edges = [e for e in doc['edges'] if e['from'] in auxiliary_ids or e['to'] in auxiliary_ids]
    doc['edges'] = auxiliary_edges + [{'from': e['parent_id'], 'to': e['child_id'], 'relation': 'born_from'} for e in tables.get('sa_edges', [])]
    projects = tables.get('sa_projects', [])
    doc['projectId'] = projects[0]['id'] if projects else None


def call_core(service, name, arguments):
    args = copy.deepcopy(arguments)
    schema = schema_for(name, service._schema_snapshot())
    errors = list(Draft202012Validator(schema).iter_errors(args))
    if errors:
        raise ContractError('invalid arguments: ' + errors[0].message)
    write = is_write(name, args)
    if write and 'expectedRevision' not in args:
        raise ContractError('expectedRevision is required for mutation')
    source_info = None
    if name in {'story_atom_start', 'story_atom_add_source'}:
        if 'source_path' in args:
            path = confined(service.root, args['source_path'])
            source_info = {'file_name':path.name, 'format':path.suffix.lower().lstrip('.')}
        args['text'] = _source_text(service.root, args)
        args.pop('source_path', None)
        args.pop('file', None)
    # This lock is shared with graph_import and every other existing writer.
    # It is OS/process-scoped: evaluator/host death releases it without a stale
    # daemon lease. An outstanding coordinator lease must still be respected.
    with closing(sqlite3.connect(service.store.db_path, timeout=10, isolation_level='IMMEDIATE')) as db, db:
        db.execute('BEGIN IMMEDIATE')
        doc = service.store.read()
        service._check_revision(arguments, doc)
        state = state_of(doc)
        if args.get('project_id') and args['project_id'] != doc['projectId']:
            raise ContractError('project ID does not match this store')
        if write or name == 'story_atom_next':
            if db.execute('SELECT 1 FROM project_lease WHERE slot=1').fetchone():
                raise ContractError('single-writer lease already held')
        if name == 'story_atom_submit':
            lease = state.get('jobLease')
            if not lease or lease['job'] != args['job'] or lease['leaseId'] != args.get('leaseId'):
                raise ContractError('missing or invalid workflow job lease')
            if lease['revision'] != doc['revision']:
                raise ContractError('stale workflow job lease; call story_atom_next again')
        out = _evaluate(name, {k:v for k,v in args.items() if k not in {'expectedRevision', 'leaseId'}}, state['tables'], source_info)
        result = out['result']
        next_state = {**state, 'tables': out['tables']}
        if name == 'story_atom_submit' and result.get('accepted'):
            next_state['jobLease'] = None
        changed = next_state != state
        job_result = result if name == 'story_atom_next' else result.get('next') if name in {'story_atom_start', 'story_atom_add_source'} or name == 'story_atom_submit' and result.get('accepted') else None
        if isinstance(job_result, dict) and job_result.get('job') and not job_result.get('done'):
            lease = state.get('jobLease')
            if changed or not lease or lease['job'] != job_result['job'] or lease['revision'] != doc['revision']:
                next_state['jobLease'] = {'job':job_result['job'], 'leaseId':'job-lease-'+uuid4().hex, 'revision':doc['revision']+1}
                changed = True
            job_result['leaseId'] = next_state['jobLease']['leaseId']
            job_result['revision'] = doc['revision'] + int(changed)
        if changed:
            if not write and name != 'story_atom_next':
                raise ContractError('read-only core operation attempted to change state')
            _project(doc, next_state)
            doc['revision'] += 1
            service.store._write(doc)
            db.execute('DELETE FROM graph_index')
            db.execute('INSERT INTO graph_index VALUES (?, ?, ?)', (doc['revision'],len(doc['nodes']),len(doc['edges'])))
        return {**result, 'revision': doc['revision']}
