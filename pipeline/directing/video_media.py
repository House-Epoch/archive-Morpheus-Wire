"""Video-specific multimodal preparation with exact cloud temporal evidence.

The director receives generated frames, actual board pixels, and accurately
scoped video samples. Observer output is not a continuity prerequisite or gate.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
from collections.abc import Sequence
from dataclasses import dataclass

from pipeline.directing.media import (
    _REFERENCE_ROLES,
    AttachedDocument,
    AttachedImage,
    ImageSelection,
    PreparedImageDirector,
    _attach_frames_catalog,
    _dimensions,
    _json,
)
from pipeline.directing.prompts import AssembledDirector, DirectorInputError, assemble
from pipeline.directing.video_samples import VideoEvidenceLimits
from pipeline.production.artifacts import CloudArtifacts
from pipeline.directing.contract_version import type_for, require_same_version
from pipeline.production.generated_media import artifact as media_artifact, fact as media_fact, fact_id as media_id
from pipeline.storyatom.contracts import contract_call
from pipeline.directing.direction_content import content_policy, prepare_content


@dataclass(frozen=True)
class PreparedVideoDirector:
    assembled: AssembledDirector
    attachments: tuple[AttachedImage, ...]
    input_digest: str
    required_visual_artifact_ids: tuple[str, ...]
    selection_records: tuple[dict, ...]
    video_sample_references: tuple[dict, ...]
    board_provenance_references: tuple[dict, ...]
    documents: tuple[AttachedDocument, ...] = ()

    def transport_attachments(self):
        return PreparedImageDirector(self.assembled, self.attachments, self.input_digest,
                                     self.required_visual_artifact_ids, self.documents).transport_attachments()

    def transport_documents(self) -> tuple[AttachedDocument, ...]:
        return self.documents

    def messages(self) -> list[dict]:
        # Same image transport, different prepared type and provenance. Sample
        # limitations are in the first task message.
        return PreparedImageDirector(self.assembled, self.attachments, self.input_digest,
                                     self.required_visual_artifact_ids, self.documents).messages()

    def record(self) -> dict:
        record = {'format': 'morpheus.video_director_input/v2', 'input_digest': self.input_digest,
            'prompt_release': self.assembled.prompt_release, 'instruction': self.assembled.instruction,
            'task_json': self.assembled.task_json, 'instruction_sha256': self.assembled.instruction_sha256,
            'task_sha256': self.assembled.task_sha256,
            'required_visual_artifact_ids': list(self.required_visual_artifact_ids),
            'selections': list(self.selection_records),
            'video_sample_references': list(self.video_sample_references),
            'board_provenance_references': list(self.board_provenance_references),
            'attachments': [image.manifest() for image in self.attachments]}
        if self.documents:
            record['document_attachments'] = [document.manifest() for document in self.documents]
        return record


async def prepare_video_director(*, cloud: CloudArtifacts, project_id: str, user_id: str, task: dict,
                                 selections: Sequence[ImageSelection], required_visual_artifact_ids: Sequence[str],
                                 limits: VideoEvidenceLimits, observation_references: Sequence[dict] = (),
                                 video_sample_references: Sequence[dict] = (),
                                 board_provenance_references: Sequence[dict] = ()) -> PreparedVideoDirector:
    limits.validate()
    value = json.loads(_json(task))
    if not content_policy(value):
        assemble('video_director', value)
    if 'renderer_projection' in value['EXECUTION']:
        from pipeline.directing.renderer_projection import validate_policy
        validate_policy(value['EXECUTION']['renderer_projection'])
    if value['CALL']['prompt_release'] not in {'ms.video-tools/2.0.0', 'ms.director-semantics/2.0.2', 'ms.director-semantics/2.0.3'} or value['PROJECT'].get('project_id') != project_id:
        raise DirectorInputError('Video preparation requires v2 and the exact authorized project')
    context, intent = value['CALL']['context_manifest'], value['TARGET_CLIP'].get('intent')
    require_same_version(value['CALL'], intent)
    if intent.get('format') != 'morpheus.video_assignment/v1':
        await contract_call({'operation': 'validate', 'type': type_for('ClipIntent', intent), 'value': intent})
    elif (not isinstance(intent.get('base_design'), dict)
            or not isinstance(intent.get('duration_authority'), dict)
            or not isinstance(intent.get('brief'), str)):
        raise DirectorInputError('Morpheus video assignment is incomplete')
    if (not context['complete'] or context['unresolved_required_ids'] or context['target_id'] != intent['clip_id']
            or context['look_snapshot_id'] != intent['look_snapshot_id']
            or value['TARGET_CLIP'].get('intent_sha256') != hashlib.sha256(_json(intent).encode()).hexdigest()):
        raise DirectorInputError('Video intent/context is incomplete or differs from its pinned identity')
    required = tuple(required_visual_artifact_ids)
    if len(set(required)) != len(required) or any(not isinstance(identity, str) or not identity for identity in required):
        raise DirectorInputError('Video required visual IDs must be exact and unique')
    selected = tuple(ImageSelection(dict(row.reference), tuple(row.source_ids), tuple(row.allowed_reference_roles))
                     for row in selections)
    moment_contract = value['CALL'].get('selected_moment_video_contract') == 'morpheus.selected_moment_video/v1'
    if ((value['CALL'].get('prompt_release') in {'ms.director-semantics/2.0.2', 'ms.director-semantics/2.0.3'}
            or value['CALL'].get('director_contract_version') == 'storyatom.director_semantics/v2')
            and not moment_contract):
        raise DirectorInputError('Current V2 video authority requires selected-moment authority')
    if value['CALL'].get('director_contract_version') and not moment_contract:
        from pipeline.directing.reference_bindings import validate_candidates
        validate_candidates(value['CALL'], selected)
    sample_refs = tuple(json.loads(_json(row)) for row in video_sample_references)
    board_refs = tuple(json.loads(_json(row)) for row in board_provenance_references)
    # Kept as an input parameter for callers during the contract cutover, but
    # observer artifacts are not read, paired, or required for director input.
    total = 0

    async def read_json(reference: dict, role: str) -> dict:
        nonlocal total
        remaining = limits.images.max_total_bytes-total
        if remaining < 1:
            raise DirectorInputError('Video context exceeds the configured total byte limit')
        artifact, raw = await cloud.read(project_id=project_id, user_id=user_id,
            artifact_id=reference.get('artifact_id'), maximum_bytes=remaining)
        if artifact.reference() != reference or artifact.role != role or artifact.media_type != 'application/json':
            raise DirectorInputError('Video context manifest differs from its exact cloud reference')
        total += len(raw)
        return json.loads(raw)

    chronicle = value['BOARDS'].get('rolling_scene', {})
    if chronicle.get('format') == 'ms.visual_chronicle/v1':
        require_same_version(value['CALL'], chronicle)
        if await read_json(value['BOARDS']['context_reference'], 'manifest') != chronicle:
            raise DirectorInputError('Video Chronicle differs from its exact cloud context')
        panels = chronicle['generated_panels']
        if (chronicle['panel_order'] != [row['frame_id'] for row in panels]
                or any(row.get('status') != 'generated' for row in panels)
                or not set(chronicle['direct_image_artifact_ids']) <= {row['source_artifact_id'] for row in panels}):
            raise DirectorInputError('Video Chronicle requires exact generated ordering and selected direct references')
    documents, catalog_pages = await _attach_frames_catalog(
        cloud, project_id, user_id, value['BOARDS'].get('rolling_scene') or {},
        limits=limits.images, total=total)
    total += (sum(len(document.content) for document in documents)
              + sum(len(page.content) for page in catalog_pages))
    catalog_reference = value['CATALOG'].get('reference')
    look_reference = value['LOOK'].get('reference')
    if not isinstance(catalog_reference, dict) or not isinstance(look_reference, dict):
        raise DirectorInputError('Video preparation requires exact cloud catalog and look references')
    catalog = await read_json(catalog_reference, 'catalog')
    look = await read_json(look_reference, 'look')
    await contract_call({'operation': 'validate', 'type': 'EntityCatalog', 'value': catalog})
    await contract_call({'operation': 'validate', 'type': 'LookSnapshot', 'value': look})
    revision = context['revision']
    if (catalog['project_id'] != project_id or catalog['catalog_revision'] != revision['catalog_revision']
            or catalog['story_revision'] != revision['story_revision'] or catalog['look_revision'] != revision['look_revision']
            or look['snapshot_id'] != intent['look_snapshot_id'] or look['look_revision'] != revision['look_revision']
            or look['scene_id'] != intent['scene_id']):
        raise DirectorInputError('Video catalog/look differs from the exact project, scene or revisions')
    variants = {variant['variant_id']: variant for entry in catalog['entries'] for variant in entry['variants']}
    if not set(intent['required_variant_ids']).issubset(variants):
        raise DirectorInputError('Video canonical catalog is missing a required variant')
    for identity in intent['required_variant_ids']:
        if variants[identity]['availability'] != 'ready':
            raise DirectorInputError('Video required catalog variant is not ready: '+identity)
    value['CATALOG'] = {'reference': catalog_reference, 'snapshot': catalog}
    value['LOOK'] = {'reference': look_reference, 'snapshot': look}

    attached: list[AttachedImage] = []
    media: list[dict] = []
    previous_clip_id = (value.get('CONTINUITY') or {}).get('previous_clip_artifact_id')
    prior_media_ids = [previous_clip_id] if previous_clip_id else []

    async def attach(reference: dict, source_ids: tuple[str, ...], roles: tuple[str, ...],
                     *, sample: bool = False) -> AttachedImage:
        nonlocal total
        if (not source_ids or len(set(source_ids)) != len(source_ids)
                or any(not isinstance(source, str) or not source for source in source_ids)
                or len(set(roles)) != len(roles)):
            raise DirectorInputError('Video image needs exact unique source and role mappings')
        existing = next((item for item in attached if item.artifact.artifact_id == reference.get('artifact_id')), None)
        if existing:
            if sample and existing.artifact.reference() == reference:
                return existing  # repeated identical pixels keep separate timestamp evidence
            raise DirectorInputError('Video image selections contain a duplicate artifact')
        remaining = min(limits.images.max_image_bytes, limits.images.max_total_bytes-total)
        if len(attached) >= limits.images.max_images or remaining < 1:
            raise DirectorInputError('Video images exceed the configured count/byte limit; none were trimmed')
        artifact, raw = await cloud.read(project_id=project_id, user_id=user_id,
            artifact_id=reference.get('artifact_id'), maximum_bytes=remaining)
        eligible = set() if sample and artifact.role == 'video_sample' else _REFERENCE_ROLES.get(artifact.role)
        if artifact.reference() != reference or eligible is None or not set(roles).issubset(eligible):
            raise DirectorInputError('Video image role/hash differs from its pinned cloud source')
        width, height = await asyncio.to_thread(_dimensions, raw, artifact.media_type, limits.images.max_pixels)
        image = AttachedImage(artifact, source_ids, roles, width, height, raw)
        attached.append(image)
        total += len(raw)
        return image

    # Frame generation is checked from the actual current board, not a boolean
    # asserted by task JSON. All preparation is pinned to this snapshot.
    run_id = value['PROJECT'].get('production_run_id')
    if not run_id:
        raise DirectorInputError('Video input requires a durable production run ID')
    from pipeline.production.board import ProductionBoard
    board = ProductionBoard(cloud.client, namespace=cloud.namespace, limits=limits.images)
    if moment_contract:
        from pipeline.production.video_decisions import available_moments
        moment_snapshot = await board.director_moment_snapshot(project_id=project_id, user_id=user_id, run_id=run_id)
        if moment_snapshot['revision_stamp'] != context['revision']:
            raise DirectorInputError('Video context differs from the current selected-moment revision')
        available = available_moments(moment_snapshot)
        if available != value['CALL'].get('available_video_moments'):
            raise DirectorInputError('Video moment candidates differ from the exact durable Director snapshot')
        if value['CALL'].get('director_contract_version'):
            from pipeline.production.video_decisions import moment_reference_candidates
            expected = moment_reference_candidates(available)
            if (value['CALL'].get('reference_candidates') != expected
                    or value['CALL'].get('reference_binding_ids') != [row['binding_id'] for row in expected]):
                raise DirectorInputError('V2 reference candidates differ from exact selected-moment artifacts')
        generated_frames = {row['artifact_reference']['artifact_id']: row for row in available}
        snapshot = {'revision_stamp': moment_snapshot['revision_stamp'], 'slots': []}
        frame_intents = {}
    else:
        snapshot = await board.snapshot(project_id=project_id, user_id=user_id, run_id=run_id)
        if snapshot['revision_stamp'] != context['revision']:
            raise DirectorInputError('Video context differs from the current production revision')
    from pipeline.production.clips import ProductionClips
    clip_board = ProductionClips(cloud.client, namespace=cloud.namespace, limits=limits)
    clip_state = await clip_board.snapshot(project_id=project_id, user_id=user_id, run_id=run_id)
    if clip_state['revision_stamp'] != context['revision']:
        raise DirectorInputError('Clip lane changed before director preparation')
    clip_lane = await read_json(clip_state['lane']['intent_reference'], 'intent')
    pinned = next((row for row in clip_lane['clip_intents'] if row['clip_id'] == intent['clip_id']), None)
    if pinned != intent:
        raise DirectorInputError('Video target differs from its durable authored clip intent')
    position = next((i for i, row in enumerate(clip_state['slots']) if row['clip_id'] == intent['clip_id']), None)
    if position is None:
        raise DirectorInputError('Video target is absent from the authored clip lane')
    predecessor = None
    prior_slot = None
    if position:
        prior_slot = clip_state['slots'][position-1]
        predecessor = media_fact(prior_slot)
        if not predecessor or predecessor.get('id') != media_id(prior_slot):
            raise DirectorInputError('Previous clip has no durable generated-media predecessor')
    continuity = value.get('CONTINUITY') or {}
    expected_previous = media_artifact(prior_slot)['artifact_id'] if predecessor else None
    if continuity.get('previous_clip_artifact_id') != expected_previous:
        raise DirectorInputError('Video predecessor differs from the immediately preceding generated clip')
    if moment_contract:
        if predecessor:
            prior_record = media_fact(prior_slot).get('record') or media_fact(prior_slot)
            sample_reference = prior_record.get('video_samples_reference')
            if (not isinstance(sample_reference, dict) or sample_reference not in sample_refs
                    or continuity.get('previous_clip_generated_media_id') not in (None, predecessor.get('id'))
                    or continuity.get('previous_clip_decision_id') not in (None, prior_record.get('video_decision_id'))):
                raise DirectorInputError('Previous clip continuity must use its exact durable temporal evidence')
        elif sample_refs or continuity.get('previous_clip_generated_media_id') or continuity.get('previous_clip_decision_id'):
            raise DirectorInputError('A first clip cannot claim a previous generated clip')
    if not moment_contract:
        coverage = await read_json(snapshot['lane']['coverage_reference'], 'intent')
        frame_intents = {row['frame_id']: row for row in coverage['frame_intents']}
        from pipeline.production.frame_metadata import generated_frame_metadata
        generated_frames = {media_artifact(slot)['artifact_id']: slot
                    for slot in snapshot['slots'] if media_fact(slot) and media_id(slot) == media_fact(slot).get('id')}
    for selection in selected:
        image = await attach(selection.reference, selection.source_ids, selection.allowed_reference_roles)
        manifest = image.manifest()
        if image.artifact.role == 'frame':
            slot = generated_frames.get(image.artifact.artifact_id)
            if moment_contract:
                decision_id = next((identity for identity in image.source_ids
                    if any(row['decision_id'] == identity for row in value['CALL']['available_video_moments'])), None)
                if (not slot or not decision_id or slot['decision_id'] != decision_id
                        or slot['artifact_reference'] != image.artifact.reference()):
                    raise DirectorInputError('Video frame is not the exact generated Morpheus moment')
                manifest.update({'generated': True, 'generated_media_id': slot['generated_media_id'],
                    'moment_id': slot['moment_id'], 'decision_id': decision_id,
                    'chronology_context': slot['chronology_context']})
            else:
                if (not slot or slot['frame_id'] not in image.source_ids
                        or media_artifact(slot) != image.artifact.reference()):
                    raise DirectorInputError('Video frame is not the exact current generated image')
                manifest['generated'] = True
                manifest['generated_media_id'] = media_id(slot)
                frame_intent = frame_intents.get(slot['frame_id'])
                if not frame_intent:
                    raise DirectorInputError('Generated frame has no complete authored intent/catalog mapping')
                manifest.update(await generated_frame_metadata(board=board, project_id=project_id, user_id=user_id,
                    slot=slot, intent=frame_intent, catalog=catalog))
        media.append(manifest)
    source_evidence = []
    for reference in sample_refs:
        record = await read_json(reference, 'manifest')
        if (record.get('format') != 'morpheus.video_samples/v1' or record.get('representation') != 'temporal_samples'
                or record.get('audio_inspected') is not False or not record.get('limitations')):
            raise DirectorInputError('Video sample evidence must state its actual temporal/audio limitations')
        source = record['source']
        artifact, _ = await cloud.read(project_id=project_id, user_id=user_id,
            artifact_id=source['artifact_id'], maximum_bytes=limits.max_video_bytes)
        if artifact.reference() != source or artifact.role != 'clip' or artifact.media_type != 'video/mp4':
            raise DirectorInputError('Temporal evidence belongs to a different source video')
        samples = record.get('samples', [])
        timestamps = [sample['timestamp_ms'] for sample in samples]
        duration = record['measured_media']['duration_ms']
        if (not samples or len(samples) > limits.max_samples or type(duration) is not int
                or not 0 < duration <= limits.max_duration_ms
                or any(type(t) is not int or not 0 <= t < duration for t in timestamps)
                or sorted(set(timestamps)) != timestamps):
            raise DirectorInputError('Temporal sample mapping is invalid')
        for sample in samples:
            await attach(sample['artifact'], (record['clip_id'],), (), sample=True)
        media.append({**source, 'source_ids': [record['clip_id']], 'representation': 'temporal_samples',
            'allowed_reference_roles': ['previous_clip'] if source['artifact_id'] in prior_media_ids else [],
            'generated': source['artifact_id'] in prior_media_ids, 'samples': samples,
            'audio_inspected': False, 'limitations': record['limitations']})
        source_evidence.append(record)
    media_by_id = {row['artifact_id']: row for row in media}
    if len(media_by_id) != len(media):
        raise DirectorInputError('Video evidence contains duplicate source identities')
    if not (set(required) | set(prior_media_ids)).issubset(media_by_id):
        raise DirectorInputError('Required video visual context is absent; no references were omitted')
    previous_clip = value['CONTINUITY'].get('previous_clip_artifact_id')
    if previous_clip and (previous_clip not in prior_media_ids
            or not any(row['source']['artifact_id'] == previous_clip for row in source_evidence)):
        raise DirectorInputError('Previous generated clip requires its exact temporal samples')
    manifests = []
    for reference in board_refs:
        derived = await read_json(reference, 'manifest')
        if (derived.get('format') != 'morpheus.visual_board/v1' or derived.get('run_id') != run_id
                or derived.get('revision_stamp') != context['revision']):
            raise DirectorInputError('Visual board provenance belongs to a different revision/run')
        manifest = derived['board']
        actual = media_by_id.get(manifest['artifact_id'])
        if not actual or actual['sha256'] != manifest['sha256']:
            raise DirectorInputError('Board pixels are missing from the actual director attachments')
        for cell in manifest['cells']:
            slot = generated_frames.get(cell['source_artifact_id'])
            cell_id = cell.get('generated_media_id')
            if moment_contract:
                if (not slot or slot['decision_id'] != cell.get('frame_id')
                        or slot['generated_media_id'] != cell_id
                        or slot['artifact_reference']['sha256'] != cell['source_sha256']):
                    raise DirectorInputError('Board cell no longer names its exact selected moment source')
            elif (not slot or slot['frame_id'] != cell['frame_id'] or media_id(slot) != cell_id
                    or media_artifact(slot)['sha256'] != cell['source_sha256']):
                raise DirectorInputError('Board cell no longer names its exact generated source')
        manifests.append(manifest)
    board_ids = {row['artifact_id'] for row in manifests}
    if any(image.artifact.role in {'analysis_board', 'provider_storyboard'} and image.artifact.artifact_id not in board_ids
           for image in attached):
        raise DirectorInputError('Every attached board requires durable source-cell provenance')
    page_ids = {image.artifact.artifact_id for image in catalog_pages}
    if page_ids & {image.artifact.artifact_id for image in attached}:
        raise DirectorInputError('Catalog page images collide with selected video attachments')
    attached.extend(catalog_pages)
    for page in catalog_pages:
        media.append(page.manifest())
    value['MEDIA'] = {'artifacts': media, 'temporal_evidence': source_evidence,
                      'transport': 'images-and-limited-temporal-samples/v1'}
    if documents:
        value['MEDIA']['documents'] = [document.manifest() for document in documents]
    value['BOARDS'] = {**value['BOARDS'], 'manifests': manifests}
    # Strip historical observer payload fields so stale review data cannot
    # influence the live director prompt. Generated clip/frame media remains.
    continuity = dict(value.get('CONTINUITY') or {})
    for key in ('observations', 'observation_artifacts', 'previous_observation_id',
                'generated_predecessor_state', 'accepted_predecessor_state'):
        continuity.pop(key, None)
    value['CONTINUITY'] = continuity
    await prepare_content(value, kind='video')
    assembled = assemble('video_director', value)
    digest_body = {'instruction': assembled.instruction_sha256, 'task': assembled.task_sha256,
        'attachments': [image.manifest() for image in attached], 'required_visual_artifact_ids': required}
    if documents:
        digest_body['documents'] = [document.manifest() for document in documents]
    digest = hashlib.sha256(_json(digest_body).encode()).hexdigest()
    selection_records = tuple({'reference': row.reference, 'source_ids': list(row.source_ids),
                               'allowed_reference_roles': list(row.allowed_reference_roles)} for row in selected)
    return PreparedVideoDirector(assembled, tuple(attached), digest, required, selection_records, sample_refs, board_refs,
        tuple(documents))


async def restore_video_director(*, cloud: CloudArtifacts, project_id: str, user_id: str,
                                 input_reference: dict, limits: VideoEvidenceLimits) -> PreparedVideoDirector:
    """Rehydrate exact video input while tolerating prompt-file markdown drift."""
    artifact, raw = await cloud.read(project_id=project_id, user_id=user_id,
        artifact_id=input_reference.get('artifact_id'), maximum_bytes=limits.images.max_total_bytes)
    if artifact.reference() != input_reference or artifact.role != 'manifest' or artifact.media_type != 'application/json':
        raise DirectorInputError('Video input manifest differs from its pinned cloud identity')
    record = json.loads(raw)
    if record.get('format') != 'morpheus.video_director_input/v2':
        raise DirectorInputError('Unsupported video director input release')
    task = json.loads(record['task_json'])
    prepared = await prepare_video_director(cloud=cloud, project_id=project_id, user_id=user_id, task=task,
        selections=[ImageSelection(row['reference'], tuple(row['source_ids']), tuple(row['allowed_reference_roles']))
                    for row in record['selections']], required_visual_artifact_ids=record['required_visual_artifact_ids'],
        limits=limits, observation_references=task.get('CONTINUITY', {}).get('observation_artifacts', ()),
        video_sample_references=record['video_sample_references'], board_provenance_references=record['board_provenance_references'])
    live = prepared.record()
    if live == record:
        return prepared
    stable_keys = ('format', 'prompt_release', 'task_json', 'task_sha256',
        'required_visual_artifact_ids', 'selections', 'video_sample_references',
        'board_provenance_references', 'attachments', 'document_attachments')
    if any(live.get(key) != record.get(key) for key in stable_keys):
        raise DirectorInputError('Restored video director input changed; no provider call was made')
    assembled = AssembledDirector(
        instruction=record['instruction'], task_json=record['task_json'],
        prompt_release=record['prompt_release'], instruction_sha256=record['instruction_sha256'],
        task_sha256=record['task_sha256'])
    return PreparedVideoDirector(assembled, prepared.attachments, record['input_digest'],
        prepared.required_visual_artifact_ids, prepared.selection_records,
        prepared.video_sample_references, prepared.board_provenance_references,
        prepared.documents)


def video_director_task_from_input_record(record: dict) -> dict:
    """Parse stored video task_json without re-assembling live prompt files."""
    if not isinstance(record, dict) or record.get('format') != 'morpheus.video_director_input/v2':
        raise DirectorInputError('Unsupported video director input release')
    task = json.loads(record['task_json'])
    if not isinstance(task, dict):
        raise DirectorInputError('Video director input task_json must be an object')
    return task
