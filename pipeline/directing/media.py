"""Hydrate exact cloud image inputs for one director call, without dispatching it.

The caller supplies a pinned task and approved reference pool. This boundary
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

from pipeline.directing.frame_goal import project_frame_story_goal
from pipeline.directing.prompts import (
    AssembledDirector,
    DirectorInputError,
    RELEASE,
    assemble,
)
from pipeline.production.artifacts import Artifact, CloudArtifacts
from pipeline.storyatom.contracts import contract_call

_IMAGE_TYPES = {'PNG': 'image/png', 'JPEG': 'image/jpeg', 'WEBP': 'image/webp'}
_REFERENCE_ROLES = {
    'identity': {'identity'}, 'state': {'state'}, 'place': {'place'}, 'look': {'look'},
    'frame': {'previous_frame', 'opening_anchor', 'closing_anchor', 'action_beat', 'montage_cut'},
    'provider_storyboard': {'storyboard'}, 'analysis_board': set(),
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
                'representation': 'full_media', 'annotated': self.artifact.role == 'analysis_board',
                'allowed_reference_roles': list(self.allowed_reference_roles),
                'byte_size': len(self.content), 'width': self.width, 'height': self.height}


@dataclass(frozen=True)
class PreparedImageDirector:
    assembled: AssembledDirector
    attachments: tuple[AttachedImage, ...]
    input_digest: str
    required_visual_artifact_ids: tuple[str, ...]
    source_intent: dict | None = None
    binding_ids: tuple[str, ...] = ()

    def record(self) -> dict:
        """Durable exact input; no expiring URLs or developer-local paths.

        Frame Director v2 keeps the complete legacy FrameIntent outside the
        model-visible task. That preserves exact source provenance and recovery
        without priming the director with retired base-shot/camera authorship.
        Historical releases retain their byte-compatible record shape.
        """
        record = {'format': 'morpheus.director_input/v1', 'input_digest': self.input_digest,
                'prompt_release': self.assembled.prompt_release,
                'instruction': self.assembled.instruction, 'task_json': self.assembled.task_json,
                'instruction_sha256': self.assembled.instruction_sha256,
                'task_sha256': self.assembled.task_sha256,
                'required_visual_artifact_ids': list(self.required_visual_artifact_ids),
                'attachments': [image.manifest() for image in self.attachments]}
        if self.assembled.prompt_release == RELEASE:
            if self.source_intent is None or len(self.binding_ids) != len(self.attachments):
                raise DirectorInputError('Frame Director v2 durable input is incomplete')
            record.update(
                source_intent=json.loads(_json(self.source_intent)),
                source_intent_sha256=_sha(_json(self.source_intent).encode('utf-8')),
                reference_binding_ids=list(self.binding_ids),
            )
        return record

    def messages(self) -> list[dict]:
        """Chat-compatible multimodal input: explicit binding labels + pixels.

        Transport-only. No provider is invoked and no acceptance/inspection
        claim is fabricated. The returned payload must never be written to logs.
        """
        parts = [{'type': 'text', 'text': self.assembled.task_json}]
        for index, image in enumerate(self.attachments):
            label = image.manifest()
            if self.assembled.prompt_release == RELEASE:
                label = {**label, 'binding_id': self.binding_ids[index]}
            parts.append({'type': 'text', 'text': _json({'MEDIA_ATTACHMENT': label})})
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


async def prepare_image_director(*, cloud: CloudArtifacts, project_id: str, user_id: str,
                                 task: dict, selections: Sequence[ImageSelection],
                                 required_visual_artifact_ids: Sequence[str],
                                 limits: DirectorMediaLimits,
                                 observation_references: Sequence[dict] = ()) -> PreparedImageDirector:
    """Resolve supplied visual ingredients exactly. A missing prior image never falls back.

    The runtime supplies the complete available visual pool for this call. The
    director chooses which of those ingredients reach the renderer. Preparation
    never silently trims or creatively selects on the director's behalf.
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
    if len(selected) > limits.max_images:
        raise DirectorInputError('Selected media exceeds the director image limit; no references were trimmed')

    # Validate the scheduler envelope before performing cloud reads. For v2 the
    # full source FrameIntent exists here only long enough to verify provenance;
    # it is projected to narrative-only story truth before the model sees it.
    assemble('image_director', value)
    if value['PROJECT'].get('project_id') != project_id:
        raise DirectorInputError('Director project does not match the authorized project')
    manifest = value['CALL']['context_manifest']
    await contract_call({'operation': 'validate', 'type': 'ContextManifest', 'value': manifest})
    if not manifest['complete'] or manifest['unresolved_required_ids']:
        raise DirectorInputError('Required director context is incomplete')
    intent = value['TARGET_FRAME'].get('intent')
    await contract_call({'operation': 'validate', 'type': 'FrameIntent', 'value': intent})
    intent_sha256 = _sha(_json(intent).encode('utf-8'))
    if (manifest['target_id'] != intent['frame_id']
            or value['TARGET_FRAME'].get('intent_sha256') != intent_sha256):
        raise DirectorInputError('Director target identity/hash does not match its pinned source intent')
    if manifest['look_snapshot_id'] != intent['look_snapshot_id']:
        raise DirectorInputError('Director source intent and context name different look snapshots')
    source_intent = json.loads(_json(intent))

    binding_ids = tuple(value['CALL']['reference_binding_ids'])
    if value['CALL'].get('prompt_release') == RELEASE:
        if (len(binding_ids) != len(selected)
                or any(not isinstance(binding, str) or not binding for binding in binding_ids)):
            raise DirectorInputError(
                'Frame Director v2 requires one explicit scheduler binding ID per visual ingredient'
            )

    ids = [item.reference.get('artifact_id') for item in selected]
    if any(not isinstance(identity, str) or not identity for identity in ids) or len(ids) != len(set(ids)):
        raise DirectorInputError('Director attachments require unique exact artifact identities')
    required = set(required_visual) | set(manifest['prior_accepted_artifact_ids'])
    if not required.issubset(ids):
        raise DirectorInputError('Required visual context is absent, including a prior accepted image')
    attached = []
    total = 0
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
    observations = []
    for reference in observation_refs:
        remaining = limits.max_total_bytes - total
        if remaining < 1:
            raise DirectorInputError('Director observations exceed the explicit byte limit')
        artifact, content = await cloud.read(project_id=project_id, user_id=user_id,
            artifact_id=reference.get('artifact_id'), maximum_bytes=remaining)
        if artifact.reference() != reference or artifact.role != 'observation' or artifact.media_type != 'application/json':
            raise DirectorInputError('Director observation differs from its pinned cloud reference')
        observation = json.loads(content)
        await contract_call({'operation': 'validate', 'type': 'ArtifactObservation', 'value': observation})
        observed = next((image for image in attached if image.artifact.artifact_id == observation['artifact_id']), None)
        if (observed is None or observation['modality'] != 'still'
                or observation['intent_id'] not in observed.source_ids
                or not any(evidence['artifact_id'] == observed.artifact.artifact_id for evidence in observation['evidence'])):
            raise DirectorInputError('Director observation does not describe its exact attached still/source')
        observations.append(observation)
        total += len(content)
    observation_ids = [observation['observation_id'] for observation in observations]
    if len(observation_ids) != len(set(observation_ids)) or set(observation_ids) != set(manifest['observation_ids']):
        raise DirectorInputError('Director observation set does not match the pinned context')
    for prior in manifest['prior_accepted_artifact_ids']:
        if not any(image.artifact.artifact_id == prior and image.artifact.role == 'frame' for image in attached):
            raise DirectorInputError('A prior frame must resolve to its exact clean frame artifact')
        if not any(observation['artifact_id'] == prior for observation in observations):
            raise DirectorInputError('A prior accepted frame has no paired durable observation')

    value['CONTINUITY']['observations'] = observations
    value['CONTINUITY']['observation_artifacts'] = list(observation_refs)
    current = value['CALL'].get('prompt_release') == RELEASE
    if current:
        # This is the critical no-poison boundary. The agent never sees the old
        # Wave-6 `base_shot`, `allowed_changes`, camera locks or optional
        # eligible-reference preselection. The durable record still carries the
        # exact source intent and its hash for acceptance/recovery.
        value['TARGET_FRAME']['intent'] = project_frame_story_goal(source_intent)
        value['TARGET_FRAME'].pop('pinned_references', None)
        value['MEDIA'] = {'artifacts': [
            {**image.manifest(), 'binding_id': binding_ids[index]}
            for index, image in enumerate(attached)
        ]}
    else:
        value['MEDIA'] = {'artifacts': [image.manifest() for image in attached]}

    assembled = assemble('image_director', value)
    digest = _sha(_json({'instruction_sha256': assembled.instruction_sha256,
                        'task_sha256': assembled.task_sha256,
                        'ordered_images': [image.manifest() for image in attached],
                        'required_visual_artifact_ids': list(required_visual),
                        'transport': 'chat-images-high/v1'}).encode('utf-8'))
    return PreparedImageDirector(
        assembled,
        tuple(attached),
        digest,
        required_visual,
        source_intent if current else None,
        binding_ids if current else (),
    )


