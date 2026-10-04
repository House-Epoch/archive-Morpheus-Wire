"""Budgeted observations of exact generated media; acceptance is separate."""
from __future__ import annotations

import asyncio
import hashlib
import json
from dataclasses import dataclass

from pipeline.directing.media import (
    AttachedImage,
    PreparedImageDirector,
    _dimensions,
    _json,
    transport_omitted_artifact_ids,
)
from pipeline.directing.paid import PaidImageDirector
from pipeline.directing.prompts import ROOT, SPEC, AssembledDirector, DirectorInputError
from pipeline.directing.video_media import PreparedVideoDirector
from pipeline.directing.video_samples import (
    VIDEO_OBSERVER_SAMPLE_PLAN,
    VideoEvidenceLimits,
)
from pipeline.production.artifacts import CloudArtifacts
from pipeline.storyatom.contracts import contract_call

RELEASE = 'morpheus.observer/1.0.0'
STATE_RELEASE = 'morpheus.observer/2.0.0'


@dataclass(frozen=True)
class PreparedObservation(PreparedImageDirector):
    def record(self) -> dict:
        return {**super().record(), 'format': 'morpheus.observer_input/v1'}


def _observer_context_images(prepared):
    """Keep historical observer context exact; new surveys use their transport."""
    task = json.loads(prepared.assembled.task_json)
    if (task.get('CALL') or {}).get('visual_input_contract') == 'catalog-originals/v1':
        return prepared.transport_attachments()
    return prepared.attachments


def _preflight_observer_capacity(prepared: PreparedImageDirector | PreparedVideoDirector, *,
                                 limits: VideoEvidenceLimits, kind: str,
                                 additional_count: int, additional_label: str) -> None:
    limits.validate()
    images = _observer_context_images(prepared)
    reference_count = len({image.artifact.artifact_id for image in images})
    required_count = reference_count + additional_count
    if required_count > limits.images.max_images:
        raise DirectorInputError(
            f'Complete {kind} observation needs {required_count} image slots '
            f'({reference_count} exact director images plus {additional_count} {additional_label}); '
            f'the authorized observer limit is {limits.images.max_images}. '
            f'Resolve the authored {"frame" if kind == "still" else "clip"} reference requirements '
            'or authorize an executor revision '
            'with sufficient observer capacity before generation. No references were dropped.')

    # Count the same first occurrence of each exact artifact as prepare_observer.
    # An unpurchased output has unknown bytes: leave its full allowed per-image
    # capacity, rather than guessing compression or dropping original context.
    seen, reference_bytes = set(), 0
    for image in images:
        if image.artifact.artifact_id in seen:
            continue
        content = image.content
        if not isinstance(content, bytes) or not 0 < len(content) <= limits.images.max_image_bytes:
            raise DirectorInputError('Observer preflight requires exact bounded source image bytes')
        seen.add(image.artifact.artifact_id)
        reference_bytes += len(content)
    generated_headroom = additional_count * limits.images.max_image_bytes
    required_bytes = reference_bytes + generated_headroom
    if required_bytes > limits.images.max_total_bytes:
        raise DirectorInputError(
            f'Complete {kind} observation needs capacity for {required_bytes} image bytes '
            f'({reference_bytes} exact director image bytes plus {generated_headroom} bytes '
            f'for {additional_count} {additional_label}); the authorized total limit is '
            f'{limits.images.max_total_bytes} bytes. Authorize sufficient observer byte capacity '
            'before generation. Original references and full output limits were preserved.')


def preflight_still_observer_capacity(prepared: PreparedImageDirector, *, limits: VideoEvidenceLimits) -> None:
    """Leave room for a new still; prior accepted/rejected images already count once."""
    _preflight_observer_capacity(prepared, limits=limits, kind='still',
        additional_count=1, additional_label='generated frame')


def preflight_video_observer_capacity(prepared: PreparedVideoDirector, *, limits: VideoEvidenceLimits) -> None:
    """Leave room for the whole fixed sample plan beside exact director context.

    Previous clip samples already in the director's attachments count once.
    Future sample pixels cannot be assumed identical to save image slots.
    """
    limits.validate()
    sample_count = len(VIDEO_OBSERVER_SAMPLE_PLAN)
    if sample_count > limits.max_samples:
        raise DirectorInputError(
            f'Clip observation requires capacity for {sample_count} planned temporal samples; '
            f'the authorized evidence limit is {limits.max_samples}. '
            'Authorize an executor revision with sufficient sample capacity before generation. '
            'The sample plan was not reduced.')
    _preflight_observer_capacity(prepared, limits=limits, kind='clip',
        additional_count=sample_count, additional_label='planned temporal samples')


