"""Freeze actual cloud reference plates and promote exact owner-reviewed looks."""
from __future__ import annotations

import asyncio
import hashlib
import json
import re
from copy import deepcopy
from pathlib import PurePosixPath
from uuid import UUID, uuid5

from persistence.assets.core import _storage_safe_object_path, guess_asset_kind
from pipeline.directing.media import _dimensions
from pipeline.directing.prompts import DirectorInputError
from pipeline.directing.visual_capacity import (
    frozen_renderer_constraints,
    require_renderer_capacity,
    visual_renderer_capacity,
)
from pipeline.directing.visual_preflight import preflight_visual_bible
from pipeline.production.board import digest
from pipeline.storyatom.contracts import contract_call


async def _attach(runtime, refs):
    from pipeline.directing.intent_authoring import _attach as attach
    await attach(runtime, refs)


async def _legacy_bytes(runtime, row, maximum_bytes):
    """Hydrate the indexed cloud version, never a previous worker's scratch."""
    project = runtime.identity['project_id']
    await runtime.cloud.authorize(project, runtime.identity['user_id'])
    logical = row.get('logical_path')
    if (row.get('project_id') != project or row.get('storage_bucket') != runtime.client.settings.asset_bucket
            or type(row.get('byte_size')) is not int or not 0 < row['byte_size'] <= maximum_bytes
            or not isinstance(row.get('checksum_sha256'), str)
            or not re.fullmatch(r'[a-f0-9]{64}', row['checksum_sha256'])
            or not isinstance(logical, str) or not logical or '\\' in logical or ':' in logical
            or any(part in {'', '.', '..'} for part in logical.split('/'))):
        raise DirectorInputError('Existing reference must have a bounded, checksummed project cloud identity')
    kind = guess_asset_kind(logical)
    if row.get('asset_kind') != kind or not (kind in {'cast_asset', 'location_asset', 'prop_asset'}
            or logical == 'graph/production_state.json'):
        raise DirectorInputError('Existing reference differs from its canonical media family')
    # Use the uploader's exact normalization, not a generic prefix allowance:
    # repeated underscores and Unicode project names have normalized keys.
    expected_keys = {_storage_safe_object_path(f'{project}/{logical}')}
    if kind in {'cast_asset', 'location_asset', 'prop_asset'}:
        expected_keys.add(_storage_safe_object_path(
            f"{project}/.objects/{kind}/{row['checksum_sha256']}{PurePosixPath(logical).suffix.lower()}"))
    if row.get('storage_object_path') not in expected_keys:
        raise DirectorInputError('Existing reference key differs from the canonical cloud writer')
    try:
        asset_id = str(UUID(row['id']))
    except (KeyError, TypeError, ValueError, AttributeError) as exc:
        raise DirectorInputError('Existing reference requires its exact indexed asset identity') from exc
    indexed = await runtime.client.select_rows('morpheuswire_project_assets', filters={
        'id': 'eq.' + asset_id, 'project_id': 'eq.' + project, 'logical_path': 'eq.' + logical, 'limit': '2'})
    fields = ('id', 'project_id', 'logical_path', 'asset_kind', 'storage_bucket', 'storage_object_path',
        'checksum_sha256', 'byte_size', 'content_type', 'metadata')
    if len(indexed) != 1 or any(indexed[0].get(key) != row.get(key) for key in fields):
        raise DirectorInputError('Existing reference differs from its current project-owned cloud index')
    metadata = row.get('metadata') or {}
    if (not isinstance(metadata, dict) or metadata.get('project_id', project) != project
            or metadata.get('owner_user_id', runtime.identity['user_id']) != runtime.identity['user_id']):
        raise DirectorInputError('Existing reference metadata belongs to another project or owner')
    collisions = await runtime.client.select_rows('morpheuswire_project_assets', filters={
        'storage_bucket': 'eq.' + row['storage_bucket'], 'storage_object_path': 'eq.' + row['storage_object_path'],
        'project_id': 'neq.' + project, 'limit': '1'})
    if collisions:
        raise DirectorInputError('Normalized cloud reference key is shared with another project')
    raw = await runtime.client.download_storage_object(row['storage_bucket'], row['storage_object_path'])
    if len(raw) != row['byte_size'] or hashlib.sha256(raw).hexdigest() != row['checksum_sha256']:
        raise DirectorInputError('Existing cloud reference changed before its immutable import')
    return raw


