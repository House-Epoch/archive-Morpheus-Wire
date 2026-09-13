"""Exact source projection for director preparation, without authoring intents.

This exporter is deliberately separate from executable generation packages.
Current package fields cannot safely supply the new director's permissions,
coverage, resolved look or cloud budget. Those missing owners remain explicit;
source closure completion alone never marks a director call ready.
"""
from __future__ import annotations

from copy import deepcopy
from typing import Any

from storyatom import canon
from storyatom.context.closure import resolve_required
from storyatom.contracts import ContractError, digest
from storyatom.package.handoff import compile_generation_handoff
from storyatom.package.scoped import scoped

CATALOG_PREFIXES = ('cast_', 'age_', 'state_', 'xtr_', 'crd_', 'prop_', 'mode_', 'loc_', 'subloc_', 'spc_')


def _explicit_ids(value):
    """Only complete canonical reference values, never mentions in prose.

    Field names such as `chr_ids` resemble legal handles. They are schema keys,
    not missing story objects; dictionary keys therefore cannot create edges.
    """
    if isinstance(value, str):
        from storyatom.contracts.graph_authority import is_legacy_record
        if is_legacy_record(value):
            return
        matches = canon.find_cids(value)
        if len(matches) == 1 and matches[0][:2] == (0, len(value)):
            yield value
    elif isinstance(value, dict):
        for key, item in value.items():
            if canon.is_audit_field(str(key)) or key == 'authored_by':
                continue
            if key == 'tags':
                # Agent names such as cast_agent/prop_agent are provenance,
                # not cast/prop handles. The canonical lane tag is the one
                # tag that identifies an actual story object.
                if isinstance(item, dict):
                    yield from _explicit_ids(item.get('lane'))
                continue
            yield from _explicit_ids(item)
    elif isinstance(value, (list, tuple)):
        for item in value:
            yield from _explicit_ids(item)


def _source(node):
    return {'object_id': node.cid, 'scope': node.scope, 'authored_by': node.authored_by,
            'wave': node.wave, 'fields': deepcopy(node.fields), 'body': node.body,
            'locked': deepcopy(node.locked), 'stale': node.stale, 'stale_reason': node.stale_reason}


def compile_director_context(store: Any, *, target_id: str, scope: str | None = None,
                             max_objects: int = 100_000) -> dict:
    """Export a real package and its explicit source closure from one scope.

    Compatible with ProjectedStore rehydrated from cloud Story Atom JSON. The
    caller must persist the resulting manifest to Storage before relying on it.
    No local file, provider, queue or acceptance state is created here.
    """
    view = store if scope is None or getattr(store, 'scope', None) == scope else scoped(getattr(store, 'base', store), scope)
    handoff = compile_generation_handoff(view, scope=scope)
    matches = [row for row in handoff['packages'] if row.get('package_kind') in ('frame', 'clip')
               and target_id in (row.get('frame_id'), row.get('clip_id'))]
    if len(matches) != 1:
        raise ContractError('DIRECTOR_TARGET', '/target_id', 'one exact authored frame or clip package required')
    package = deepcopy(matches[0])
    frame_ids = [target_id] if package['package_kind'] == 'frame' else package.get('frames_consumed', [])
    if not isinstance(frame_ids, list) or not frame_ids or len(frame_ids) != len(set(frame_ids)):
        raise ContractError('FRAME_SELECTION', '/frames_consumed', 'authored ordered frame partition required')
    roots = list(frame_ids)
    # Read actual media leaves if present; their IDs are the package system's
    # established projection identities, never newly authored frame/clip IDs.
    for frame_id in frame_ids:
        for prefix in ('image_', 'video_'):
            identity = prefix + frame_id
            if view.node(identity) is not None:
                roots.append(identity)
    closure = resolve_required(roots, revision=handoff['authoring_revision'],
        lookup=lambda identity, _revision: view.node(identity),
        dependencies=lambda node: _explicit_ids(node.fields), max_objects=max_objects)
    sources = [_source(node) for node in closure.records.values()]
    catalog = [_source(node) for node in view.nodes() if node.cid.startswith(CATALOG_PREFIXES)]
    if len(sources) + len(catalog) > max_objects:
        raise ContractError('CONTEXT_OVERFLOW', '/catalog', 'source and catalog exceed configured object capacity')
    coverage = []
    gaps = [{'code': 'SOURCE_MISSING', 'object_id': identity, 'pointer': '', 'owner': 'story_atom'}
            for identity in closure.unresolved_ids]
    for frame_id in frame_ids:
        node = closure.records.get(frame_id)
        if node is None:
            continue
        fields = node.fields
        # Many chronology records may feed a frame; several frames may share
        # one chronology record. Preserve authored arrays without allocation.
        chr_ids = fields.get('chr_ids')
        if not isinstance(chr_ids, list) or not chr_ids or any(not isinstance(cid, str) or not cid.startswith('chr_') for cid in chr_ids):
            gaps.append({'code': 'COVERAGE_MAPPING_MISSING', 'object_id': frame_id,
                         'pointer': '/chr_ids', 'owner': 'frame_agent'})
        coverage.append({'frame_id': frame_id, 'chr_ids': deepcopy(chr_ids),
            'evt_id': deepcopy(fields.get('evt_id')), 'evt_ids': deepcopy(fields.get('evt_ids')),
            'beat_id': deepcopy(fields.get('beat_id')), 'beat_ids': deepcopy(fields.get('beat_ids')),
            'container_id': deepcopy(fields.get('container_id')), 'delivery_order': deepcopy(fields.get('delivery_order')),
            'source_sha256': digest(_source(node))})
    gaps.extend({'code': 'STALE_SOURCE', 'object_id': node.cid, 'pointer': '/stale', 'owner': node.authored_by or 'story_atom'}
                for node in closure.records.values() if node.stale)
    if not package.get('provider_ready'):
        gaps.append({'code': 'PACKAGE_NOT_READY', 'object_id': target_id, 'pointer': '/provider_ready', 'owner': 'story_atom'})
    requirements = [
        {'contract': 'FrameIntent' if package['package_kind'] == 'frame' else 'ClipIntent',
         'owner': 'frame_agent' if package['package_kind'] == 'frame' else 'video_performance_agent'},
        {'contract': 'CoveragePlan', 'owner': 'coverage_planner'},
        {'contract': 'LookSnapshot', 'owner': 'visual_development'},
        {'contract': 'ContextManifest', 'owner': 'morpheus_context'},
        {'contract': 'BudgetPlan', 'owner': 'morpheus_budget'},
    ]
    payload = {'format': 'storyatom.director_source_context/v1', 'target_id': target_id,
        'scope': scope, 'authoring_revision': handoff['authoring_revision'], 'package': package,
        'authored_sources': sources, 'catalog': catalog, 'coverage_edges': coverage,
        'required_ids': list(closure.required_ids), 'loaded_ids': list(closure.records),
        'unresolved_required_ids': list(closure.unresolved_ids), 'source_closure_complete': closure.complete,
        'director_ready': False, 'required_director_contracts': requirements,
        'gaps': gaps, 'package_gaps': deepcopy(handoff['gaps'])}
    return {**payload, 'source_context_sha256': digest(payload)}
