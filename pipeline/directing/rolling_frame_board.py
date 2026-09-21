"""Exact accepted scene history for the next adaptive image-director call."""
import asyncio
from copy import deepcopy

from pipeline.directing.media import ImageSelection, _dimensions
from pipeline.directing.contract_version import version, require_same_version
from pipeline.directing.prompts import DirectorInputError
from pipeline.production.visual_board import build_visual_board
from pipeline.directing.observed_state import validate_observation
from pipeline.storyatom.contracts import contract_call


async def prepare_rolling_frame_board(runtime, intent: dict, state: dict, index: int, *,
                                      completed_frame_sequence: bool = False,
                                      direct_image_artifact_ids=()) -> dict:
    """Keep exact accepted lineage with only deliberate direct full-image transport.

    This prepares new work only. Recovery must restore the original paid input
    manifest instead of retrofitting newer context into a historical request.
    Callers merge these selections/observations with catalog and predecessor
    inputs before their complete image-count/byte/cost preflight.
    """
    identity, revision = runtime.identity, deepcopy(state['revision_stamp'])
    slots = state['slots']
    target, scene = intent['clip_id' if completed_frame_sequence else 'frame_id'], intent['scene_id']
    if completed_frame_sequence:
        if not version(runtime.context) or index != len(slots) or not slots:
            raise DirectorInputError('Clip Chronicle requires the complete accepted frame sequence')
        valid_target = True
    else:
        valid_target = (type(index) is int and 0 <= index < len(slots)
            and slots[index]['frame_id'] == target and slots[index]['scene_id'] == scene)
    if (not valid_target or type(index) is not int
            or state.get('project_id') != identity['project_id'] or state.get('run_id') != identity['run_id']):
        raise DirectorInputError('Rolling storyboard requires the exact owned authored target and slot')
    previous = slots[:index]
    if any(not slot.get('accepted_take_id') or not slot.get('acceptance')
            or slot['acceptance']['id'] != slot['accepted_take_id'] for slot in previous):
        raise DirectorInputError('Rolling storyboard cannot skip an unaccepted predecessor')
    require_same_version(runtime.context, intent)
    native = bool(version(runtime.context))
    scene_slots = list(previous) if native else [slot for slot in previous if slot['scene_id'] == scene]
    requested_direct_ids = list(direct_image_artifact_ids)
    if len(requested_direct_ids) != len(set(requested_direct_ids)):
        raise DirectorInputError('Clip Chronicle direct image identities must be unique')
    if requested_direct_ids and not completed_frame_sequence:
        raise DirectorInputError('Explicit Chronicle anchors are only valid for a completed frame sequence')
    record = {'format': 'ms.rolling_scene_storyboard/v1', 'scene_id': scene, 'target_frame_id': target,
        'revision_stamp': revision, 'predecessor_acceptance_id': previous[-1]['accepted_take_id'] if previous else None,
        'panel_order': [slot['frame_id'] for slot in scene_slots], 'accepted_panels': [],
        'board': None, 'provenance_reference': None,
        'guidance': 'Analysis only. Use the full original images and their observations for continuity. '
            'Panel borders and labels are not scene composition or approved renderer references.'}
    predecessor_id = (previous[-1]['acceptance']['record']['artifact']['artifact_id'] if previous else None)
    if native:
        record.update(format='ms.visual_chronicle/v1',
            director_contract_version=version(runtime.context), representation='ordered_accepted_images_and_observations',
            # Frame generation never attaches originals; clip Chronicle may still
            # name deliberate anchors for full-resolution conditioning.
            direct_image_artifact_ids=(requested_direct_ids if completed_frame_sequence else []),
            direct_reference_reason=(
                'Authored clip anchors selected for full-resolution conditioning; other accepted frames remain Chronicle lineage.'
                if completed_frame_sequence else
                'Accepted frames are the storyboard PDF plus panel JSON; originals are not re-attached.'),
            guidance='Derived visual history, not workflow authority. Inspect the frames catalog PDF and panel JSON alongside each accepted observation. '
                'Older images are represented by labelled catalog cells, not repeated full-image transport. '
                'Selected generation references use the exact original source pixels. Uncertainty remains uncertainty.')
    result = {'selections': [], 'observations': [], 'observation_references': [],
        'prior_accepted_artifact_ids': [], 'scene_storyboard': record, 'context_reference': None}
    if not scene_slots:
        if not completed_frame_sequence:
            from pipeline.directing.visual_preparation import build_approved_reference_catalog
            record['reference_catalog'] = await build_approved_reference_catalog(runtime)
        if native:
            result['context_reference'] = await runtime.put(record)
        return result
    source_ids = {slot['acceptance']['record']['artifact']['artifact_id'] for slot in scene_slots}
    if not set(record.get('direct_image_artifact_ids') or []).issubset(source_ids):
        raise DirectorInputError('Clip Chronicle direct image is absent from the accepted frame sequence')
    derived = await build_visual_board(board=runtime.board, **identity, expected_revision=revision,
        frame_ids=record['panel_order'], catalog_reference=runtime.context['refs']['catalog'],
        purpose='analysis', annotation_mode='minimal_labels', columns=min(2, len(scene_slots)))
    record.update(board=derived['board'], provenance_reference=derived['provenance'])
    # Frame generation feeds stills only as the storyboard PDF (page images).
    # Clip Chronicle may still attach deliberate direct_image_artifact_ids.
    direct_ids = set(record.get('direct_image_artifact_ids') or []) if completed_frame_sequence else set()
    for slot, cell in zip(scene_slots, derived['board']['cells'], strict=True):
        accepted = slot['acceptance']['record']
        reference = accepted['artifact']
        if (cell['frame_id'] != slot['frame_id'] or cell['acceptance_id'] != slot['accepted_take_id']
                or cell['source_artifact_id'] != reference['artifact_id'] or cell['source_sha256'] != reference['sha256']):
            raise DirectorInputError('Rolling storyboard panel differs from its accepted original')
        observation_ref = accepted['observation']
        observation = await runtime.read(observation_ref, 'observation')
        await validate_observation(observation, require_state=native)
        if (observation['artifact_id'] != reference['artifact_id'] or observation['intent_id'] != slot['frame_id']
                or observation['modality'] != 'still'
                or not any(item['artifact_id'] == reference['artifact_id'] for item in observation['evidence'])):
            raise DirectorInputError('Rolling storyboard observation does not describe its exact accepted frame')
        # Selectable originals are distinct from direct director transport.
        # Frame catalogs suppress duplicate pixels while retaining edit bases.
        attach_full = not completed_frame_sequence or reference['artifact_id'] in direct_ids
        if attach_full:
            result['selections'].append(ImageSelection(reference, (slot['frame_id'],), ('previous_frame',)))
        result['observations'].append(observation)
        result['observation_references'].append(observation_ref)
        result['prior_accepted_artifact_ids'].append(reference['artifact_id'])
        record['accepted_panels'].append({**cell, 'artifact_reference': reference,
            'observation_reference': observation_ref, 'observation_id': observation['observation_id'],
            **({'scene_id': slot['scene_id'], 'accepted_observation': observation, 'status': 'accepted'} if native else {})})
    result['prior_accepted_artifact_ids'] = list(dict.fromkeys(result['prior_accepted_artifact_ids']))
    record['frames_catalog'] = await build_accepted_frames_catalog(runtime, scene_slots, derived['board']['cells'])
    if not completed_frame_sequence:
        from pipeline.directing.visual_preparation import build_approved_reference_catalog
        record['reference_catalog'] = await build_approved_reference_catalog(runtime)
    # Immutable manifest keeps complete panel/acceptance/tag/observation lineage.
    result['context_reference'] = await runtime.put(record)
    current = await runtime.board.snapshot(**identity)
    if current['revision_stamp'] != revision:
        raise DirectorInputError('Rolling storyboard changed during preparation; rebuild from current accepted takes')
    return result