async def prepare_observer(*, cloud: CloudArtifacts, project_id: str, user_id: str,
                           director_input_reference: dict, artifact_reference: dict,
                           observation_id: str, limits: VideoEvidenceLimits,
                           observation_evidence_reference: dict | None = None,
                           selected_moment: dict | None = None) -> PreparedObservation:
    """Attach the actual take and the exact pinned directing context.

    Video is explicitly sample-scoped. Its observation cannot claim complete
    temporal/audio inspection or silently become an accepted predecessor.
    """
    limits.validate()

    async def read(reference: dict, role: str):
        artifact, raw = await cloud.read(project_id=project_id, user_id=user_id,
            artifact_id=reference.get('artifact_id'), maximum_bytes=limits.images.max_total_bytes)
        if artifact.reference() != reference or artifact.role != role or artifact.media_type != 'application/json':
            raise DirectorInputError('Observer context differs from its pinned cloud reference')
        return json.loads(raw)

    original = await read(director_input_reference, 'manifest')
    if original.get('format') not in {'morpheus.director_input/v1', 'morpheus.video_director_input/v2'}:
        raise DirectorInputError('Observer needs the exact registered director input')
    director_task = json.loads(original['task_json'])
    video = original['format'] == 'morpheus.video_director_input/v2'
    target = director_task['TARGET_CLIP' if video else 'TARGET_FRAME']
    if not video and 'intent' not in target:
        # Current frame turns select a moment before rendering. Their original
        # input has a turn ID, not an authored frame slot. Pin the actual
        # selected decision in the observer input and on cold restore.
        if (not isinstance(selected_moment, dict)
                or not isinstance(selected_moment.get('decision_id'), str)
                or not selected_moment.get('decision_id')
                or not isinstance(selected_moment.get('prompt'), str)
                or not selected_moment['prompt'].strip()
                or not isinstance(selected_moment.get('chronology_context'), dict)):
            raise DirectorInputError('Selected frame observation needs its exact durable decision')
        identity = selected_moment['decision_id']
        intent = {'frame_id': identity, 'prompt': selected_moment['prompt'],
                  'chronology_context': selected_moment['chronology_context']}
    else:
        if selected_moment is not None:
            raise DirectorInputError('Selected moment context applies only to frame turns')
        intent = target['intent']
        identity = intent['clip_id' if video else 'frame_id']
    if director_task['PROJECT'].get('project_id') != project_id:
        raise DirectorInputError('Observer context belongs to another project')
    if not isinstance(observation_id, str) or not observation_id:
        raise DirectorInputError('Scheduler must supply an observation identity')
    artifact, raw = await cloud.read(project_id=project_id, user_id=user_id,
        artifact_id=artifact_reference.get('artifact_id'),
        maximum_bytes=limits.max_video_bytes if video else limits.images.max_image_bytes)
    if artifact.reference() != artifact_reference or artifact.role != ('clip' if video else 'frame'):
        raise DirectorInputError('Observer target differs from its generated cloud take')
    selected = []
    if video:
        if not observation_evidence_reference:
            raise DirectorInputError('Video observer requires an exact temporal evidence manifest')
        evidence = await read(observation_evidence_reference, 'manifest')
        if (evidence.get('format') != 'morpheus.video_samples/v1' or evidence.get('source') != artifact_reference
                or evidence.get('clip_id') != identity or evidence.get('audio_inspected') is not False
                or not evidence.get('samples') or not evidence.get('limitations')):
            raise DirectorInputError('Video observer temporal evidence does not match its exact take')
        selected = [(row['artifact'], (identity,), (), 'video_sample') for row in evidence['samples']]
        if evidence.get('av_observation'):
            from pipeline.production.autonomous_av import validate_clip_av
            report = await validate_clip_av(cloud.client, cloud, project_id=project_id,
                user_id=user_id, run_id=director_task['PROJECT']['production_run_id'],
                source=artifact_reference, proof=evidence['av_observation'], input_reference=director_input_reference)
            from pipeline.production.board import canonical
            evidence = {**evidence, 'full_av_report': report,
                'full_av_report_canonical': canonical(report).decode()}
        modality = 'sampled_video'
    else:
        if observation_evidence_reference is not None:
            raise DirectorInputError('Still observations cannot claim video evidence')
        await asyncio.to_thread(_dimensions, raw, artifact.media_type, limits.images.max_pixels)
        evidence = {'source': artifact_reference, 'representation': 'full_media', 'audio_inspected': False}
        selected = [(artifact_reference, (identity,), (), 'frame')]
        modality = 'still'
    # Same approved images as the actual director, with the generated take
    # first. Clean sources remain cloud references in the durable input.
    omitted = (transport_omitted_artifact_ids(director_task)
        if (director_task.get('CALL') or {}).get('visual_input_contract') == 'catalog-originals/v1' else set())
    for image in original['attachments']:
        if image['artifact_id'] in omitted:
            continue
        ref = {key: image[key] for key in ('artifact_id', 'sha256', 'media_type', 'durable_uri')}
        selected.append((ref, tuple(image['source_ids']), (), None))
    attached, seen, total = [], set(), 0
    for ref, source_ids, roles, required_role in selected:
        if ref['artifact_id'] in seen:
            continue
        if len(attached) >= limits.images.max_images:
            raise DirectorInputError('Observer image count exceeded; reference context was not dropped')
        remaining = min(limits.images.max_image_bytes, limits.images.max_total_bytes-total)
        if remaining < 1:
            raise DirectorInputError('Observer image bytes exceeded; reference context was not dropped')
        image, pixels = await cloud.read(project_id=project_id, user_id=user_id,
            artifact_id=ref['artifact_id'], maximum_bytes=remaining)
        if image.reference() != ref or required_role and image.role != required_role:
            raise DirectorInputError('Observer image differs from its exact provenance')
        width, height = await asyncio.to_thread(_dimensions, pixels, image.media_type, limits.images.max_pixels)
        attached.append(AttachedImage(image, source_ids, roles, width, height, pixels))
        seen.add(image.artifact_id)
        total += len(pixels)
    schema = json.loads((ROOT/'vendors/story_atom/storyatom/contracts/handoff-v1.schema.json').read_text(encoding='utf-8'))
    from pipeline.directing.contract_version import version
    from pipeline.directing.observed_state import EVIDENCE_CONTRACT, output_schema as state_output_schema
    selected_release = (STATE_RELEASE if (version(intent) or selected_moment is not None
        or (director_task.get('CALL') or {}).get('selected_moment_video_contract')
            == 'morpheus.selected_moment_video/v1') else RELEASE)
    evidence_policy = (director_task.get('CALL') or {}).get('observer_evidence_contract')
    if evidence_policy not in {None, EVIDENCE_CONTRACT}:
        raise DirectorInputError('Unsupported observer evidence contract')
    closed_evidence = evidence_policy == EVIDENCE_CONTRACT
    allowed_evidence_ids = {image.artifact.artifact_id for image in attached} | {artifact.artifact_id}
    if selected_release == STATE_RELEASE:
        schema = state_output_schema(schema, allowed_evidence_ids if closed_evidence else None)
    elif closed_evidence:
        schema['$defs']['ObservationEvidence']['properties']['artifact_id'] = {
            **schema['$defs']['ObservationEvidence']['properties']['artifact_id'],
            'enum': sorted(allowed_evidence_ids)}
    output_schema = {'$ref': '#/$defs/ArtifactObservation', '$defs': schema['$defs']}
    instruction = (SPEC/'prompts/OBSERVER.md').read_text(encoding='utf-8')+'\n\n'+_json(output_schema)
    if closed_evidence:
        instruction += ('\nEvidence artifact IDs are a closed set: use only the exact artifact IDs in the supplied '
            'output schema. Catalog pages are inspected images; cataloged original IDs are not evidence unless '
            'their pixels are also supplied. For sampled video the source clip ID is permitted only with '
            'the existing sampled-time and ending-evidence rules. Never invent or abbreviate an ID, or copy '
            'one merely mentioned in story text. List each claim citation in the observation evidence array.')
    if selected_release == STATE_RELEASE:
        instruction += ('\nReturn observed_state as Morpheus generated-media evidence, not Story Atom authority. '
            'For stills record visible character position/orientation/gaze/expression, props, camera, lighting and continuity. '
            'For clips record only the observed ending state and cite ending evidence. Every claim cites actual supplied evidence. '
            'Use certainty uncertain and retain uncertainties when evidence is ambiguous; never turn uncertainty into fact. '
            'Use empty property maps when not observable. Preserve explicit do_not_assume for actions not established by evidence. '
            'A prior prompt does not prove an action happened. Do not claim dialogue or touching occurred without evidence. '
            'Keep blocking differences in the existing observation contract for acceptance; this state does not approve media.')
    if evidence.get('full_av_report'):
        instruction += ('\nCompare the full_av_report timestamped visual findings and audible dialogue with the authored '
            'story and selected delivery interval. Report blocking identity, story, missing dialogue, or technical '
            'violations as blocking differences. Retain minor compatible deviations and provider coverage limitations '
            'as nonblocking findings. This is indirect full-source audiovisual evidence, not direct listening by you; '
            'do not claim complete per-frame attention or remove sampled-video uncertainties.')
    task = {'CALL': {'agent_role': 'observer', 'execution_mode': director_task['CALL']['execution_mode'],
        'prompt_release': selected_release, 'context_manifest': director_task['CALL']['context_manifest']},
        'TARGET': {'intent_id': identity, 'intent': intent, 'artifact': artifact_reference,
            'observation_id': observation_id, 'modality': modality,
            **({'selected_moment': selected_moment} if selected_moment is not None else {})},
        'director_input_reference': director_input_reference,
        'observation_evidence_reference': observation_evidence_reference,
        'SOURCE_CONTEXT': director_task, 'EVIDENCE': evidence,
        'MEDIA': {'artifacts': [image.manifest() for image in attached]}}
    task_json = _json(task)
    assembled = AssembledDirector(instruction, task_json, selected_release,
        hashlib.sha256(instruction.encode()).hexdigest(), hashlib.sha256(task_json.encode()).hexdigest())
    digest = hashlib.sha256(_json({'instruction_sha256': assembled.instruction_sha256,
                                  'task_sha256': assembled.task_sha256}).encode()).hexdigest()
    return PreparedObservation(assembled, tuple(attached), digest, (artifact.artifact_id,))