def _exact_reference_paths(entry, variant):
    """Established complete filename mapping; never fall back to another state."""
    identity, parts = variant['variant_id'], variant['component_ids']
    if entry['kind'] not in {'cast', 'extra', 'crowd'}:
        return []
    if identity.startswith('state_'):
        return ['cast/variants/' + '_'.join(parts) + suffix for suffix in ('.png', '.jpg', '.jpeg', '.webp')]
    return ['cast/composites/' + '_'.join(parts) + '_ref' + suffix for suffix in ('.png', '.jpg', '.jpeg', '.webp')]


async def prepare_visual_catalog(runtime):
    refs = runtime.context['refs']
    if refs.get('catalog_draft') and refs.get('catalog_sources'):
        return
    source, graph = await runtime.read(refs['source'], 'source'), await runtime.read(refs['graph'], 'graph')
    policy = await runtime.read(refs['authoring_authorization'], 'manifest')
    source_runtime = {'scope': policy['scope'], 'project_id': runtime.identity['project_id'],
        'revision_stamp': runtime.context['revision_stamp'], 'source_reference': refs['source'],
        'graph_reference': refs['graph'], 'source_sha256': source['source_sha256']}
    projection = (await contract_call({'operation': 'production_catalog_sources', 'context': {
        'projected_graph': graph, 'source_text': source['text'], 'source_grid': source['grid'],
        'runtime_context': source_runtime}}))['result']
    if projection.get('issues') or not projection.get('catalog'):
        reference = await runtime.put(projection)
        raise DirectorInputError('Canonical reference composition requires source repair: ' + reference['artifact_id'])
    catalog = deepcopy(projection['catalog'])
    await runtime.cloud.authorize(runtime.identity['project_id'], runtime.identity['user_id'])
    rows = await runtime.client.list_project_assets(runtime.identity['project_id'])
    paths = {}
    for row in rows:
        logical = row.get('logical_path', '')
        if logical in paths:
            raise DirectorInputError('Existing cloud reference path has ambiguous asset records')
        paths[logical] = row
    state = {}
    state_row = paths.get('graph/production_state.json')
    if state_row:
        state = json.loads(await _legacy_bytes(runtime, state_row, runtime.limits.images.max_total_bytes))
        if state.get('schema') != 'morpheus.production_state/v1':
            raise DirectorInputError('Existing cloud media ledger has an unsupported format')
    imports = []
    for entry in catalog['entries']:
        for variant in entry['variants']:
            cid = variant['variant_id']
            ledger = state.get('artifacts', {}).get(cid, {})
            mapped = ledger.get('image_artifact_id')
            # An explicitly cleared occupancy is durable invalidation. Older
            # indexed plate bytes do not restore it merely by still existing.
            candidates = ([mapped] if mapped else []) if 'image_artifact_id' in ledger else _exact_reference_paths(entry, variant)
            found = [paths[path] for path in candidates if path in paths]
            if len(found) > 1:
                raise DirectorInputError('Choose one exact reference plate for canonical variant: ' + cid)
            if not found:
                continue  # Explicitly remains reference_pending; no fallback.
            row = found[0]
            if row.get('asset_kind') not in {'cast_asset', 'location_asset', 'prop_asset'}:
                raise DirectorInputError('Canonical reference mapping points outside the reference media families')
            raw = await _legacy_bytes(runtime, row, runtime.limits.images.max_image_bytes)
            mime = row['content_type']
            width, height = await asyncio.to_thread(_dimensions, raw, mime, runtime.limits.images.max_pixels)
            role = 'place' if entry['kind'] in {'location', 'sublocation'} else 'state' if cid.startswith(('state_', 'mode_')) else 'identity'
            imported = await runtime.cloud.put(project_id=runtime.identity['project_id'], user_id=runtime.identity['user_id'],
                content=raw, media_type=mime, role=role)
            variant['assets'] = [{'artifact': imported.reference(), 'role': role, 'approval': 'pending',
                'look_revision': catalog['look_revision'], 'width': width, 'height': height, 'duration_ms': None}]
            variant['availability'] = 'reference_pending'
            imports.append({'variant_id': cid, 'source_asset_id': row['id'], 'source_sha256': row['checksum_sha256'],
                'source_logical_path': str(PurePosixPath(row['logical_path'])), 'artifact': imported.reference()})
    await contract_call({'operation': 'validate', 'type': 'EntityCatalog', 'value': catalog})
    source_reference = await runtime.put({**projection, 'imports': imports})
    draft_reference = await runtime.put(catalog, 'catalog')
    await _attach(runtime, {'catalog_sources': source_reference, 'catalog_draft': draft_reference})


