"""Hydrate exact cloud image inputs for one director call, without dispatching it.

The caller supplies a pinned task and approved reference selection. This boundary
verifies the actual bytes and builds multimodal transport; it does not approve
takes, authorize spending, select a different predecessor, or accept a decision.
The production worker must still recheck its durable revision/fence at dispatch.
"""
from __future__ import annotations

import asyncio
import base64
from dataclasses import dataclass, field
import hashlib
from io import BytesIO
import json
from typing import Sequence

from PIL import Image, UnidentifiedImageError

from pipeline.directing.prompts import AssembledDirector, DirectorInputError, assemble
from pipeline.production.artifacts import Artifact, CloudArtifacts
from pipeline.directing.contract_version import type_for, require_same_version
from pipeline.directing.observed_state import coerce_artifact_observation, validate_observation
from pipeline.storyatom.contracts import contract_call
from pipeline.directing.direction_content import content_policy, prepare_content

_IMAGE_TYPES = {'PNG': 'image/png', 'JPEG': 'image/jpeg', 'WEBP': 'image/webp'}
_REFERENCE_ROLES = {
    'identity': {'identity'}, 'state': {'state'}, 'place': {'place'}, 'look': {'look'},
    'frame': {'previous_frame', 'opening_anchor', 'closing_anchor', 'action_beat', 'montage_cut'},
    'provider_storyboard': {'storyboard'}, 'analysis_board': set(),
    'catalog_page': set(),
}


def _json(value: object) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(',', ':'), allow_nan=False)


