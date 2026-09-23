"""Exact generated scene history for the next adaptive image-director call."""
import asyncio
from copy import deepcopy

from pipeline.directing.media import ImageSelection, _dimensions
from pipeline.directing.contract_version import version, require_same_version
from pipeline.directing.prompts import DirectorInputError
from pipeline.production.visual_board import build_visual_board
from pipeline.storyatom.contracts import contract_call
from pipeline.production.generated_media import artifact as media_artifact, fact as media_fact, fact_id as media_id, record as media_record


async def prepare_rolling_frame_board(runtime, intent: dict, state: dict, index: int, *,
                                      completed_frame_sequence: bool = False,
                                      direct_image_artifact_ids=()) -> dict:
    """Keep exact generated lineage with only deliberate direct full-image transport.

    This prepares new work only. Recovery must restore the original paid input
    manifest instead of retrofitting newer context into a historical request.
    Callers merge these selections with catalog and predecessor inputs before
    their complete image-count/byte/cost preflight. Generated pixels are the
    continuity evidence; no observer output is required.
    """
    identity, revision = runtime.identity, deepcopy(state['revision_stamp'])
    slots = state['slots']
    target, scene = intent['clip_id' if completed_frame_sequence else 'frame_id'], intent['scene_id']
    if completed_frame_sequence:
        if not version(runtime.context) or index != len(slots) or not slots:
            raise DirectorInputError('Clip Chronicle requires the complete generated frame sequence')
        valid_target = True
    else:
        valid_target = (type(index) is int and 0 <= index < len(slots)
            and slots[index]['frame_id'] == target and slots[index]['scene_id'] == scene)
    if (not valid_target or type(index) is not int
            or state.get('project_id') != identity['project_id'] or state.get('run_id') != identity['run_id']):
        raise DirectorInputError('Rolling storyboard requires the exact owned authored target and slot')
    previous = slots[:index]
    if any(not media_id(slot) or not media_fact(slot)
            or media_fact(slot).get('id') != media_id(slot) for slot in previous):
        raise DirectorInputError('Rolling storyboard cannot skip a missing generated-media predecessor')
    require_same_version(runtime.context, intent)
    native = bool(version(runtime.context))
    scene_slots = list(previous) if native else [slot for slot in previous if slot['scene_id'] == scene]
    requested_direct_ids = list(direct_image_artifact_ids)
    if len(requested_direct_ids) != len(set(requested_direct_ids)):
        raise DirectorInputError('Clip Chronicle direct image identities must be unique')
    if requested_direct_ids and not completed_frame_sequence:
        raise DirectorInputError('Explicit Chronicle anchors are only valid for a completed frame sequence')
    record = {'format': 'ms.rolling_scene_storyboard/v1', 'scene_id': scene, 'target_frame_id': target,
        'revision_stamp': revision, 'predecessor_generated_media_id': media_id(previous[-1]) if previous else None,
        'panel_order': [slot['frame_id'] for slot in scene_slots], 'generated_panels': [],
        'board': None, 'provenance_reference': None,
        'guidance': 'Analysis only. Inspect the generated images and storyboard for visual continuity. '
            'Panel borders and labels are not scene composition or renderer references.'}
    predecessor_id = (media_artifact(previous[-1])['artifact_id'] if previous else None)
    if native:
        record.update(format='ms.visual_chronicle/v1',
            director_contract_version=version(runtime.context), representation='ordered_generated_images',
            # Frame generation never attaches originals; clip Chronicle may still
            # name deliberate anchors for full-resolution conditioning.
            direct_image_artifact_ids=(requested_direct_ids if completed_frame_sequence else []),
            direct_reference_reason=(
                'Authored clip anchors selected for full-resolution conditioning; other generated frames remain Chronicle lineage.'
                if completed_frame_sequence else
                'Generated frames are the storyboard PDF plus panel JSON; originals are not re-attached.'),
            guidance='Derived visual history, not workflow authority. Inspect the frames catalog PDF and panel JSON. '
                'Older images are represented by labelled catalog cells, not repeated full-image transport. '
                'Selected generation references use the exact original source pixels. Uncertainty remains uncertainty.')
    result = {'selections': [], 'observations': [], 'observation_references': [],
        'prior_generated_artifact_ids': [],
        'scene_storyboard': record, 'context_reference': None}
    if not scene_slots:
        if not completed_frame_sequence:
            from pipeline.directing.visual_preparation import build_approved_reference_catalog
            record['reference_catalog'] = await build_approved_reference_catalog(runtime)
        if native:
            result['context_reference'] = await runtime.put(record)
        return result
    source_ids = {media_artifact(slot)['artifact_id'] for slot in scene_slots}
    if not set(record.get('direct_image_artifact_ids') or []).issubset(source_ids):
        raise DirectorInputError('Clip Chronicle direct image is absent from the generated frame sequence')
    derived = await build_visual_board(board=runtime.board, **identity, expected_revision=revision,
        frame_ids=record['panel_order'], catalog_reference=runtime.context['refs']['catalog'],
        purpose='analysis', annotation_mode='minimal_labels', columns=min(2, len(scene_slots)))
    record.update(board=derived['board'], provenance_reference=derived['provenance'])
    # Frame generation feeds stills only as the storyboard PDF (page images).
    # Clip Chronicle may still attach deliberate direct_image_artifact_ids.
    direct_ids = set(record.get('direct_image_artifact_ids') or []) if completed_frame_sequence else set()
    for slot, cell in zip(scene_slots, derived['board']['cells'], strict=True):
        generated = media_record(slot)
        reference = generated['artifact']
        if (cell['frame_id'] != slot['frame_id'] or cell.get('generated_media_id') != media_id(slot)
                or cell['source_artifact_id'] != reference['artifact_id'] or cell['source_sha256'] != reference['sha256']):
            raise DirectorInputError('Rolling storyboard panel differs from its durable generated image')
        # Selectable originals are distinct from direct director transport.
        # Frame catalogs suppress duplicate pixels while retaining edit bases.
        attach_full = not completed_frame_sequence or reference['artifact_id'] in direct_ids
        if attach_full:
            result['selections'].append(ImageSelection(reference, (slot['frame_id'],), ('previous_frame',)))
        result['prior_generated_artifact_ids'].append(reference['artifact_id'])
        record['generated_panels'].append({**cell, 'generated_media_id': media_id(slot), 'artifact_reference': reference,
            **({'scene_id': slot['scene_id'], 'status': 'generated'} if native else {})})
    result['prior_generated_artifact_ids'] = list(dict.fromkeys(result['prior_generated_artifact_ids']))
    # The generated frame and catalogue are sufficient rolling context; no
    # observer-generated interpretation is loaded or emitted.
    record['frames_catalog'] = await build_generated_frames_catalog(runtime, scene_slots, derived['board']['cells'])
    if not completed_frame_sequence:
        from pipeline.directing.visual_preparation import build_approved_reference_catalog
        record['reference_catalog'] = await build_approved_reference_catalog(runtime)
    # Immutable manifest keeps complete generated-media and visual-tag lineage.
    result['context_reference'] = await runtime.put(record)
    current = await runtime.board.snapshot(**identity)
    if current['revision_stamp'] != revision:
        raise DirectorInputError('Rolling storyboard changed during preparation; rebuild from current generated media')
    return result