async def visual_owner_references(runtime):
    catalog = await runtime.read(runtime.context['refs']['catalog_draft'], 'catalog')
    return _catalog_plate_references(catalog)


def _catalog_plate_references(catalog):
    by_id = {}
    for entry in catalog['entries']:
        for variant in entry['variants']:
            for asset in variant['assets']:
                ref = asset['artifact']
                item = by_id.setdefault(ref['artifact_id'], {'reference': ref, 'source_ids': [], 'entities': [],
                    'variants': [], 'component_ids': [], 'roles': []})
                if item['reference'] != ref:
                    raise DirectorInputError('One draft reference ID cannot identify different bytes')
                item['source_ids'] = list(dict.fromkeys([*item['source_ids'], entry['entity_id'], *variant['component_ids']]))
                item['entities'] = list(dict.fromkeys([*item['entities'], entry['entity_id']]))
                item['variants'] = list(dict.fromkeys([*item['variants'], variant['variant_id']]))
                item['component_ids'] = list(dict.fromkeys([*item['component_ids'], *variant['component_ids']]))
                item['roles'] = list(dict.fromkeys([*item['roles'], asset['role']]))
    return list(by_id.values())


async def build_visual_owner_catalog(runtime, *, catalog_ref_key='catalog_draft',
                                    format='ms.visual_owner_catalog/v1',
                                    title='Visual owner reference catalog',
                                    require_storage_roles=True):
    """Persist a complete labelled PDF survey of every unique catalog plate."""
    from pipeline.directing.catalog_pdf import (
        catalog_document,
        persist_storyboard_catalog_page_images,
        persist_storyboard_catalog_pdf,
    )
    from pipeline.export_archives import StoryboardPanel

    refs = runtime.context['refs']
    catalog_reference = refs[catalog_ref_key]
    catalog = await runtime.read(catalog_reference, 'catalog')
    plates = _catalog_plate_references(catalog)
    if not plates:
        return None
    logical_paths = {}
    if refs.get('catalog_sources'):
        sources = await runtime.read(refs['catalog_sources'], 'manifest')
        for row in sources.get('imports', []):
            artifact_id = (row.get('artifact') or {}).get('artifact_id')
            path = row.get('source_logical_path')
            if artifact_id and isinstance(path, str) and path:
                logical_paths.setdefault(artifact_id, []).append(path)
    panels, metadata = [], []
    total = 0
    for index, plate in enumerate(plates, 1):
        reference = plate['reference']
        remaining = min(runtime.limits.images.max_image_bytes,
            runtime.limits.images.max_total_bytes - total)
        if remaining < 1:
            raise DirectorInputError('Visual owner catalog sources exceed the configured byte limit')
        artifact, raw = await runtime.cloud.read(project_id=runtime.identity['project_id'],
            user_id=runtime.identity['user_id'], artifact_id=reference['artifact_id'], maximum_bytes=remaining)
        if artifact.reference() != reference:
            raise DirectorInputError('Visual owner catalog plate differs from its exact cloud identity')
        allowed_roles = set(plate['roles']) | {'identity', 'state', 'place', 'look'}
        if require_storage_roles and artifact.role not in allowed_roles:
            raise DirectorInputError('Visual owner catalog plate differs from its exact cloud identity')
        await asyncio.to_thread(_dimensions, raw, artifact.media_type, runtime.limits.images.max_pixels)
        total += len(raw)
        paths = list(dict.fromkeys([*logical_paths.get(artifact.artifact_id, []), artifact.reference()['durable_uri']]))
        heading = f"#{index} entity={','.join(plate['entities'])} variant={','.join(plate['variants'])}"
        caption = (f"tags={','.join(plate['component_ids']) or '-'} | role={','.join(plate['roles'])} | "
            f"path={' ; '.join(paths)}")
        panels.append(StoryboardPanel(image=raw, heading=heading, caption=caption))
        metadata.append({'panel_id': 'panel_' + str(index), 'artifact_id': artifact.artifact_id,
            'artifact_reference': reference, 'entity_ids': plate['entities'], 'variant_ids': plate['variants'],
            'tags': plate['component_ids'], 'roles': plate['roles'], 'logical_paths': paths,
            'source_ids': plate['source_ids']})
    document = await persist_storyboard_catalog_pdf(
        cloud=runtime.cloud, project_id=runtime.identity['project_id'],
        user_id=runtime.identity['user_id'], panels=panels, title=title)
    page_images = await persist_storyboard_catalog_page_images(
        cloud=runtime.cloud, project_id=runtime.identity['project_id'],
        user_id=runtime.identity['user_id'], panels=panels, title=title)
    return catalog_document(
        format=format, document=document, panels=metadata,
        page_images=page_images, catalog_reference=catalog_reference,
        guidance=('Complete visual survey. Catalog pages are attached as images; use panel JSON '
                  'for exact tags, paths and artifact identity. Return only the response schema '
                  'JSON — never emit tool calls or pdf_browse.'))