async def build_accepted_frames_catalog(runtime, slots, cells):
    """Persist a complete labelled PDF survey of the current accepted frames."""
    from pipeline.directing.catalog_pdf import (
        catalog_document,
        persist_storyboard_catalog_page_images,
        persist_storyboard_catalog_pdf,
    )
    from pipeline.export_archives import StoryboardPanel

    if not slots:
        return None
    identity = runtime.identity
    cloud, limits = runtime.board.cloud, runtime.board.limits
    panels, metadata = [], []
    total = 0
    for index, (slot, cell) in enumerate(zip(slots, cells, strict=True), 1):
        reference = slot['acceptance']['record']['artifact']
        remaining = min(limits.max_image_bytes, limits.max_total_bytes - total)
        if remaining < 1:
            raise DirectorInputError('Frames catalog sources exceed the configured byte limit')
        artifact, raw = await cloud.read(project_id=identity['project_id'],
            user_id=identity['user_id'], artifact_id=reference['artifact_id'], maximum_bytes=remaining)
        if (artifact.reference() != reference or artifact.role != 'frame'
                or cell['frame_id'] != slot['frame_id'] or cell['source_artifact_id'] != artifact.artifact_id):
            raise DirectorInputError('Frames catalog plate differs from its current accepted take')
        await asyncio.to_thread(_dimensions, raw, artifact.media_type, limits.max_pixels)
        total += len(raw)
        paths = list(dict.fromkeys([artifact.reference()['durable_uri']]))
        heading = f"#{index} frame={slot['frame_id']}"
        caption = (f"tags={','.join(cell.get('entity_ids') or []) or '-'} | "
            f"variant={','.join(cell.get('variant_ids') or []) or '-'} | path={' ; '.join(paths)}")
        panels.append(StoryboardPanel(image=raw, heading=heading, caption=caption))
        metadata.append({'panel_id': 'panel_' + str(index), 'frame_id': slot['frame_id'],
            'artifact_id': artifact.artifact_id, 'artifact_reference': reference,
            'entity_ids': list(cell.get('entity_ids') or []),
            'variant_ids': list(cell.get('variant_ids') or []),
            'tags': list(cell.get('component_ids') or []),
            'roles': ['frame'], 'logical_paths': paths,
            'source_ids': [slot['frame_id']], 'acceptance_id': slot['accepted_take_id']})
    title = 'Accepted frames catalog'
    document = await persist_storyboard_catalog_pdf(
        cloud=cloud, project_id=identity['project_id'], user_id=identity['user_id'],
        panels=panels, title=title)
    page_images = await persist_storyboard_catalog_page_images(
        cloud=cloud, project_id=identity['project_id'], user_id=identity['user_id'],
        panels=panels, title=title)
    return catalog_document(
        format='ms.frames_catalog/v1', document=document, panels=metadata,
        page_images=page_images,
        guidance=('Complete accepted-frame survey. Catalog pages are attached as images; use panel '
                  'JSON for exact frame ids, tags, paths and artifact identity. Return only the '
                  'response schema JSON — never emit tool calls or pdf_browse.'))