async def restore_image_director(*, cloud: CloudArtifacts, project_id: str, user_id: str,
                                 input_reference: dict, limits: DirectorMediaLimits) -> PreparedImageDirector:
    """Rebuild exact transport from Storage, independent of an earlier worker.

    V2 restores the hidden canonical FrameIntent solely to revalidate provenance,
    then projects it away again before assembly. Historical releases restore
    their original task unchanged.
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
    if record.get('prompt_release') == RELEASE:
        source_intent = record.get('source_intent')
        if (not isinstance(source_intent, dict)
                or record.get('source_intent_sha256') != _sha(_json(source_intent).encode('utf-8'))
                or task['TARGET_FRAME'].get('intent_sha256') != record.get('source_intent_sha256')
                or task['TARGET_FRAME'].get('intent') != project_frame_story_goal(source_intent)
                or record.get('reference_binding_ids') != task['CALL'].get('reference_binding_ids')):
            raise DirectorInputError('Frame Director v2 hidden source provenance differs from its exact model input')
        task['TARGET_FRAME']['intent'] = source_intent
        task['TARGET_FRAME']['pinned_references'] = None
    restored = await prepare_image_director(cloud=cloud, project_id=project_id, user_id=user_id,
        task=task, selections=[ImageSelection(
            {key: row[key] for key in ('artifact_id', 'sha256', 'media_type', 'durable_uri')},
            tuple(row['source_ids']), tuple(row['allowed_reference_roles'])) for row in record['attachments']],
        required_visual_artifact_ids=record['required_visual_artifact_ids'], limits=limits,
        observation_references=json.loads(record['task_json'])['CONTINUITY']['observation_artifacts'])
    if restored.record() != record:
        raise DirectorInputError('Restored director input differs from the recorded exact input')
    return restored