async def restore_observer(*, cloud: CloudArtifacts, project_id: str, user_id: str,
                           input_reference: dict, limits: VideoEvidenceLimits) -> PreparedObservation:
    artifact, raw = await cloud.read(project_id=project_id, user_id=user_id,
        artifact_id=input_reference.get('artifact_id'), maximum_bytes=limits.images.max_total_bytes)
    if artifact.reference() != input_reference or artifact.role != 'manifest':
        raise DirectorInputError('Observer input differs from its cloud identity')
    record = json.loads(raw)
    if record.get('format') != 'morpheus.observer_input/v1':
        raise DirectorInputError('Unsupported observer input release')
    task = json.loads(record['task_json'])
    prepared = await prepare_observer(cloud=cloud, project_id=project_id, user_id=user_id,
        director_input_reference=task['director_input_reference'], artifact_reference=task['TARGET']['artifact'],
        observation_id=task['TARGET']['observation_id'], limits=limits,
        observation_evidence_reference=task['observation_evidence_reference'],
        selected_moment=task['TARGET'].get('selected_moment'))
    if prepared.record() != record:
        raise DirectorInputError('Restored observer input changed')
    return prepared


class PaidObserver(PaidImageDirector):
    request_format = 'morpheus.paid_observer/v1'
    target_suffix = ':observer'
    ready_status = 'observation_ready'

    def __init__(self, persistence, *, transport, limits: VideoEvidenceLimits, namespace='production'):
        limits.validate()
        self.video_limits = limits
        super().__init__(persistence, transport=transport, limits=limits.images, namespace=namespace)

    async def restore_input(self, *, project_id, user_id, input_reference):
        return await restore_observer(cloud=self.cloud, project_id=project_id, user_id=user_id,
            input_reference=input_reference, limits=self.video_limits)

    def normalize_provider_payload(self, envelope: dict) -> dict:
        """Accept bare ArtifactObservation or ready observer envelope with result.

        Paid execute always JSON-decodes the model text. Newer observer prompts
        emit a director-style envelope (agent_role/status/decision_summary/result);
        downstream acceptance reads observation_id/recommendation on the stored
        artifact, so the durable payload must be the inner ArtifactObservation.
        """
        if not isinstance(envelope, dict):
            raise DirectorInputError('Observer response must be a JSON object')
        if envelope.get('agent_role') == 'observer' and isinstance(envelope.get('result'), dict):
            if envelope.get('status') != 'ready':
                raise DirectorInputError('Only a ready observer envelope can produce an accepted observation')
            return envelope['result']
        if 'observation_id' in envelope:
            return envelope
        raise DirectorInputError(
            'Observer response must be an ArtifactObservation or a ready observer envelope')

    async def validate_output(self, prepared, observation: dict) -> None:
        from pipeline.directing.observed_state import validate_observation
        await validate_observation(observation, require_state=prepared.assembled.prompt_release == STATE_RELEASE)
        if prepared.assembled.prompt_release == RELEASE and 'observed_state' in observation:
            raise DirectorInputError('Legacy observation schema cannot gain new fields')
        task = json.loads(prepared.assembled.task_json)
        target = task['TARGET']
        if (observation['observation_id'] != target['observation_id'] or observation['artifact_id'] != target['artifact']['artifact_id']
                or observation['intent_id'] != target['intent_id'] or observation['modality'] != target['modality']
                or observation['context_manifest_id'] != task['CALL']['context_manifest']['context_manifest_id']):
            raise DirectorInputError('Observer result differs from its exact target/context/coverage')
        timestamps = {row['timestamp_ms'] for row in task['EVIDENCE'].get('samples', [])}
        samples = {row['artifact']['artifact_id']: row['timestamp_ms']
                   for row in task['EVIDENCE'].get('samples', []) if 'artifact' in row}
        if prepared.assembled.prompt_release == STATE_RELEASE and target['modality'] == 'sampled_video':
            ending = observation['observed_state']['ending_evidence_artifact_ids']
            last = max(samples.values(), default=None)
            allowed = {identity for identity, at in samples.items() if at == last}
            # A source-video citation is ending evidence only at the last sampled time.
            if any(row['artifact_id'] == target['artifact']['artifact_id'] and row['timestamp_ms'] == last
                   for row in observation['evidence']) and last is not None:
                allowed.add(target['artifact']['artifact_id'])
            if not set(ending) <= allowed:
                raise DirectorInputError('Ending state must cite the actual final sampled evidence')
        # The observer compares the generated take with the exact visual
        # context it received. Those original pixels are legitimate comparison
        # evidence; mentioning an artifact in prose is not evidence of seeing it.
        supplied_images = {image.artifact.artifact_id for image in prepared.attachments}
        target_id = target['artifact']['artifact_id']
        target_evidence = False
        for row in observation['evidence']:
            if row['artifact_id'] != target_id:
                if row['artifact_id'] not in supplied_images:
                    raise DirectorInputError('Observer cited media outside its supplied images')
                if row['artifact_id'] in samples:
                    if row['timestamp_ms'] not in {None, samples[row['artifact_id']]}:
                        raise DirectorInputError('Observer sample citation differs from its decoded source time')
                    target_evidence = True
                    continue
                if row['timestamp_ms'] is not None:
                    raise DirectorInputError('Observer assigned a video time to a supplied still image')
                continue
            target_evidence = True
            if target['modality'] == 'sampled_video' and row['timestamp_ms'] is not None and row['timestamp_ms'] not in timestamps:
                raise DirectorInputError('Observer cited a time absent from its actual samples')
            if target['modality'] == 'still' and row['timestamp_ms'] is not None:
                raise DirectorInputError('Observer assigned a video time to its still target')
        if not target_evidence:
            raise DirectorInputError('Observer must cite evidence from its generated target')
        if target['modality'] == 'sampled_video' and (not observation['uncertainties'] or observation['recommendation'] == 'accept'):
            raise DirectorInputError('Limited temporal evidence requires visible uncertainty and review')