def _sha(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


@dataclass(frozen=True)
class ImageSelection:
    reference: dict
    source_ids: tuple[str, ...]
    allowed_reference_roles: tuple[str, ...]


@dataclass(frozen=True)
class DirectorMediaLimits:
    max_images: int
    max_image_bytes: int
    max_total_bytes: int
    max_pixels: int

    def validate(self) -> None:
        if any(type(value) is not int or value < 1 for value in (
            self.max_images, self.max_image_bytes, self.max_total_bytes, self.max_pixels
        )):
            raise DirectorInputError('Explicit positive director media limits required')


@dataclass(frozen=True)
class AttachedImage:
    artifact: Artifact
    source_ids: tuple[str, ...]
    allowed_reference_roles: tuple[str, ...]
    width: int
    height: int
    content: bytes = field(repr=False)

    def manifest(self) -> dict:
        return {**self.artifact.reference(), 'source_ids': list(self.source_ids),
                'representation': ('catalog_page' if self.artifact.role == 'catalog_page' else 'full_media'),
                'annotated': self.artifact.role == 'analysis_board',
                'allowed_reference_roles': list(self.allowed_reference_roles),
                'byte_size': len(self.content), 'width': self.width, 'height': self.height}


@dataclass(frozen=True)
class AttachedDocument:
    """One immutable cloud document delivered by URL to a reasoning call."""

    artifact: Artifact
    source_ids: tuple[str, ...]
    content: bytes = field(repr=False)

    def manifest(self) -> dict:
        return {**self.artifact.reference(), 'source_ids': list(self.source_ids),
                'representation': 'catalog_document', 'byte_size': len(self.content)}


def transport_omitted_artifact_ids(task: dict) -> set[str]:
    """Originals represented in the exact director survey, not repeated pixels."""
    chronicle = task.get('BOARDS', {}).get('rolling_scene', {})
    represented = ({row['source_artifact_id'] for row in chronicle.get('accepted_panels', [])}
        - set(chronicle.get('direct_image_artifact_ids', []))) if chronicle.get('format') == 'ms.visual_chronicle/v1' else set()
    if (task.get('CALL') or {}).get('visual_input_contract') == 'catalog-originals/v1':
        for catalog in (chronicle.get('frames_catalog'), chronicle.get('reference_catalog')):
            represented.update(row['artifact_id'] for row in (catalog or {}).get('panels', []))
    return represented


@dataclass(frozen=True)
class PreparedImageDirector:
    assembled: AssembledDirector
    attachments: tuple[AttachedImage, ...]
    input_digest: str
    required_visual_artifact_ids: tuple[str, ...]
    documents: tuple[AttachedDocument, ...] = ()

    def record(self) -> dict:
        """Durable exact input; no expiring URLs or developer-local paths."""
        record = {'format': 'morpheus.director_input/v1', 'input_digest': self.input_digest,
                'prompt_release': self.assembled.prompt_release,
                'instruction': self.assembled.instruction, 'task_json': self.assembled.task_json,
                'instruction_sha256': self.assembled.instruction_sha256,
                'task_sha256': self.assembled.task_sha256,
                'required_visual_artifact_ids': list(self.required_visual_artifact_ids),
                'attachments': [image.manifest() for image in self.attachments]}
        if self.documents:
            record['document_attachments'] = [document.manifest() for document in self.documents]
        return record

    def transport_documents(self) -> tuple[AttachedDocument, ...]:
        return self.documents

    def transport_attachments(self) -> tuple[AttachedImage, ...]:
        """Attachments that messages() emits as full image_url parts.

        Visual-chronicle panels already represented on the annotated board are
        omitted here (same rule as messages). Cloud URL transport must use this
        ordered subset — not every prepared.attachments entry — or paid request
        construction fails after accepted frames accumulate.
        """
        task = json.loads(self.assembled.task_json)
        represented = transport_omitted_artifact_ids(task)
        return tuple(image for image in self.attachments
                     if image.artifact.artifact_id not in represented)

    def messages(self) -> list[dict]:
        """Chat-compatible multimodal input: labels and actual image bytes.

        Transport-only. No provider is invoked and no acceptance/inspection
        claim is fabricated. The returned payload must never be written to logs.
        """
        from pipeline.directing.director_cache import director_user_content
        task = json.loads(self.assembled.task_json)
        role = (task.get('CALL') or {}).get('agent_role')
        if role in {'image_director', 'video_director'}:
            parts = director_user_content(task)
        else:
            parts = [{'type': 'text', 'text': self.assembled.task_json}]
        for image in self.transport_attachments():
            parts.append({'type': 'text', 'text': _json({'MEDIA_ATTACHMENT': image.manifest()})})
            parts.append({'type': 'image_url', 'image_url': {
                'url': 'data:' + image.artifact.media_type + ';base64,' + base64.b64encode(image.content).decode('ascii'),
                'detail': 'high',
            }})
        return [{'role': 'system', 'content': self.assembled.instruction}, {'role': 'user', 'content': parts}]


def _dimensions(content: bytes, media_type: str, max_pixels: int) -> tuple[int, int]:
    try:
        with Image.open(BytesIO(content)) as image:
            if _IMAGE_TYPES.get(image.format) != media_type:
                raise DirectorInputError('Director image bytes do not match their declared supported MIME type')
            if getattr(image, 'n_frames', 1) != 1:
                raise DirectorInputError('Animated media requires an explicit sample mapping')
            width, height = image.size
            if width * height > max_pixels:
                raise DirectorInputError('Director image exceeds the explicit pixel limit')
            image.verify()
        # JPEG verify() alone does not decode its payload. Check the pixels too,
        # while retaining the original bytes for transport and cloud provenance.
        with Image.open(BytesIO(content)) as image:
            image.load()
        return width, height
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as exc:
        raise DirectorInputError('Director image is unreadable') from exc


async def _hydrate_catalog_page_images(cloud: CloudArtifacts, project_id: str, user_id: str,
                                       page_images: list, *, limits: DirectorMediaLimits,
                                       total: int, source_prefix: str) -> tuple[AttachedImage, ...]:
    """Load ordered catalog page JPEGs for image transport (not plate references)."""
    attached = []
    running = total
    if not isinstance(page_images, list) or not page_images:
        raise DirectorInputError('Catalog page images require an ordered non-empty list')
    seen = set()
    for index, row in enumerate(page_images, 1):
        if (not isinstance(row, dict) or row.get('page') != index
                or not isinstance(row.get('reference'), dict)):
            raise DirectorInputError('Catalog page images require ordered page/reference entries')
        reference = row['reference']
        artifact_id = reference.get('artifact_id')
        if not isinstance(artifact_id, str) or not artifact_id or artifact_id in seen:
            raise DirectorInputError('Catalog page images require unique artifact identities')
        seen.add(artifact_id)
        remaining = min(limits.max_image_bytes, limits.max_total_bytes - running)
        if remaining < 1:
            raise DirectorInputError('Catalog page images exceed the director byte limit')
        artifact, content = await cloud.read(project_id=project_id, user_id=user_id,
            artifact_id=artifact_id, maximum_bytes=remaining)
        if (artifact.reference() != reference or artifact.role != 'catalog_page'
                or artifact.media_type != 'image/jpeg' or not content.startswith(bytes([0xFF, 0xD8]))):
            raise DirectorInputError('Catalog page image differs from its exact durable JPEG')
        width, height = await asyncio.to_thread(_dimensions, content, artifact.media_type, limits.max_pixels)
        attached.append(AttachedImage(
            artifact, (f'{source_prefix}{index}',), (), width, height, content))
        running += len(content)
    return tuple(attached)


async def _attach_catalog_pdf(cloud: CloudArtifacts, project_id: str, user_id: str,
                              catalog: dict | None, *, limits: DirectorMediaLimits,
                              total: int, expected_format: str, source_prefix: str,
                              panel_id_key: str) -> tuple[tuple[AttachedDocument, ...], tuple[AttachedImage, ...]]:
    """Hydrate one tagged catalog PDF plus its page-image transport."""
    from pipeline.directing.catalog_pdf import storyboard_catalog_layout
    from pipeline.export_archives import STORYBOARD_PANELS_PER_PAGE

    if catalog is None:
        return (), ()
    panels = catalog.get('panels') if isinstance(catalog, dict) else None
    identities = [row.get(panel_id_key) or row.get('artifact_id') for row in panels or []]
    page_images = catalog.get('page_images')
    expected_pages = (len(panels) + STORYBOARD_PANELS_PER_PAGE - 1) // STORYBOARD_PANELS_PER_PAGE if panels else 0
    if (catalog.get('format') != expected_format
            or catalog.get('layout') != storyboard_catalog_layout()
            or catalog.get('panel_order') != [row.get('panel_id') for row in panels or []]
            or not panels or any(not isinstance(identity, str) or not identity for identity in identities)
            or len(identities) != len(set(identities))
            or any(row.get('artifact_reference', {}).get('artifact_id') != row.get('artifact_id')
                   or not row.get('logical_paths') for row in panels)
            or not isinstance(page_images, list) or len(page_images) != expected_pages):
        raise DirectorInputError(expected_format + ' document manifest is invalid')
    remaining = limits.max_total_bytes - total
    if remaining < 1:
        raise DirectorInputError('Selected media exceeds the director byte limit; no references were trimmed')
    reference = catalog.get('document') or {}
    artifact, content = await cloud.read(project_id=project_id, user_id=user_id,
        artifact_id=reference.get('artifact_id'), maximum_bytes=remaining)
    if (artifact.reference() != reference or artifact.role != 'pdf'
            or artifact.media_type != 'application/pdf' or not content.startswith(b'%PDF-')):
        raise DirectorInputError(expected_format + ' differs from its exact durable PDF')
    documents = (AttachedDocument(artifact, tuple(identities), content),)
    pages = await _hydrate_catalog_page_images(
        cloud, project_id, user_id, page_images, limits=limits,
        total=total + len(content), source_prefix=source_prefix)
    return documents, pages


async def _attach_frames_catalog(cloud: CloudArtifacts, project_id: str, user_id: str,
                                 rolling: dict, *, limits: DirectorMediaLimits,
                                 total: int) -> tuple[tuple[AttachedDocument, ...], tuple[AttachedImage, ...]]:
    """Hydrate the storyboard PDF and the references PDF (at most two documents)."""
    storyboard, storyboard_pages = await _attach_catalog_pdf(
        cloud, project_id, user_id, rolling.get('frames_catalog'), limits=limits, total=total,
        expected_format='ms.frames_catalog/v1', source_prefix='frames_catalog_page_',
        panel_id_key='frame_id')
    running = total + sum(len(doc.content) for doc in storyboard) + sum(len(page.content) for page in storyboard_pages)
    references, reference_pages = await _attach_catalog_pdf(
        cloud, project_id, user_id, rolling.get('reference_catalog'), limits=limits, total=running,
        expected_format='ms.reference_catalog/v1', source_prefix='reference_catalog_page_',
        panel_id_key='artifact_id')
    return storyboard + references, storyboard_pages + reference_pages


async def prepare_image_director(*, cloud: CloudArtifacts, project_id: str, user_id: str,
                                 task: dict, selections: Sequence[ImageSelection],
                                 required_visual_artifact_ids: Sequence[str],
                                 limits: DirectorMediaLimits,
                                 observation_references: Sequence[dict] = ()) -> PreparedImageDirector:
    """Resolve supplied IDs exactly. A missing prior image never falls back.

    Required visual IDs come from the scheduler's full required-reference
    closure. Manifest predecessors are always required, even if omitted there.
    Optional task media also fails visibly if selected but unavailable; this
    function never trims the selection to fit a route.
    """
    limits.validate()
    value = json.loads(_json(task))  # immutable snapshot despite asynchronous I/O
    selected = tuple(ImageSelection(dict(item.reference), tuple(item.source_ids),
                                    tuple(item.allowed_reference_roles)) for item in selections)
    observation_refs = tuple(dict(reference) for reference in observation_references)
    required_visual = tuple(required_visual_artifact_ids)
    if (any(not isinstance(identity, str) or not identity for identity in required_visual)
            or len(set(required_visual)) != len(required_visual)):
        raise DirectorInputError('Required visual identities must be explicit and unique')
    # Historical requests retain early assembly; new content freezes hydrated inputs.
    if not content_policy(value):
        assemble('image_director', value)
    if value['PROJECT'].get('project_id') != project_id:
        raise DirectorInputError('Director project does not match the authorized project')
    manifest = value['CALL']['context_manifest']
    await contract_call({'operation': 'validate', 'type': 'ContextManifest', 'value': manifest})
    if not manifest['complete'] or manifest['unresolved_required_ids']:
        raise DirectorInputError('Required director context is incomplete')
    intent = value['TARGET_FRAME'].get('intent')
    require_same_version(value['CALL'], intent)
    await contract_call({'operation': 'validate', 'type': type_for('FrameIntent', intent), 'value': intent})
    if (manifest['target_id'] != intent['frame_id']
            or value['TARGET_FRAME'].get('intent_sha256') != _sha(_json(intent).encode('utf-8'))):
        raise DirectorInputError('Director target identity/hash does not match its pinned intent')
    if manifest['look_snapshot_id'] != intent['look_snapshot_id']:
        raise DirectorInputError('Director intent and context name different look snapshots')
    chronicle = value.get('BOARDS', {}).get('rolling_scene', {})
    catalog_represented = {}
    for catalog in (chronicle.get('frames_catalog'), chronicle.get('reference_catalog')):
        for row in (catalog or {}).get('panels') or []:
            if row.get('artifact_id'):
                catalog_represented[row['artifact_id']] = row
    if chronicle.get('format') == 'ms.visual_chronicle/v1':
        require_same_version(value['CALL'], chronicle)
        reference = value['BOARDS'].get('context_reference') or {}
        artifact, raw = await cloud.read(project_id=project_id, user_id=user_id,
            artifact_id=reference.get('artifact_id'), maximum_bytes=limits.max_total_bytes)
        if artifact.reference() != reference or json.loads(raw) != chronicle:
            raise DirectorInputError('Visual Chronicle differs from its immutable cloud context')
        panels = chronicle['accepted_panels']
        sources = [row['source_artifact_id'] for row in panels]
        if (chronicle['panel_order'] != [row['frame_id'] for row in panels]
                or len(set(sources)) != len(sources)
                or any(row['status'] != 'accepted' for row in panels)
                or not set(chronicle.get('direct_image_artifact_ids') or []) <= set(sources)):
            raise DirectorInputError('Visual Chronicle requires ordered accepted lineage and deliberate direct references')
        if panels and not chronicle.get('frames_catalog'):
            raise DirectorInputError('Visual Chronicle image representation is missing')
    documents, catalog_pages = await _attach_frames_catalog(
        cloud, project_id, user_id, (value.get('BOARDS') or {}).get('rolling_scene') or {},
        limits=limits, total=0)
    document_bytes = (sum(len(document.content) for document in documents)
                      + sum(len(page.content) for page in catalog_pages))
    omitted_transport = transport_omitted_artifact_ids(value)
    transport_count = len(catalog_pages) + sum(
        item.reference.get('artifact_id') not in omitted_transport for item in selected)
    if transport_count > limits.max_images:
        raise DirectorInputError('Selected media exceeds the director image limit; no references were trimmed')
    if value['CALL'].get('director_contract_version'):
        from pipeline.directing.reference_bindings import validate_candidates
        validate_candidates(value['CALL'], selected)
    ids = [item.reference.get('artifact_id') for item in selected]
    if any(not isinstance(identity, str) or not identity for identity in ids) or len(ids) != len(set(ids)):
        raise DirectorInputError('Director attachments require unique exact artifact identities')
    required = set(required_visual) | set(manifest['prior_accepted_artifact_ids'])
    if not required.issubset(set(ids) | set(catalog_represented)):
        raise DirectorInputError('Required visual context is absent, including a prior accepted image')
    attached = []
    total = document_bytes
    for item in selected:
        remaining = min(limits.max_image_bytes, limits.max_total_bytes - total)
        if remaining < 1:
            raise DirectorInputError('Selected media exceeds the director byte limit; no references were trimmed')
        artifact, content = await cloud.read(project_id=project_id, user_id=user_id,
            artifact_id=item.reference['artifact_id'], maximum_bytes=remaining)
        if artifact.reference() != item.reference:
            raise DirectorInputError('Director artifact differs from the pinned cloud reference')
        eligible = _REFERENCE_ROLES.get(artifact.role)
        if eligible is None or not set(item.allowed_reference_roles).issubset(eligible):
            raise DirectorInputError('Director image reference roles do not match its durable artifact role')
        if (not item.source_ids or any(not isinstance(source, str) or not source for source in item.source_ids)
                or len(set(item.source_ids)) != len(item.source_ids)
                or len(set(item.allowed_reference_roles)) != len(item.allowed_reference_roles)):
            raise DirectorInputError('Director media requires exact unique source and role mappings')
        width, height = await asyncio.to_thread(_dimensions, content, artifact.media_type, limits.max_pixels)
        attached.append(AttachedImage(artifact, item.source_ids, item.allowed_reference_roles, width, height, content))
        total += len(content)
    # Catalog page images are transport for the PDF survey — not plate selections.
    page_ids = {image.artifact.artifact_id for image in catalog_pages}
    if page_ids & {image.artifact.artifact_id for image in attached}:
        raise DirectorInputError('Catalog page images collide with selected director attachments')
    attached.extend(catalog_pages)
    observations = []
    for reference in observation_refs:
        remaining = limits.max_total_bytes - total
        if remaining < 1:
            raise DirectorInputError('Director observations exceed the explicit byte limit')
        artifact, content = await cloud.read(project_id=project_id, user_id=user_id,
            artifact_id=reference.get('artifact_id'), maximum_bytes=remaining)
        if artifact.reference() != reference or artifact.role != 'observation' or artifact.media_type != 'application/json':
            raise DirectorInputError('Director observation differs from its pinned cloud reference')
        observation = coerce_artifact_observation(json.loads(content))
        await validate_observation(observation)
        observed = next((image for image in attached if image.artifact.artifact_id == observation['artifact_id']), None)
        panel = catalog_represented.get(observation['artifact_id'])
        panel_ids = tuple(panel.get('source_ids') or ([panel.get('frame_id')] if panel and panel.get('frame_id') else [])) if panel else ()
        if observed is not None:
            if (observation['modality'] != 'still'
                    or observation['intent_id'] not in observed.source_ids
                    or not any(evidence['artifact_id'] == observed.artifact.artifact_id for evidence in observation['evidence'])):
                raise DirectorInputError('Director observation does not describe its exact attached still/source')
        elif panel is not None:
            if (observation['modality'] != 'still' or observation['intent_id'] not in panel_ids
                    or not any(evidence['artifact_id'] == observation['artifact_id'] for evidence in observation['evidence'])):
                raise DirectorInputError('Director observation does not describe its catalogued still/source')
        else:
            raise DirectorInputError('Director observation does not describe its exact attached still/source')
        observations.append(observation)
        total += len(content)
    observation_ids = [observation['observation_id'] for observation in observations]
    if len(observation_ids) != len(set(observation_ids)) or set(observation_ids) != set(manifest['observation_ids']):
        raise DirectorInputError('Director observation set does not match the pinned context')
    for prior in manifest['prior_accepted_artifact_ids']:
        attached_frame = any(image.artifact.artifact_id == prior and image.artifact.role == 'frame' for image in attached)
        if not attached_frame and prior not in catalog_represented:
            raise DirectorInputError('A prior frame must resolve to its exact clean frame artifact')
        if not any(observation['artifact_id'] == prior for observation in observations):
            raise DirectorInputError('A prior accepted frame has no paired durable observation')
    value['CONTINUITY']['observations'] = observations
    value['CONTINUITY']['observation_artifacts'] = list(observation_refs)
    value['MEDIA'] = {'artifacts': [image.manifest() for image in attached]}
    if documents:
        value['MEDIA']['documents'] = [document.manifest() for document in documents]
    await prepare_content(value, kind='frame')
    assembled = assemble('image_director', value)
    digest_body = {'instruction_sha256': assembled.instruction_sha256,
                   'task_sha256': assembled.task_sha256,
                   'ordered_images': [image.manifest() for image in attached],
                   'required_visual_artifact_ids': list(required_visual),
                   'transport': 'chat-images-high/v1'}
    if documents:
        digest_body['documents'] = [document.manifest() for document in documents]
    digest = _sha(_json(digest_body).encode('utf-8'))
    return PreparedImageDirector(assembled, tuple(attached), digest, required_visual, tuple(documents))


async def restore_image_director(*, cloud: CloudArtifacts, project_id: str, user_id: str,
                                 input_reference: dict, limits: DirectorMediaLimits) -> PreparedImageDirector:
    """Rebuild exact transport from Storage, independent of an earlier worker.

    Restoration proves input identity only. It never makes a historical board
    current or grants permission to dispatch a stale/previously submitted call.

    Prompt-release markdown may change after an attempt was reserved. Re-running
    assemble() against live agent_prompts would rewrite instruction bytes and
    falsely invalidate a reserved input. When task + attachments still match,
    keep the recorded instruction / digests from Storage.
    """
    limits.validate()
    artifact, content = await cloud.read(project_id=project_id, user_id=user_id,
        artifact_id=input_reference.get('artifact_id'), maximum_bytes=limits.max_total_bytes)
    if artifact.reference() != input_reference or artifact.role != 'manifest' or artifact.media_type != 'application/json':
        raise DirectorInputError('Director input manifest differs from its pinned cloud reference')
    record = json.loads(content)
    if record.get('format') != 'morpheus.director_input/v1':
        raise DirectorInputError('Unsupported director input manifest')
    task = json.loads(record['task_json'])
    # Catalog page images are rehydrated from frames_catalog, not from selections.
    selection_rows = [row for row in record['attachments'] if row.get('representation') != 'catalog_page']
    restored = await prepare_image_director(cloud=cloud, project_id=project_id, user_id=user_id,
        task=task, selections=[ImageSelection(
            {key: row[key] for key in ('artifact_id', 'sha256', 'media_type', 'durable_uri')},
            tuple(row['source_ids']), tuple(row['allowed_reference_roles'])) for row in selection_rows],
        required_visual_artifact_ids=record['required_visual_artifact_ids'], limits=limits,
        observation_references=task['CONTINUITY']['observation_artifacts'])
    live = restored.record()
    if live == record:
        return restored
    if record.get('instruction_sha256') != _sha(str(record.get('instruction') or '').encode('utf-8')):
        raise DirectorInputError('Restored director input differs from the recorded exact input')
    # Prompt-file drift only: task and attachment identity must still match Storage.
    stable_keys = ('format', 'prompt_release', 'task_json', 'task_sha256',
                   'required_visual_artifact_ids', 'attachments', 'document_attachments')
    if any(live.get(key) != record.get(key) for key in stable_keys):
        raise DirectorInputError('Restored director input differs from the recorded exact input')
    from pipeline.directing.prompts import AssembledDirector
    assembled = AssembledDirector(
        instruction=record['instruction'],
        task_json=record['task_json'],
        prompt_release=record['prompt_release'],
        instruction_sha256=record['instruction_sha256'],
        task_sha256=record['task_sha256'],
    )
    return PreparedImageDirector(
        assembled, restored.attachments, record['input_digest'], restored.required_visual_artifact_ids,
        restored.documents)


def director_task_from_input_record(record: dict) -> dict:
    """Parse stored director input task_json without re-assembling prompts."""
    if not isinstance(record, dict) or record.get('format') != 'morpheus.director_input/v1':
        raise DirectorInputError('Unsupported director input manifest')
    task = json.loads(record['task_json'])
    if not isinstance(task, dict):
        raise DirectorInputError('Director input task_json must be an object')
    return task