async def build_approved_reference_catalog(runtime):
    """Approved look catalog as the second director PDF (tags + logical paths)."""
    if not (runtime.context.get('refs') or {}).get('catalog'):
        return None
    if not getattr(runtime, 'limits', None):
        return None
    return await build_visual_owner_catalog(
        runtime, catalog_ref_key='catalog', format='ms.reference_catalog/v1',
        title='Approved reference catalog', require_storage_roles=False)


async def consume_visual_review(runtime):

    """Promote exact valid evidence under the approved human or machine policy."""
    from pipeline.production.repair_policy import (
        classify_look_failure,
        locks_changed,
        look_repair_stop,
        repair_authorization,
        unauthorized_unresolved_resolution,
    )
    refs, revision = runtime.context['refs'], runtime.context['revision_stamp']
    if refs.get('visual_bible'):
        return None
    reviews = [row for row in await runtime.runs.reviews(**runtime.identity)
               if row['stage'] == 'look' and row['revision_stamp'] == revision]
    if not reviews:
        return None
    row = reviews[-1]
    automatic = (runtime.context.get('review_policy', runtime.context['plan'].get('review_policy')) == 'automatic_clear'
        and row['decision'] != 'rejected')
    human_rejected = row['decision'] == 'rejected'
    repairing = human_rejected and bool(row.get('reason', '').strip()) and repair_authorization(
        plan=runtime.context['plan'], purpose='semantic_replan').allowed
    if not automatic and row['decision'] != 'approved' and not repairing:
        return runtime.result('pending_review' if row['decision'] == 'pending' else 'needs_input',
            stage='prepare', review_id=row['id'], target_id=row['target_id'])
    if not automatic and (row.get('reviewer_user_id') != runtime.identity['user_id'] or not row.get('reason', '').strip()):
        raise DirectorInputError('Visual review requires the actual authenticated owner and reason')
    candidate = await runtime.read(row['candidate_reference'], 'manifest')
    if (candidate.get('format') != 'ms.director_review/v1' or candidate.get('stage') != 'look'
            or candidate.get('target_id') != row['target_id'] or candidate.get('revision_stamp') != revision
            or candidate.get('catalog_reference') != refs['catalog_draft']
            or candidate.get('catalog_sources_reference') != refs['catalog_sources']):
        raise DirectorInputError('Visual review differs from this exact frozen draft and source catalog')
    bible = await runtime.read(candidate['visual_bible_reference'], 'look')
    from pipeline.storyatom.contracts import HandoffContractError
    try:
        await contract_call({'operation': 'validate', 'type': 'VisualBible', 'value': bible})
    except HandoffContractError:
        if not automatic:
            raise DirectorInputError('Visual draft must match the reviewed bible identity')
    if (bible['approval'] != 'draft'
            or bible['bible_id'] != row['target_id'] or bible['look_revision'] != revision['look_revision']):
        raise DirectorInputError('Visual draft must match the reviewed bible identity')
    checked = await preflight_visual_bible(bible)
    capacity = visual_renderer_capacity(bible, await frozen_renderer_constraints(runtime.read, runtime.context))
    proof = None
    if automatic:
        from pipeline.directing.machine_visual_review import (
            record_machine_look,
            verify_machine_look,
        )
        proof = await verify_machine_look(runtime, candidate, bible)
        previous_bible = None
        if candidate.get('replaces_candidate_reference'):
            previous = await runtime.read(candidate['replaces_candidate_reference'], 'manifest')
            previous_bible = await runtime.read(previous['visual_bible_reference'], 'look')
        classification = classify_look_failure(checked, capacity, bible)
        if unauthorized_unresolved_resolution(previous_bible, bible) or locks_changed(previous_bible, bible):
            classification = {**classification, 'repairability': 'human_input_required',
                'reason_code': 'automatic_look_repair_requires_input',
                'repair_causes': list(dict.fromkeys([*classification['repair_causes'], 'unresolved_decision']))}
            diagnostic = await runtime.put({
                'format': 'ms.machine_look_blocked/v1', 'actor': 'machine',
                'candidate_reference': row['candidate_reference'],
                'previous_candidate_reference': candidate['replaces_candidate_reference'],
                **classification,
            }, 'observation')
            return runtime.result('needs_input', stage='prepare',
                reason=classification['reason_code'], diagnostic_reference=diagnostic,
                repair_causes=classification['repair_causes'], repairability=classification['repairability'])
        if not checked['valid'] or capacity['blocked'] or bible['unresolved_decisions']:
            verdict = await record_machine_look(runtime, row, candidate, proof, checked, capacity, bible, {})
            stop = look_repair_stop(
                authorization=repair_authorization(plan=runtime.context['plan'], purpose='contract_repair'),
                classification=classification)
            if stop:
                return runtime.result('needs_input', stage='prepare', reason=stop,
                    diagnostic_reference=verdict['verdict_reference'],
                    repair_causes=classification['repair_causes'], repairability=classification['repairability'])
            runtime.repair = {**row, 'id': verdict['id'], 'actor': 'machine', 'reason': verdict['verdict']['reason'],
                'candidate': candidate, 'look_preflight': checked, 'renderer_capacity': capacity,
                'purpose': 'contract_repair', 'repair_causes': classification['repair_causes'],
                'repairability': classification['repairability'],
                'repair_verdict_id': verdict['id']}
            return None
    if repairing and not automatic:
        runtime.repair = {
            **row, 'candidate': candidate, 'look_preflight': checked, 'renderer_capacity': capacity,
            'purpose': 'semantic_replan' if checked['valid'] and not capacity['blocked'] else 'contract_repair',
        }
        return None
    if not checked['valid']:
        raise DirectorInputError('Request visual changes to repair conflicting look rules before approval')
    require_renderer_capacity(capacity)
    if bible['unresolved_decisions']:
        raise DirectorInputError('Visual draft must be resolved and match the reviewed bible identity')
    catalog = await runtime.read(refs['catalog_draft'], 'catalog')
    supplied = await visual_owner_references(runtime)
    if set(bible['reference_artifact_ids']) != {item['reference']['artifact_id'] for item in supplied}:
        raise DirectorInputError('Visual draft does not bind every reviewed plate')
    for entry in catalog['entries']:
        for variant in entry['variants']:
            for asset in variant['assets']:
                artifact, raw = await runtime.cloud.read(project_id=runtime.identity['project_id'], user_id=runtime.identity['user_id'],
                    artifact_id=asset['artifact']['artifact_id'], maximum_bytes=runtime.limits.images.max_image_bytes)
                dimensions = await asyncio.to_thread(_dimensions, raw, artifact.media_type, runtime.limits.images.max_pixels)
                if (artifact.reference() != asset['artifact'] or artifact.role != asset['role']
                        or dimensions != (asset['width'], asset['height']) or asset['approval'] != 'pending'
                        or asset['look_revision'] != revision['look_revision']):
                    raise DirectorInputError('Reviewed reference bytes, role, dimensions or revision changed')
                asset['approval'] = 'approved'
            if variant['assets']:
                variant['availability'] = 'ready'
    approved = {**bible, 'approval': 'approved'}
    looks = {}
    from pipeline.production.spend_envelope import scene_ids_from_authorization
    scene_ids = scene_ids_from_authorization(runtime.context['plan'])
    for scene in scene_ids:
        snapshot_id = (str(uuid5(UUID(runtime.identity['run_id']), 'machine-look-snapshot:' + digest({
            'candidate_reference': row['candidate_reference'], 'scene_id': scene})))
            if automatic else runtime.id(scene, 'look_snapshot', revision))
        look = (await contract_call({'operation': 'resolve_look', 'context': {'bible': approved,
            'scene_id': scene, 'snapshot_id': 'look_' + snapshot_id}}))['result']
        looks[scene] = await runtime.put(look, 'look')
    promoted = {'visual_bible': await runtime.put(approved, 'look'),
        'looks': looks, 'catalog': await runtime.put(catalog, 'catalog')}
    if automatic:
        await record_machine_look(runtime, row, candidate, proof, checked, capacity, bible, promoted)
    await _attach(runtime, promoted)
    if automatic:
        runtime.repair = None
    return None