async def build_generated_frames_catalog(runtime, slots, cells):
    """Persist a complete labelled PDF survey of durable generated frames."""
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
        reference = media_artifact(slot)
        remaining = min(limits.max_image_bytes, limits.max_total_bytes - total)
        if remaining < 1:
            raise DirectorInputError('Frames catalog sources exceed the configured byte limit')
        artifact, raw = await cloud.read(project_id=identity['project_id'],
            user_id=identity['user_id'], artifact_id=reference['artifact_id'], maximum_bytes=remaining)
        if (artifact.reference() != reference or artifact.role != 'frame'
                or cell['frame_id'] != slot['frame_id'] or cell['source_artifact_id'] != artifact.artifact_id):
                raise DirectorInputError('Frames catalog plate differs from its current generated image')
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
            'source_ids': [slot['frame_id']], 'generated_media_id': media_id(slot)})
    title = 'Generated frames catalog'
    document = await persist_storyboard_catalog_pdf(
        cloud=cloud, project_id=identity['project_id'], user_id=identity['user_id'],
        panels=panels, title=title)
    page_images = await persist_storyboard_catalog_page_images(
        cloud=cloud, project_id=identity['project_id'], user_id=identity['user_id'],
        panels=panels, title=title)
    return catalog_document(
        format='ms.generated_frames_catalog/v1', document=document, panels=metadata,
        page_images=page_images,
        guidance=('Complete generated-frame survey. Catalog pages are attached as images; use panel '
                  'JSON for exact frame ids, tags, paths and artifact identity. Return only the '
                  'response schema JSON — never emit tool calls or pdf_browse.'))
