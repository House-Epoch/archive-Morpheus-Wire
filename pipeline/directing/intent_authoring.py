"""Cloud-restorable Story Atom owner calls on the metered reasoning lifecycle.

Story Atom prepares and validates story-owned output. Morpheus supplies cloud
identities, explicit budget/authority, and its current paid-attempt fence.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
from dataclasses import dataclass

from pipeline.directing.catalog_pdf import storyboard_catalog_layout
from pipeline.directing.media import (
    AttachedDocument,
    AttachedImage,
    DirectorMediaLimits,
    PreparedImageDirector,
    _dimensions,
    _hydrate_catalog_page_images,
    _json,
)
from pipeline.export_archives import STORYBOARD_PANELS_PER_PAGE
from pipeline.directing.paid import PaidImageDirector
from pipeline.directing.prompts import AssembledDirector, DirectorInputError
from pipeline.directing.visual_capacity import (
    frozen_renderer_constraints,
    renderer_constraints,
    visual_renderer_capacity,
)
from pipeline.directing.visual_preflight import preflight_visual_bible
from pipeline.production.board import canonical
from pipeline.directing.contract_version import version_fields, version
from pipeline.storyatom.contracts import contract_call
from pipeline.storyatom.source_lineage import SourceLineageError, validate_projected_graph_lineage

RELEASE = 'storyatom.production_authoring/v1'
FRAME_POLICY = {'allowed_changes': ['shot_size', 'angle', 'lens_intent', 'camera_height',
    'composition', 'focus', 'reference_selection'], 'locks': []}
CLIP_POLICY = {'allowed_changes': ['operation', 'references', 'camera_motion'], 'locks': []}


@dataclass(frozen=True)
class PreparedStoryOwner(PreparedImageDirector):
    def record(self):
        return {**super().record(), 'format': 'morpheus.owner_input/v1'}


async def _read_json(cloud, project_id, user_id, reference, role, maximum_bytes):
    artifact, raw = await cloud.read(project_id=project_id, user_id=user_id,
        artifact_id=reference.get('artifact_id'), maximum_bytes=maximum_bytes)
    if artifact.reference() != reference or artifact.role != role or artifact.media_type != 'application/json':
        raise DirectorInputError('Owner input differs from its exact cloud identity')
    value = json.loads(raw)
    if not isinstance(value, dict):
        raise DirectorInputError('Owner input requires a JSON object')
    return value


async def prepare_story_owner(*, cloud, project_id: str, user_id: str,
        runtime_context: dict, limits: DirectorMediaLimits) -> PreparedStoryOwner:
    limits.validate()
    runtime = json.loads(_json(runtime_context))
    if runtime.get('project_id') != project_id:
        raise DirectorInputError('Owner context belongs to another project')
    source = await _read_json(cloud, project_id, user_id, runtime['source_reference'], 'source', limits.max_total_bytes)
    graph = await _read_json(cloud, project_id, user_id, runtime['graph_reference'], 'graph', limits.max_total_bytes)
    if (source.get('format') != 'ms.production_source/v1' or not isinstance(source.get('text'), str)
            or not isinstance(source.get('grid'), dict)
            or hashlib.sha256(source['text'].encode('utf-8')).hexdigest() != source.get('source_sha256')):
        raise DirectorInputError('Original text and exact source grid must share the immutable source wrapper')
    runtime['source_grid'], runtime['source_sha256'] = source['grid'], source['source_sha256']
    try:
        validate_projected_graph_lineage(graph, source)
    except SourceLineageError as exc:
        raise DirectorInputError(str(exc)) from exc
    visual = runtime.get('phase') == 'visuals'
    clip_owner = runtime.get('phase') in {'clip_planning', 'clip_performance'}
    attachments, documents, total = [], [], 0
    if visual:
        images = runtime.get('reference_images', [])
        if len(images) > limits.max_images:
            raise DirectorInputError('Visual owner image count exceeded; no required source was dropped')
        seen = set()
        for image in images:
            reference = image['reference']
            if reference['artifact_id'] in seen:
                raise DirectorInputError('Visual owner reference must occur exactly once')
            seen.add(reference['artifact_id'])
            remaining = min(limits.max_image_bytes, limits.max_total_bytes-total)
            if remaining <= 0:
                raise DirectorInputError('Visual owner complete reference bytes exceed the configured limit')
            artifact, pixels = await cloud.read(project_id=project_id, user_id=user_id,
                artifact_id=reference['artifact_id'], maximum_bytes=remaining)
            if artifact.reference() != reference or artifact.role not in {'identity', 'state', 'place', 'look'}:
                raise DirectorInputError('Visual owner reference differs from its exact source plate')
            width, height = await asyncio.to_thread(_dimensions, pixels, artifact.media_type, limits.max_pixels)
            attachments.append(AttachedImage(artifact, tuple(image['source_ids']), (), width, height, pixels))
            total += len(pixels)
        actual_ids = [image.artifact.artifact_id for image in attachments]
        catalog_ids = []
        catalog_delivery = runtime.get('visual_catalog')
        if catalog_delivery is not None:
            panels = catalog_delivery.get('panels', []) if isinstance(catalog_delivery, dict) else []
            page_images = catalog_delivery.get('page_images') if isinstance(catalog_delivery, dict) else None
            expected_pages = ((len(panels) + STORYBOARD_PANELS_PER_PAGE - 1) // STORYBOARD_PANELS_PER_PAGE
                              if panels else 0)
            if (not isinstance(catalog_delivery, dict)
                    or catalog_delivery.get('format') != 'ms.visual_owner_catalog/v1'
                    or catalog_delivery.get('catalog_reference') != runtime.get('catalog_draft_reference')
                    or catalog_delivery.get('layout') != storyboard_catalog_layout()
                    or catalog_delivery.get('panel_order') != [row.get('panel_id') for row in panels]
                    or not isinstance(page_images, list) or len(page_images) != expected_pages):
                raise DirectorInputError('Visual owner catalog document manifest is invalid')
            catalog_ids = [row.get('artifact_id') for row in panels]
            if (not panels or any(not isinstance(identity, str) or not identity for identity in catalog_ids)
                    or len(catalog_ids) != len(set(catalog_ids))
                    or any(row.get('artifact_reference', {}).get('artifact_id') != row.get('artifact_id')
                           or not row.get('entity_ids') or not row.get('variant_ids') or not row.get('roles')
                           or not row.get('logical_paths') for row in panels)):
                raise DirectorInputError('Visual owner catalog panels require complete unique identities, tags and paths')
            reference = catalog_delivery.get('document') or {}
            remaining = limits.max_total_bytes - total
            if remaining < 1:
                raise DirectorInputError('Visual owner complete reference bytes exceed the configured limit')
            artifact, content = await cloud.read(project_id=project_id, user_id=user_id,
                artifact_id=reference.get('artifact_id'), maximum_bytes=remaining)
            if (artifact.reference() != reference or artifact.role != 'pdf'
                    or artifact.media_type != 'application/pdf' or not content.startswith(b'%PDF-')):
                raise DirectorInputError('Visual owner catalog differs from its exact durable PDF')
            documents.append(AttachedDocument(artifact, tuple(catalog_ids), content))
            total += len(content)
            # Page images are model transport for the durable PDF survey.
            pages = await _hydrate_catalog_page_images(
                cloud, project_id, user_id, page_images, limits=limits, total=total,
                source_prefix='visual_catalog_page_')
            if {image.artifact.artifact_id for image in pages} & {image.artifact.artifact_id for image in attachments}:
                raise DirectorInputError('Visual catalog page images collide with plate attachments')
            attachments.extend(pages)
            total += sum(len(page.content) for page in pages)
        required_ids = catalog_ids or actual_ids
        if 'reference_artifact_ids' in runtime and runtime['reference_artifact_ids'] != required_ids:
            raise DirectorInputError('Visual owner must receive all declared exact references')
        runtime['reference_artifact_ids'] = required_ids
        if runtime.get('catalog_draft_reference'):
            runtime['catalog_draft'] = await _read_json(cloud, project_id, user_id, runtime['catalog_draft_reference'], 'catalog', limits.max_total_bytes)
            await contract_call({'operation': 'validate', 'type': 'EntityCatalog', 'value': runtime['catalog_draft']})
            if catalog_ids:
                draft_ids = list(dict.fromkeys(asset['artifact']['artifact_id']
                    for entry in runtime['catalog_draft']['entries']
                    for variant in entry['variants'] for asset in variant['assets']))
                if catalog_ids != draft_ids:
                    raise DirectorInputError('Visual owner catalog must represent every unique draft plate in catalog order')
    context = {'projected_graph': graph, 'source_text': source['text'], 'runtime_context': runtime}
    if visual or clip_owner:
        context['source_grid'] = source['grid']
    operation = 'prepare_visual_development' if visual else 'prepare_clip_authoring' if clip_owner else 'prepare_production_authoring'
    response = await contract_call({'operation': operation, 'context': context})
    prepared = response['result']
    instruction = prepared['instruction'] + '\n\n' + _json(prepared['response_schema'])
    if 'owner_preparation_instruction' in runtime:
        if not isinstance(runtime['owner_preparation_instruction'], str) or not runtime['owner_preparation_instruction'].strip():
            raise DirectorInputError('Owner preparation instruction must retain its complete approved text')
        instruction += ('\n\nApply runtime_context.owner_preparation_instruction as the owner\'s creative brief within '
            'the approved frame and clip policies. Preserve canonical story facts, identities, chronology and dialogue. '
            'This brief cannot expand permissions, spending limits or acceptance authority; report conflicts explicitly.')
    if 'visual_repair_diagnostics' in runtime:
        if not visual or not isinstance(runtime.get('rejected_visual_draft'), dict):
            raise DirectorInputError('Visual repair requires the exact rejected draft')
        checked = await preflight_visual_bible(runtime['rejected_visual_draft'])
        if checked['valid'] or checked != runtime['visual_repair_diagnostics']:
            raise DirectorInputError('Visual repair diagnostics changed before owner preparation')
        reason_field = 'owner_review_reason'
        instruction += ('\n\nRepair the exact rejected_visual_draft using visual_repair_diagnostics and ' + reason_field + '. '
                        'Preserve canonical story facts and locked visual constraints; do not clear locks or approve the draft. '
                        'Remove conflicting overrides or author compatible base values before locking them. '
                        'Return a complete replacement draft and report unresolved owner choices explicitly.')
    if 'visual_decision_resolution' in runtime:
        if not visual or not isinstance(runtime.get('rejected_visual_draft'), dict):
            raise DirectorInputError('Visual decision repair requires the saved draft')
        instruction += ('\n\nReconsider rejected_visual_draft against the canonical source and attached visual roles. '
                        'Resolve its listed visual_decision_resolution choices inside the supplied authority. '
                        'Generated plates are advisory where their incidental details contradict canonical story facts. '
                        'Return a complete new draft with the newly assigned bible_id and look_revision. '
                        'Explain each resolved choice in decision_summary; retain unresolved_decisions only for actual '
                        'source conflicts that cannot be decided within this authorization.')
    if 'renderer_prompt_constraints' in runtime:
        if not visual:
            raise DirectorInputError('Visual renderer constraints belong only to visual preparation')
        constraints = runtime['renderer_prompt_constraints']
        reference = constraints['executor_reference']
        config = await _read_json(cloud, project_id, user_id, reference, 'manifest', limits.max_total_bytes) if reference else None
        if constraints != renderer_constraints(config, reference,
                runtime.get('spend_authorization') or runtime['budget_plan'],
                                              evidence_format=constraints.get('format')):
            raise DirectorInputError('Visual renderer constraints differ from exact frozen executor evidence')
        instruction += ('\n\nUse runtime_context.renderer_prompt_constraints to author concise, non-repetitive executable '
                        'visual values within the eligible renderers\' total prompt limits. The full clip also carries exact facts, '
                        'dialogue, locks and visual-input guidance, so a look-only fit is insufficient. Preserve every executable '
                        'visual constraint and all source/reference context. Put explanatory rationale outside values only when '
                        'the executable visual meaning remains complete in values. Do not truncate requirements, switch '
                        'unapproved profiles, or claim approval; report incompatible constraints explicitly.')
        if 'visual_renderer_repair_diagnostics' in runtime:
            checked_capacity = visual_renderer_capacity(runtime['rejected_visual_draft'], constraints)
            if not checked_capacity['blocked'] or checked_capacity != runtime['visual_renderer_repair_diagnostics']:
                raise DirectorInputError('Visual renderer repair evidence changed before owner preparation')
            reason_field = 'owner_review_reason'
            instruction += ('\n\nRepair the exact rejected_visual_draft using visual_renderer_repair_diagnostics and '
                            + reason_field + '. These are renderer-capacity issues separate from source-owner semantic validation. '
                            'Return the complete replacement draft, preserving required visual meaning and unresolved choices.')
    elif 'visual_renderer_repair_diagnostics' in runtime:
        raise DirectorInputError('Visual renderer repair requires its exact frozen renderer constraints')
    if visual and runtime.get('visual_catalog'):
        instruction += (
            '\n\nUse visual_catalog as the complete reference survey. '
            'Catalog pages are already attached as images; use panel JSON for exact tags, paths and '
            'artifact identity. Every unique current draft plate is present; do not assume a plate was '
            'dropped to fit an image cap. Never emit tool calls or pdf_browse — return only the '
            'response schema JSON object.'
        )
    if 'renderer_authoring_constraints' in runtime:
        from pipeline.directing.renderer_projection import clip_authoring_constraints
        if not clip_owner:
            raise DirectorInputError('Clip renderer authoring constraints belong only to clip owners')
        constraints = runtime['renderer_authoring_constraints']
        reference = constraints['executor_reference']
        config = await _read_json(cloud, project_id, user_id, reference, 'manifest', limits.max_total_bytes)
        if constraints != clip_authoring_constraints(config, reference, runtime):
            raise DirectorInputError('Clip renderer authoring constraints differ from the exact frozen input')
        instruction += (
            '\n\nUse renderer_authoring_constraints for the complete per-clip renderer budget. '
            'Its remaining allowance excludes required visual-input bindings and clip content. Preserve every assigned '
            'canonical moment, exact utterance, speaker, clock, lock and visual requirement. Author concise per-clip '
            'actions and facts; do not retell the whole story or repeat unchanged global look values in every clip. '
            'The full approved look is already included by the renderer. Report incompatible limits explicitly; '
            'never omit facts, truncate source text, alter dialogue timing or invent permissions to fit.'
        )
    if 'clip_capacity_repair' in runtime:
        if runtime.get('phase') != 'clip_performance':
            raise DirectorInputError('Clip capacity repair requires the autonomous performance owner')
        prior = await _read_json(cloud, project_id, user_id, runtime['clip_capacity_repair']['previous_reference'],
            'intent', limits.max_total_bytes)
        if prior != runtime['clip_capacity_repair']['previous_lane']:
            raise DirectorInputError('Clip capacity repair differs from its original cloud lane')
        instruction += ('\n\nRepair clip_capacity_repair.previous_lane into a complete concise equivalent lane. '
            'The saved diagnostic is a compiler capacity failure, not a request for human approval. '
            'Preserve all prior required story facts, prohibitions, identity, action and creative meaning. '
            'Preserve exact clip IDs, plan assignments, frame IDs, timing, dialogue, locks and editing authority. '
            'Shorten equivalent prose in required facts, constraints and performance; do not repeat the '
            'already supplied global look. Each immutable renderer floor must leave at least 700 characters '
            'for visual bindings and director choices. Return blocked if complete meaning cannot fit. '
            'Never remove a requirement or change the accepted plan to satisfy a length check.')
        if runtime['clip_capacity_repair'].get('previous_failed_attempt_id'):
            rejected = await _read_json(cloud, project_id, user_id,
                runtime['clip_capacity_repair']['rejected_proposal_reference'], 'observation', limits.max_total_bytes)
            if rejected.get('result') != runtime['clip_capacity_repair']['rejected_proposal']:
                raise DirectorInputError('Capacity feedback differs from the exact paid proposal')
            instruction += ('\n\nThe previous concise proposal still failed actual compiler measurement. '
                'Use rejected_proposal and measured_floor_failures, not an estimated count. '
                'Aim well below each listed maximum. Use short unambiguous subject names in prose; '
                'exact IDs remain in typed bindings. Preserve every requirement and keep the full fixed '
                'look unchanged. Do not claim a character allowance has passed without tool evidence. '
                'Existing camera_motion authority permits concise equivalent camera wording.')
    if 'coverage_observer_constraints' in runtime:
        from pipeline.directing.coverage_capacity import (
            CHRONICLE_ATTACH,
            ROLLING_SCENE_ATTACH,
            coverage_constraints,
        )
        if runtime.get('phase') != 'coverage':
            raise DirectorInputError('Coverage observer constraints belong only to coverage preparation')
        constraints = runtime['coverage_observer_constraints']
        reference = constraints['executor_reference']
        config = await _read_json(cloud, project_id, user_id, reference, 'manifest', limits.max_total_bytes)
        catalog = await _read_json(cloud, project_id, user_id, constraints['catalog_reference'], 'catalog', limits.max_total_bytes)
        # Restore the exact frozen attach format; an unknown one fails closed.
        expected_constraints = coverage_constraints(
            config=config, executor_reference=reference, catalog=catalog,
            catalog_reference=constraints['catalog_reference'],
            plan=runtime.get('spend_authorization') or runtime['budget_plan'],
            attach_format=constraints.get('format'))
        if catalog != runtime['catalog'] or constraints != expected_constraints:
            raise DirectorInputError('Coverage observer constraints differ from exact frozen input evidence')
        instruction += (
            '\n\nUse coverage_observer_constraints for every frame before returning coverage. '
            'Expand eligible canonical variants to their complete approved image artifact union; shared artifact IDs '
            'count once. Reserve the declared prior accepted, newly generated and authorized rejected-take image slots. '
            'Unknown future image pixels must be counted as distinct. Explicitly choose optional eligible variants '
            'within that complete bound while retaining every required variant and all canonical facts, moments, '
            'dialogue, look and permissions. Never remove a required reference, omit source coverage or assume '
            'a later observer can silently drop context. Report impossible required-only bounds explicitly.'
        )
        if constraints.get('format') == ROLLING_SCENE_ATTACH:
            instruction += (' For each frame count every earlier accepted original in its scene, plus one analysis '
                'storyboard when that scene history is nonempty. Also count the immediately previous global frame '
                'if it is outside the current scene. The storyboard never replaces any original image. Count the '
                'new generated still and authorized retake image as additional distinct unknown images.')
        elif constraints.get('format') == CHRONICLE_ATTACH:
            instruction += (' For each frame after the first count exactly one accepted predecessor image plus one '
                'Chronicle analysis board. Every older accepted still is represented by a labelled board cell, not '
                'by a repeated full image, so scene length does not add image slots. Count the new generated still '
                'and authorized retake image as additional distinct unknown images.')
    media = {'artifacts': [image.manifest() for image in attachments]}
    if documents:
        media['documents'] = [document.manifest() for document in documents]
    task = {'CALL': {'agent_role': 'story_owner', 'execution_mode': 'production',
        'context_manifest': prepared['task']['context_manifest'], 'prompt_release': RELEASE},
        'PROJECT': {'project_id': project_id}, 'OWNER_REQUEST': prepared, 'MEDIA': media}
    task_json = _json(task)
    if len(instruction.encode()) + len(task_json.encode()) + total > limits.max_total_bytes:
        raise DirectorInputError('Complete owner context exceeds configured byte limit; no source was truncated')
    assembled = AssembledDirector(instruction, task_json, RELEASE,
        hashlib.sha256(instruction.encode()).hexdigest(), hashlib.sha256(task_json.encode()).hexdigest())
    digest_body = {'instruction_sha256': assembled.instruction_sha256,
        'task_sha256': assembled.task_sha256, 'attachments': [image.manifest() for image in attachments]}
    if documents:
        digest_body['documents'] = [document.manifest() for document in documents]
    checksum = hashlib.sha256(_json(digest_body).encode()).hexdigest()
    return PreparedStoryOwner(assembled, tuple(attachments), checksum, tuple(runtime.get('reference_artifact_ids', [])),
        tuple(documents))


def _owner_prompt_invariant(record: dict) -> dict:
    """Identity that must survive Story Atom prompt-markdown releases.

    Owner task_json embeds SA instruction + request_sha256 inside OWNER_REQUEST,
    unlike image/video directors where assemble() keeps instruction outside task.
    Prompt-only drift therefore rewrites instruction, digests, and nested request
    hashes while runtime_context / attachments stay exact.
    """
    task = json.loads(record['task_json'])
    owner_request = dict(task['OWNER_REQUEST'])
    owner_request.pop('instruction', None)
    owner_request.pop('request_sha256', None)
    return {
        'format': record.get('format'),
        'prompt_release': record.get('prompt_release'),
        'required_visual_artifact_ids': record.get('required_visual_artifact_ids'),
        'attachments': record.get('attachments'),
        'document_attachments': record.get('document_attachments'),
        'task': {**task, 'OWNER_REQUEST': owner_request},
    }


async def restore_story_owner(*, cloud, project_id: str, user_id: str,
        input_reference: dict, limits: DirectorMediaLimits) -> PreparedStoryOwner:
    """Rebuild owner transport; tolerate SA prompt-file markdown drift (#813/#819).

    Restoration proves paid input identity. Re-running prepare_story_owner against
    a newer vendors/story_atom pin reloads ms_clip_authoring.md and would falsely
    invalidate an already reserved/settled owner attempt. When runtime task and
    attachments still match, keep the recorded instruction / digests from Storage.
    """
    record = await _read_json(cloud, project_id, user_id, input_reference, 'manifest', limits.max_total_bytes)
    if record.get('format') != 'morpheus.owner_input/v1':
        raise DirectorInputError('Unknown owner input release')
    task = json.loads(record['task_json'])
    prepared = await prepare_story_owner(cloud=cloud, project_id=project_id, user_id=user_id,
        runtime_context=task['OWNER_REQUEST']['task']['runtime_context'], limits=limits)
    live = prepared.record()
    if live == record:
        return prepared
    if _owner_prompt_invariant(live) != _owner_prompt_invariant(record):
        raise DirectorInputError('Restored owner context changed')
    assembled = AssembledDirector(
        instruction=record['instruction'],
        task_json=record['task_json'],
        prompt_release=record['prompt_release'],
        instruction_sha256=record['instruction_sha256'],
        task_sha256=record['task_sha256'],
    )
    return PreparedStoryOwner(
        assembled, prepared.attachments, record['input_digest'], prepared.required_visual_artifact_ids,
        prepared.documents)


async def accept_story_owner(*, cloud, project_id: str, user_id: str,
        prepared: PreparedStoryOwner, raw_response: str) -> dict:
    """Persist exact raw response even on rejection before exposing typed output."""
    request = json.loads(prepared.assembled.task_json)['OWNER_REQUEST']
    visual = request.get('phase') == 'visuals'
    operation = owner_acceptance_operation(request)
    response = await contract_call({'operation': operation,
        'prepared': request, 'raw_response': raw_response})
    receipt = response['result']
    if receipt['status'] == 'accepted' and request['task']['runtime_context'].get('clip_capacity_repair'):
        from pipeline.directing.clip_capacity_repair import validate_repair
        validate_repair(request['task'], receipt['result'])
    artifact = await cloud.put(project_id=project_id, user_id=user_id, role='observation',
        media_type='application/json', content=canonical(receipt))
    if visual:
        from pipeline.production.repair_policy import look_append_bible_issues
        body = receipt.get('result') if receipt['status'] == 'accepted' else receipt.get('draft_result')
        if isinstance(body, dict) and look_append_bible_issues(body):
            checked = await preflight_visual_bible(body)
            draft = await cloud.put(project_id=project_id, user_id=user_id, role='look',
                media_type='application/json', content=canonical(body))
            return {'status': 'rejected', 'receipt_reference': artifact.reference(),
                'result_reference': None, 'draft_reference': draft.reference(), 'look_preflight': checked}
    result_reference = None
    if receipt['status'] == 'accepted':
        result = await cloud.put(project_id=project_id, user_id=user_id, role='look' if visual else 'intent',
            media_type='application/json', content=canonical(receipt['result']))
        result_reference = result.reference()
    outcome = {'status': receipt['status'], 'receipt_reference': artifact.reference(),
        'result_reference': result_reference}
    if (visual and receipt['status'] == 'rejected'
            and receipt.get('diagnostic', {}).get('code') == 'INVALID_LOOK_SEMANTICS'
            and isinstance(receipt.get('draft_result'), dict)):
        checked = await preflight_visual_bible(receipt['draft_result'])
        if checked['valid'] or checked != receipt['diagnostic'].get('preflight'):
            raise DirectorInputError('Rejected visual draft differs from its source-owner diagnostics')
        draft = await cloud.put(project_id=project_id, user_id=user_id, role='look',
            media_type='application/json', content=canonical(receipt['draft_result']))
        outcome.update(draft_reference=draft.reference(), look_preflight=checked)
    return outcome


def owner_acceptance_operation(request: dict) -> str:
    phase = request.get('phase')
    if phase == 'coverage':
        return 'compose_coverage_content'
    if phase == 'visuals':
        return 'accept_visual_development'
    if phase in {'clip_planning', 'clip_performance'}:
        return 'accept_clip_authoring'
    return 'accept_production_authoring'


class PaidStoryOwner(PaidImageDirector):
    request_format = 'morpheus.paid_story_owner/v1'
    target_suffix = ':owner'
    ready_status = 'authoring_ready'

    async def restore_input(self, *, project_id, user_id, input_reference):
        return await restore_story_owner(cloud=self.cloud, project_id=project_id, user_id=user_id,
            input_reference=input_reference, limits=self.limits)

    async def validate_output(self, prepared, envelope):
        request = json.loads(prepared.assembled.task_json)['OWNER_REQUEST']
        operation = owner_acceptance_operation(request)
        response = await contract_call({'operation': operation, 'prepared': request, 'raw_response': _json(envelope)})
        if response['result']['status'] != 'accepted':
            from pipeline.storyatom.contracts import HandoffContractError
            diagnostic = response['result'].get('diagnostic') or {}
            raise HandoffContractError('Story Atom rejected the retained owner output',
                code=diagnostic.get('code', 'INVALID_RESPONSE'), pointer=diagnostic.get('pointer', '/'))
        if request['task']['runtime_context'].get('clip_capacity_repair'):
            from pipeline.directing.clip_capacity_repair import validate_repair
            validate_repair(request['task'], response['result']['result'])


async def _attach(runtime, refs):
    row = await runtime.runs.attach(**runtime.identity, **runtime.fence,
        expected_version=runtime.context['context_version'], refs=refs)
    current = runtime.context['revision_stamp']
    authorized = row['context']['revision_stamp']
    if ((current | {'board_revision': authorized['board_revision']}) != authorized
            or runtime.context.get('authorized_revision_stamp', authorized) != authorized):
        raise DirectorInputError('Preparation checkpoint changed an immutable authorized revision')
    # Adding a clip plan never rolls accepted frame/board progress back to the
    # original consent stamp stored in the immutable run context.
    runtime.context.update(row['context'], context_version=row['version'], context_reference=row['context_reference'],
        revision_stamp=current, authorized_revision_stamp=authorized)


def _scratch_source(project_dir, maximum_bytes):
    """Read one freshly cloud-hydrated sandbox; never choose by disk mtime."""
    from core.windows_path import path_for_io
    folder = path_for_io(project_dir / 'story_atom', force=True)
    candidates = list(folder.glob('*/graph/project_graph.json')) if folder.is_dir() else []
    if len(candidates) != 1:
        raise DirectorInputError('Source import requires one exact hydrated Story Atom sandbox')
    graph_path = candidates[0]
    sandbox = graph_path.parent.parent.resolve()
    manifest_path = sandbox / 'intake/manifest.json'
    grid_paths = [path for path in (sandbox / 'source/grid.json', sandbox / 'source/source_grid.json') if path.is_file()]
    if len(grid_paths) != 1 or not manifest_path.is_file():
        raise DirectorInputError('Original intake manifest and exact source grid are required')
    for path in (graph_path, manifest_path, grid_paths[0]):
        if path.stat().st_size > maximum_bytes:
            raise DirectorInputError('Complete source import exceeds its configured byte limit')
    graph = json.loads(graph_path.read_text(encoding='utf-8'))
    manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
    grid = json.loads(grid_paths[0].read_text(encoding='utf-8'))
    files, total = [], 0
    for entry in manifest['files']:
        path = (sandbox / entry['sandbox_path']).resolve()
        if not path.is_relative_to(sandbox / 'intake/raw') or not path.is_file():
            raise DirectorInputError('Original source must remain inside the hydrated intake manifest')
        if entry['suffix'] not in {'.txt', '.md', '.markdown', '.json'}:
            raise DirectorInputError('Nontext original sources require a source-owner export with complete extracted text and visual evidence')
        total += path.stat().st_size
        if total > maximum_bytes:
            raise DirectorInputError('Complete source import exceeds its configured byte limit')
        raw = path.read_bytes()
        if len(raw) != entry['bytes'] or hashlib.sha256(raw).hexdigest() != entry['sha256']:
            raise DirectorInputError('Hydrated source differs from the original intake checksum')
        for encoding in ('utf-8', 'utf-8-sig', 'cp1252', 'latin-1'):
            try:
                text = raw.decode(encoding)
                break
            except UnicodeDecodeError:
                continue
        files.append({'name': path.name, 'text': text, 'source_sha256': hashlib.sha256(text.encode('utf-8')).hexdigest()})
    return graph, grid, files


async def _bootstrap_source(runtime):
    refs = runtime.context['refs']
    if refs.get('source') and refs.get('graph'):
        return
    from pipeline.storyatom.adapter import current_authoring_revision
    revision = await asyncio.to_thread(current_authoring_revision, runtime.project_dir)
    if revision != runtime.context['authoring_revision']:
        raise DirectorInputError('Hydrated Story Atom revision changed after production authorization')
    graph, grid, files = await asyncio.to_thread(_scratch_source, runtime.project_dir, runtime.limits.images.max_total_bytes)
    source = (await contract_call({'operation': 'production_source', 'context': {
        'source_files': files, 'source_grid': grid}}))['result']
    imported = {'source': await runtime.put(source, 'source'), 'graph': await runtime.put(graph, 'graph')}
    # Upload and fence the durable references before any step relies on them.
    await _attach(runtime, imported)


async def _live_owner_instruction_sha_if_drifted(owner, runtime, attempt) -> str | None:
    """Return live instruction digest when SA prompt no longer matches the paid input.

    #822 keep-recorded restores in-flight / settled inputs across prompt-markdown
    releases. After a settled contract_validation failure with no clip_lane, that
    same keep-recorded path would replay the bad output forever. Comparing the
    live prepare_story_owner instruction to the restored paid input detects a
    prompt pin bump so callers can mint a distinct paid attempt under the new
    ms_clip_authoring.md instead of replaying the superseded settle.
    """
    restored, _ = await owner._restore(
        runtime.identity['project_id'], runtime.identity['user_id'], attempt)
    request = json.loads(restored.assembled.task_json)['OWNER_REQUEST']
    live = await prepare_story_owner(
        cloud=runtime.cloud, project_id=runtime.identity['project_id'],
        user_id=runtime.identity['user_id'],
        runtime_context=request['task']['runtime_context'], limits=runtime.limits.images)
    if live.assembled.instruction_sha256 == restored.assembled.instruction_sha256:
        return None
    return live.assembled.instruction_sha256


def _settled_clip_owner_contract_failure(paid: dict) -> bool:
    """True when a settled owner accept failed Story Atom contract validation."""
    if paid.get('status') != 'needs_input':
        return False
    attempt = paid.get('attempt') or {}
    if attempt.get('status') != 'complete':
        return False
    classification = paid.get('runtime_classification') or {}
    reason = paid.get('reason') or ''
    upstream = paid.get('upstream_code') or (paid.get('source_error') or {}).get('code') or ''
    return (
        paid.get('repair_classification') == 'contract_repair'
        or classification.get('class') == 'contract_validation'
        or classification.get('repairability') == 'contract_repair_required'
        or reason == 'storyatom_unknown_source_id'
        or upstream == 'UNKNOWN_SOURCE_ID'
    )


async def _maybe_remint_failed_clip_owner(runtime, owner, paid, phase, target):
    """Mint a fresh clip-performance owner attempt after settled contract failure.

    Keep #822 keep-recorded for in-flight restores (attempt not complete). Only
    remint when clip_lane is still missing, accept already failed contract
    validation, and the live Story Atom prompt differs from the paid input.
    """
    if phase != 'clip_performance':
        return None
    if not _settled_clip_owner_contract_failure(paid):
        return None
    refs = runtime.context.get('refs') or {}
    if refs.get('clip_lane'):
        return None
    attempt = paid['attempt']
    live_sha = await _live_owner_instruction_sha_if_drifted(owner, runtime, attempt)
    if not live_sha:
        return None
    suffix = '_prompt_' + live_sha[:16]
    if target.endswith(suffix):
        return None
    return await prepare_claimed_production(runtime, owner_prompt_remint={
        'original_attempt_id': attempt['id'],
        'live_instruction_sha256': live_sha,
        'reason': 'Settled clip owner failed contract validation under a superseded authoring prompt.',
    })


def _visual_catalog_satisfies_page_image_transport(catalog) -> bool:
    """True when recorded visual_catalog matches the #845 page-image transport contract.

    Catalogs without page_images (pre–page-image transport) cannot be restored by
    prepare_story_owner; missing catalog entirely still skips that path.
    """
    if catalog is None:
        return True
    if not isinstance(catalog, dict):
        return False
    panels = catalog.get('panels', [])
    if not isinstance(panels, list):
        return False
    page_images = catalog.get('page_images')
    expected_pages = ((len(panels) + STORYBOARD_PANELS_PER_PAGE - 1) // STORYBOARD_PANELS_PER_PAGE
                      if panels else 0)
    return (
        catalog.get('format') == 'ms.visual_owner_catalog/v1'
        and catalog.get('layout') == storyboard_catalog_layout()
        and catalog.get('panel_order') == [row.get('panel_id') for row in panels]
        and isinstance(page_images, list)
        and len(page_images) == expected_pages
    )


async def _recorded_visuals_catalog_satisfies_page_images(runtime, attempt_id: str) -> bool:
    """Probe the paid owner input's recorded visual_catalog without full restore."""
    rows = await runtime.client.select_rows('morpheuswire_production_attempts', filters={
        'id': 'eq.' + attempt_id, 'run_id': 'eq.' + runtime.context['run_id'], 'limit': '1'})
    if len(rows) != 1 or rows[0].get('id') != attempt_id:
        return False
    paid_request = await runtime.read(rows[0]['input_manifest'], 'manifest')
    input_reference = paid_request.get('input_reference')
    if not isinstance(input_reference, dict):
        return False
    owner_input = await runtime.read(input_reference, 'manifest')
    if owner_input.get('format') != 'morpheus.owner_input/v1' or not isinstance(owner_input.get('task_json'), str):
        return False
    task = json.loads(owner_input['task_json'])
    catalog = ((task.get('OWNER_REQUEST') or {}).get('task') or {}).get('runtime_context', {}).get('visual_catalog')
    return _visual_catalog_satisfies_page_image_transport(catalog)


async def prepare_claimed_production(runtime, *, clip_capacity_repair=None, coverage_compatibility_repair=None, coverage_output_repair=None, owner_prompt_remint=None, visual_catalog_pages_remint=None, visual_resolution_repair=None):
    """Actual claimed worker preparation entry, called by directing.runtime."""
    from pipeline.directing.executor_config import agent_route
    await _bootstrap_source(runtime)
    refs, revision = runtime.context['refs'], runtime.context['revision_stamp']
    visuals_ready = bool(refs.get('visual_bible') and refs.get('catalog') and not clip_capacity_repair)
    if not refs.get('visual_bible'):
        from pipeline.directing.visual_preparation import (
            prepare_visual_catalog,
        )
        await prepare_visual_catalog(runtime)
        refs, revision = runtime.context['refs'], runtime.context['revision_stamp']
    elif not refs.get('catalog'):
        from pipeline.directing.visual_preparation import promote_approved_visual_catalog
        await promote_approved_visual_catalog(runtime)
        refs, revision = runtime.context['refs'], runtime.context['revision_stamp']
        visuals_ready = bool(refs.get('catalog') and not clip_capacity_repair)
    # Preparation establishes visual references only. Story Atom chronology
    # remains read-only, and the Morpheus Frame Director chooses each frame at
    # execution time without a coverage/clip lane authored in advance.
    phase = 'visuals'
    target = 'authoring_' + phase
    if coverage_output_repair:
        if phase not in {'coverage', 'clip_planning', 'clip_performance'} or coverage_compatibility_repair:
            raise DirectorInputError('Owner output repair requires its own owner preparation')
        target += '_output_v1'
    if coverage_compatibility_repair:
        if phase != 'coverage':
            raise DirectorInputError('Coverage compatibility repair cannot bypass preparation')
        target += '_sequential_v1'
    if clip_capacity_repair:
        if phase != 'clip_performance':
            raise DirectorInputError('Capacity repair cannot bypass production preparation')
        target += '_repair_' + clip_capacity_repair['previous_reference']['artifact_id']
        if clip_capacity_repair.get('previous_failed_attempt_id'):
            target += '_after_' + clip_capacity_repair['previous_failed_attempt_id']
        runtime.clip_capacity_repair = clip_capacity_repair
    if owner_prompt_remint:
        if (phase != 'clip_performance' or clip_capacity_repair or coverage_compatibility_repair
                or coverage_output_repair or visual_catalog_pages_remint):
            raise DirectorInputError('Owner prompt remint requires its own clip_performance preparation')
        digest = owner_prompt_remint.get('live_instruction_sha256')
        if not isinstance(digest, str) or len(digest) < 12:
            raise DirectorInputError('Owner prompt remint requires live instruction digest')
        # Distinct attempt id so keep-recorded cannot reopen the failed settle.
        target += '_prompt_' + digest[:16]
    if visual_catalog_pages_remint:
        if (phase != 'visuals' or clip_capacity_repair or coverage_compatibility_repair
                or coverage_output_repair or owner_prompt_remint):
            raise DirectorInputError('Visual catalog page remint requires its own visuals preparation')
        # Stable transport-contract remint; keep-recorded must not reopen pre-#845 input.
        target += '_catalog_pages_v1'
    if visual_resolution_repair:
        if phase != 'visuals' or visual_catalog_pages_remint or not visual_resolution_repair.get('draft_reference'):
            raise DirectorInputError('Visual decision repair requires one saved draft and a distinct attempt')
        target += '_resolution_v1_' + visual_resolution_repair['draft_reference']['artifact_id']
    if visuals_ready:
        return runtime.result('complete', stage='prepare', completed=1, total=1)
    owner = PaidStoryOwner(runtime.client, transport=runtime.directors['frames'].transport, limits=runtime.limits.images)
    attempt_id = await runtime.attempt_id(target, 'owner', revision)
    if await runtime._attempt_exists(attempt_id):
        if (phase == 'visuals' and visual_catalog_pages_remint is None
                and not await _recorded_visuals_catalog_satisfies_page_images(runtime, attempt_id)):
            return await prepare_claimed_production(runtime, visual_catalog_pages_remint={
                'original_attempt_id': attempt_id,
                'reason': ('Recorded visual owner catalog lacks page-image transport required '
                           'after catalog page-image transport.'),
            })
        # Recover and settle a purchased response before reading mutable board
        # state or requiring any source/visual artifact to remain available.
        paid = await owner.execute(**runtime.identity, **runtime.fence, attempt_id=attempt_id)
        return await _finish_owner(runtime, owner, paid, phase, target)
    missing = [key for key in ('catalog', 'looks') if not refs.get(key)]
    if missing and phase != 'visuals':
        return runtime.result('needs_input', stage='prepare', prerequisites=missing)
    graph = await runtime.read(refs['graph'], 'graph')
    catalog = await runtime.read(refs['catalog'], 'catalog') if refs.get('catalog') else None
    looks = {scene: await runtime.read(reference, 'look') for scene, reference in refs.get('looks', {}).items()}
    authorization = {}
    if refs.get('authoring_authorization'):
        from pipeline.directing.authoring_authorization import (
            validate_authoring_authorization,
        )
        authorization = await runtime.read(refs['authoring_authorization'], 'manifest')
        authorized_revision = runtime.context.get('authorized_revision_stamp', revision)
        if (revision | {'board_revision': authorized_revision['board_revision']}) != authorized_revision:
            raise DirectorInputError('Authoring consent cannot authorize changed source, coverage, look or budget revisions')
        await validate_authoring_authorization(authorization, project_id=runtime.identity['project_id'],
            user_id=runtime.identity['user_id'], revision_stamp=authorized_revision)
    scope = authorization.get('scope')
    if not scope:
        scopes = {node.get('scope') for node in graph['nodes'] if node.get('scope') is not None}
        if len(scopes) != 1:
            raise DirectorInputError('Production owner requires one exact canonical medium scope')
        scope = scopes.pop()
    from pipeline.storyatom.budget_plan_adapter import story_atom_budget_plan
    # Vendor BudgetPlan is Story Atom compatibility only. Its repair_hold=0
    # is not Morpheus repair authority for ms.spend_authorization/v1.
    vendor_plan = story_atom_budget_plan(runtime.context['plan'])
    assignment = {'coverage_revision': revision['coverage_revision'], 'parent_revision': None,
        'scene_allocations': vendor_plan['scene_allocations'],
        'frame_policy': authorization.get('frame_policy', FRAME_POLICY),
        'clip_policy': authorization.get('clip_policy',
            {**CLIP_POLICY, 'allowed_changes': [*CLIP_POLICY['allowed_changes'], 'target_duration_ms']}
            if version(runtime.context) else CLIP_POLICY),
        'approved_omission_chr_ids': authorization.get('approved_omission_chr_ids', []),
        'permitted_treatments_by_chr': authorization.get('permitted_treatments_by_chr', {})}
    if phase in {'clip_planning', 'clip_performance'}:
        state = await runtime.board.snapshot(**runtime.identity)
        if state['revision_stamp'] != revision:
            raise DirectorInputError('Clip authoring requires the current accepted frame board revision')
        if not state.get('slots') or any(not row.get('generated_media_id') or not row.get('generated_media') for row in state['slots']):
            return runtime.result('needs_input', stage='prepare', prerequisites=['generated_frames_before_clip_authoring'])
        coverage = await runtime.read(refs['coverage'], 'intent')
        by_id = {intent['frame_id']: intent for intent in coverage['frame_intents']}
        assignment['generated_frames'] = [{'frame_id': row['frame_id'], 'intent': by_id[row['frame_id']],
            'generated_media_id': row['generated_media_id'], 'record': row['generated_media']['record']} for row in state['slots']]
    request_id = 'owner_' + runtime.id(target, 'request', revision)
    owner_runtime = {'format': 'storyatom.director_runtime/v1', 'phase': phase, 'project_id': runtime.identity['project_id'],
        'scope': scope, 'revision_stamp': revision, 'request_id': request_id,
        'context_manifest_id': 'context_' + runtime.id(target, 'context', revision),
        'board_id': 'board_' + runtime.context['run_id'], 'capability_id': revision['capability_revision'],
        'budget_snapshot_id': revision['budget_revision'], 'catalog': catalog, 'look_snapshots': looks,
        'budget_plan': vendor_plan, 'spend_authorization': runtime.context['plan'], 'assignment': assignment,
        'source_reference': refs['source'], 'graph_reference': refs['graph']}
    if phase in {'coverage', 'clip_planning', 'clip_performance'}:
        owner_runtime.update(version_fields(runtime.context))
    if authorization:
        owner_runtime['owner_preparation_instruction'] = authorization['reason']
    if clip_capacity_repair:
        owner_runtime['clip_capacity_repair'] = clip_capacity_repair
    if phase == 'coverage':
        from pipeline.directing.coverage_capacity import coverage_attach_format, coverage_constraints
        owner_runtime['coverage_identity_policy'] = 'storyatom.server_owned_coverage/v1'
        if runtime.context['plan'].get('format') == 'ms.spend_authorization/v1':
            owner_runtime['coverage_policy'] = 'ms.sequential_coverage/v1'
            owner_runtime['production_guidance'] = dict(runtime.context.get('production_guidance') or {})
            if coverage_compatibility_repair:
                owner_runtime['coverage_compatibility_repair'] = coverage_compatibility_repair
        owner_runtime['coverage_observer_constraints'] = coverage_constraints(
            config=runtime.config, executor_reference=refs['executor_config'], catalog=catalog,
            catalog_reference=refs['catalog'], plan=runtime.context['plan'],
            attach_format=coverage_attach_format(runtime.context))
    if coverage_output_repair:
        owner_runtime['coverage_output_repair'] = coverage_output_repair
    if phase == 'visuals':
        from pipeline.directing.visual_preparation import build_visual_owner_catalog
        owner_runtime['bible_id'] = 'bible_' + runtime.id(target, 'bible', revision)
        owner_runtime['catalog_draft_reference'] = refs['catalog_draft']
        visual_catalog = await build_visual_owner_catalog(runtime)
        if visual_catalog is not None:
            owner_runtime['visual_catalog'] = visual_catalog
            owner_runtime['reference_artifact_ids'] = [row['artifact_id'] for row in visual_catalog['panels']]
        owner_runtime['renderer_prompt_constraints'] = await frozen_renderer_constraints(runtime.read, runtime.context)
        if visual_resolution_repair:
            owner_runtime['rejected_visual_draft'] = await runtime.read(visual_resolution_repair['draft_reference'], 'look')
            owner_runtime['visual_decision_resolution'] = visual_resolution_repair['unresolved_decisions']
            checked = await preflight_visual_bible(owner_runtime['rejected_visual_draft'])
            if not checked['valid']:
                owner_runtime['visual_repair_diagnostics'] = checked
                owner_runtime['owner_review_reason'] = 'Repair the saved visual draft against the canonical source.'
        if getattr(runtime, 'repair', None):
            owner_runtime['rejected_visual_draft'] = await runtime.read(runtime.repair['candidate']['visual_bible_reference'], 'look')
            owner_runtime['owner_review_reason'] = runtime.repair['reason']
            if not runtime.repair['look_preflight']['valid']:
                owner_runtime['visual_repair_diagnostics'] = runtime.repair['look_preflight']
            if runtime.repair.get('renderer_capacity', {}).get('blocked'):
                owner_runtime['visual_renderer_repair_diagnostics'] = runtime.repair['renderer_capacity']
    if phase in {'clip_planning', 'clip_performance'}:
        from pipeline.directing.renderer_projection import clip_authoring_constraints
        from pipeline.directing.video_routes import video_operation_options
        owner_runtime.update(coverage_plan=coverage, accepted_frames=assignment['accepted_frames'],
            clip_policy=assignment['clip_policy'], plan_id='clip_plan_' + runtime.id('clips', 'plan', revision),
            clip_slots=[{'clip_id': 'clip_' + runtime.id(str(index), 'clip_slot', revision),
                'delivery_plan_id': 'delivery_' + runtime.id(str(index), 'delivery_slot', revision)}
                for index in range(len(assignment['accepted_frames']))])
        owner_runtime['operation_options'] = video_operation_options(evidence={
            row['request_profile_id']: {'account_access': True, 'budget_authorized': True, 'transport_canary_passed': True,
                'capability_revision': runtime.config['capability_revision'], 'tariff_revision': runtime.config['tariff_revision'],
                'schema_sha256': row.get('schema_sha256'),
                }
            for row in runtime.config['videos']})
        if phase == 'clip_performance':
            owner_runtime['clip_plan'] = await runtime.read(refs['clip_plan'], 'intent')
        owner_runtime['renderer_authoring_constraints'] = clip_authoring_constraints(
            runtime.config, refs['executor_config'], owner_runtime)
    prepared = await prepare_story_owner(cloud=runtime.cloud, project_id=runtime.identity['project_id'],
        user_id=runtime.identity['user_id'], runtime_context=owner_runtime, limits=runtime.limits.images)
    input_ref = await runtime.put(prepared.record())
    route = agent_route(runtime.config)
    if (phase in {'coverage', 'clip_planning', 'clip_performance'}
            and runtime.context['plan'].get('format') == 'ms.spend_authorization/v1'):
        from pipeline.production.coverage_output import owner_output_route
        route = owner_output_route(route)
    try:
        await owner.reserve(**runtime.identity, attempt_id=attempt_id, input_reference=input_ref,
            route=route, usage_job_id=runtime.context['usage_job_id'],
            **({'repair': True, 'purpose': 'contract_repair'} if coverage_output_repair or owner_prompt_remint or visual_catalog_pages_remint else
                {'repair': True, 'purpose': 'semantic_replan'} if clip_capacity_repair or coverage_compatibility_repair or visual_resolution_repair else
                runtime.reasoning_reservation_options(attempt_id,
                    purpose=(runtime.repair.get('purpose', 'semantic_replan') if getattr(runtime, 'repair', None) else 'normal'))))
    except Exception as exc:
        from pipeline.production.repair_policy import map_reservation_failure
        mapped = map_reservation_failure(exc)
        if mapped:
            return runtime.result('needs_input', stage='prepare', reason=mapped)
        raise
    paid = await owner.execute(**runtime.identity, **runtime.fence, attempt_id=attempt_id)
    return await _finish_owner(runtime, owner, paid, phase, target)


async def _finish_owner(runtime, owner, paid, phase, target):
    output_repair_targets = {
        'coverage': {'authoring_coverage', 'authoring_coverage_sequential_v1'},
        'clip_planning': {'authoring_clip_planning'},
        'clip_performance': {'authoring_clip_performance'},
    }
    if (target in output_repair_targets.get(phase, set())
            and paid.get('status') == 'needs_input'
            and paid.get('reason') in {'paid_response_validation_failed', 'storyatom_invalid_shape'}
            and paid.get('attempt', {}).get('response_manifest')):
        from pipeline.production.coverage_output import truncated_owner_output
        attempt = paid['attempt']
        restored, _ = await owner._restore(runtime.identity['project_id'], runtime.identity['user_id'], attempt)
        request = json.loads(restored.assembled.task_json)['OWNER_REQUEST']
        response = await runtime.read(attempt['response_manifest'], 'observation')
        if truncated_owner_output(runtime.context['plan'], request, attempt, response):
            repair_phase = 'Coverage' if phase == 'coverage' else phase.replace('_', ' ').capitalize()
            return await prepare_claimed_production(runtime, coverage_output_repair={
                'original_attempt_id': attempt['id'], 'original_response_reference': attempt['response_manifest'],
                'reason': f'{repair_phase} response ended at the retired 8192-token output ceiling.'})
    if (phase == 'coverage' and target == 'authoring_coverage'
            and paid.get('status') == 'needs_input'
            and paid.get('reason') == 'paid_response_validation_failed'
            and paid.get('attempt', {}).get('status') == 'complete'
            and paid['attempt'].get('outcome') == 'delivered'):
        from pipeline.production.coverage_recovery import legacy_coverage_rejection
        attempt = paid['attempt']
        restored, _ = await owner._restore(runtime.identity['project_id'], runtime.identity['user_id'], attempt)
        request = json.loads(restored.assembled.task_json)['OWNER_REQUEST']
        envelope = await runtime.read(paid['output_reference'], 'observation')
        if legacy_coverage_rejection(runtime.context['plan'], request, envelope):
            return await prepare_claimed_production(runtime, coverage_compatibility_repair={
                'original_attempt_id': attempt['id'], 'original_output_reference': paid['output_reference'],
                'reason': 'Retired compatibility allocation imposed one frame per scene.'})
    rejected_visual = (phase == 'visuals' and paid['status'] == 'needs_input'
                       and paid.get('attempt', {}).get('status') == 'complete')
    if paid['status'] != 'authoring_ready' and not rejected_visual:
        reminted = await _maybe_remint_failed_clip_owner(runtime, owner, paid, phase, target)
        if reminted is not None:
            return reminted
        return await runtime._pending(paid, 'prepare', target, 0, 1)
    # Recover the exact provider text, including malformed/duplicate fields, from
    # the purchased response artifact; never substitute reserialized JSON.
    attempt = paid['attempt']
    request_record = await runtime.read(attempt['input_manifest'], 'manifest')
    prepared = await restore_story_owner(cloud=runtime.cloud, project_id=runtime.identity['project_id'],
                                         user_id=runtime.identity['user_id'], input_reference=request_record['input_reference'], limits=runtime.limits.images)
    response = await runtime.read(attempt['response_manifest'], 'observation')
    if rejected_visual and (response.get('status') != 'completed'
                            or response.get('model') != attempt['tariff_snapshot']['model']):
        return await runtime._pending(paid, 'prepare', target, 0, 1)
    output = response.get('output')
    texts = []
    if isinstance(output, list):
        texts = [part.get('text') for item in output if isinstance(item, dict)
                 and item.get('type') == 'message' and item.get('role') == 'assistant' and isinstance(item.get('content'), list)
                 for part in item['content'] if isinstance(part, dict) and part.get('type') == 'output_text']
    if len(texts) != 1 or not isinstance(texts[0], str):
        return await runtime._pending(paid, 'prepare', target, 0, 1)
    receipt = await accept_story_owner(cloud=runtime.cloud, project_id=runtime.identity['project_id'],
                                       user_id=runtime.identity['user_id'], prepared=prepared, raw_response=texts[0])
    repair_only = phase == 'visuals' and bool(receipt.get('draft_reference'))
    if receipt['status'] != 'accepted' and not repair_only:
        return runtime.result('needs_input', stage='prepare', diagnostic_reference=receipt['receipt_reference'])
    if getattr(runtime, 'clip_capacity_repair', None):
        from pipeline.directing.clip_capacity_repair import commit_repair
        return await commit_repair(runtime, prepared, attempt, receipt)
    if phase == 'visuals':
        draft_reference = receipt['draft_reference'] if repair_only else receipt['result_reference']
        draft = await runtime.read(draft_reference, 'look')
        checked = await preflight_visual_bible(draft)
        unresolved = draft.get('unresolved_decisions') or []
        if receipt['status'] != 'accepted' or not checked['valid'] or unresolved:
            if '_resolution_v1_' not in target:
                return await prepare_claimed_production(runtime, visual_resolution_repair={
                    'draft_reference': draft_reference, 'unresolved_decisions': unresolved})
            diagnostic = await runtime.put({'format': 'ms.visual_decision_block/v1',
                'draft_reference': draft_reference, 'receipt_reference': receipt['receipt_reference'],
                'unresolved_decisions': unresolved, 'look_preflight': checked,
                'reason': 'Visual source conflicts remain after the bounded Morpheus repair.'})
            return runtime.result('needs_input', stage='prepare', diagnostic_reference=diagnostic,
                reason='visual_contract_requires_input', repairability='human_input_required')
        # Story Atom validates the source-shaped draft; Morpheus owns the
        # automatic production decision. Persist both immutable versions and
        # an audit reference before attaching the approved one to the run.
        approved = {**draft, 'approval': 'approved'}
        approval = await runtime.cloud.put(project_id=runtime.identity['project_id'],
            user_id=runtime.identity['user_id'], content=canonical(approved),
            media_type='application/json', role='look')
        decision_reference = await runtime.put({'format': 'ms.visual_decision/v1',
            'run_id': runtime.context['run_id'], 'decision': 'approved',
            'draft_reference': draft_reference, 'approved_reference': approval.reference(),
            'receipt_reference': receipt['receipt_reference'], 'look_preflight': checked,
            'authority': 'morpheus.production.visual/v1'})
        await _attach(runtime, {'visual_bible': approval.reference(), 'visual_decision': decision_reference})
        return await prepare_claimed_production(runtime)
    output_key = 'coverage' if phase == 'coverage' else 'clip_plan' if phase == 'clip_planning' else 'clip_lane'
    await _attach(runtime, {output_key: receipt['result_reference']})
    if phase == 'coverage':
        from pipeline.directing.coverage_capacity import frozen_coverage_capacity
        evidence = await frozen_coverage_capacity(runtime.read, runtime.context)
        if evidence and evidence['blocked']:
            diagnostic = await runtime.put(evidence)
            return runtime.result(
                'needs_input', stage='prepare', prepared_phase=phase,
                diagnostic_reference=diagnostic, receipt_reference=receipt['receipt_reference'],
                result_reference=receipt['result_reference'])
    if phase == 'clip_planning':
        # A durable clip plan is the checkpoint between distinct metered owners.
        return await prepare_claimed_production(runtime)
    return runtime.result('complete', stage='prepare', completed=1, total=1,
                          prepared_phase=phase, receipt_reference=receipt['receipt_reference'], result_reference=receipt['result_reference'])
