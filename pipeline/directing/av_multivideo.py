"""Prospective full-video context projection. No provider or persistence authority.

The caller supplies an owned cloud archive, including actual lineage rows. This
module proves the representation change from bytes. It cannot authorize a job,
publish an archive, reserve money, accept a clip, or submit a provider request.
"""
from __future__ import annotations

import hashlib
import json
from copy import deepcopy

from pipeline.directing.av_context import COMPILED_MAX_BYTES, compiled_context
from pipeline.directing.av_media import LIMITS, inspect_full_media
from pipeline.directing.av_profiles import AVAuditError
from pipeline.directing.av_sample_pixels import reproduce_video_sample_pixels
from pipeline.directing.media import _dimensions
from pipeline.production.board import canonical, digest

FORMAT = 'ms.multivideo_av_projection/v1'
MAX_ORIGINAL_IMAGES = 32
MAX_COMBINED_MS = 45_000
REFERENCE_KEYS = ('artifact_id', 'sha256', 'media_type', 'durable_uri')
SELECTION_KEYS = {'project_id', 'user_id', 'run_id', 'clip_id', 'source_reference',
    'candidate_reference', 'director_input_reference', 'direction_reference', 'compiled_request_reference'}


def require(condition, message):
    if not condition:
        raise AVAuditError(message)


def reference(value):
    return {key: value[key] for key in REFERENCE_KEYS}


class OriginalArchive:
    """Read exact archive bytes, never a local cache or a storage write fallback."""

    def __init__(self, entries):
        self.entries = {}
        self.used = set()
        for item in entries:
            ref, raw = item['reference'], item['bytes']
            require(set(ref) == set(REFERENCE_KEYS) and isinstance(raw, bytes)
                and hashlib.sha256(raw).hexdigest() == ref['sha256'], 'Archive bytes differ from their exact reference')
            require(ref['artifact_id'] not in self.entries, 'Archive contains duplicate artifact identities')
            self.entries[ref['artifact_id']] = item

    def read(self, ref, *, role=None, mime=None, maximum=4_000_000):
        item = self.entries.get(ref['artifact_id'])
        require(item is not None and item['reference'] == ref and 0 < len(item['bytes']) <= maximum
            and (role is None or item['role'] == role) and (mime is None or ref['media_type'] == mime),
            'Required exact original archive entry is missing or exceeds its bound')
        self.used.add(ref['artifact_id'])
        return item['bytes']

    def document(self, ref, *, role='manifest', maximum=4_000_000):
        raw = self.read(ref, role=role, mime='application/json', maximum=maximum)
        try:
            value = json.loads(raw)
            require(isinstance(value, dict), 'Archived context must be a JSON object')
            canonical(value)  # Reject non-finite JSON; preserve original bytes separately.
        except (ValueError, TypeError, OverflowError) as exc:
            raise AVAuditError('Archived context is not finite JSON') from exc
        return value

    def index(self):
        require(self.used == set(self.entries), 'Unbound archive entries cannot silently enter an audit')
        return [{'reference': item['reference'], 'role': item['role'], 'byte_size': len(item['bytes'])}
            for item in self.entries.values()]


def project_archive(*, selected: dict, entries: list[dict], run: dict,
                    predecessor: dict | None = None, rejected_review: dict | None = None) -> dict:
    """Derive a finite projection from complete originals and authenticated row copies.

    Row authentication is the read-only loader's responsibility. The entire rows
    and originals remain in the archive for later fenced publication and recovery.
    No supplied sample proof is trusted: every proof is reproduced here.
    """
    require(set(selected) == SELECTION_KEYS, 'Exact prospective source selection required')
    require(run.get('project_id') == selected['project_id'] and run.get('run_id') == selected['run_id']
        and run.get('owner_user_id') == selected['user_id'], 'Original run owner and source identity differ')
    archive = OriginalArchive(entries)
    candidate = archive.document(selected['candidate_reference'])
    current_candidate_original_json = archive.read(selected['candidate_reference'], role='manifest',
        mime='application/json').decode('utf-8')
    acceptance = candidate.get('acceptance', {})
    require(candidate.get('format') == 'ms.director_review/v1' and candidate.get('stage') == 'clips'
        and candidate.get('target_id') == selected['clip_id']
        and candidate.get('artifact_reference') == selected['source_reference']
        and acceptance.get('artifact_reference') == selected['source_reference']
        and all(acceptance.get(key) == selected[value] for key, value in {
            'input_reference': 'director_input_reference', 'direction_reference': 'direction_reference',
            'request_reference': 'compiled_request_reference'}.items()), 'Current candidate lineage differs')
    director = archive.document(selected['director_input_reference'])
    require(director.get('format') == 'morpheus.video_director_input/v2', 'Exact original video director input required')
    task = json.loads(director['task_json'])
    require(task['PROJECT']['project_id'] == selected['project_id']
        and task['TARGET_CLIP']['intent']['clip_id'] == selected['clip_id'], 'Original task belongs to another clip')
    for text_key, hash_key in [('task_json', 'task_sha256'), ('instruction', 'instruction_sha256')]:
        require(hashlib.sha256(director[text_key].encode()).hexdigest() == director[hash_key],
            'Original director instruction or complete task hash differs')
    direction = archive.document(selected['direction_reference'], role='observation')
    compiled = archive.document(selected['compiled_request_reference'], maximum=COMPILED_MAX_BYTES)
    images = director['attachments']
    require(isinstance(images, list) and len(images) <= MAX_ORIGINAL_IMAGES
        and len({row['artifact_id'] for row in images}) == len(images), 'Complete original attachment index exceeds its bound')
    image_refs = [reference(item) for item in images]
    projected_compiled = compiled_context(compiled, selected['compiled_request_reference'], image_refs)
    board_provenance = [{'reference': ref, 'record': archive.document(ref)}
        for ref in director['board_provenance_references']]
    current_observation = archive.document(acceptance['observation_reference'], role='observation')
    current_samples = archive.document(acceptance['observation_evidence_reference'])
    require(current_samples.get('format') == 'morpheus.video_samples/v1'
        and current_samples.get('source') == selected['source_reference']
        and current_samples.get('clip_id') == selected['clip_id'] and current_samples.get('audio_inspected') is False,
        'Current historical sample evidence must retain its exact source and audio limitation')
    for row in current_samples['samples']:
        archive.read(row['artifact'], role='video_sample', mime='image/png', maximum=LIMITS.images.max_image_bytes)
    protected = {row['reference']['artifact_id'] for row in director.get('selections', [])}
    protected.update(director['required_visual_artifact_ids'])
    protected.update(item['artifact_id'] for item in compiled['references'])
    require(all(row['reference'] in image_refs for row in director.get('selections', [])),
        'Independently selected still is missing from the complete original attachment index')
    for item in images:
        raw = archive.read(reference(item), maximum=LIMITS.images.max_image_bytes)
        width, height = _dimensions(raw, item['media_type'], LIMITS.images.max_pixels)
        require(item.get('byte_size') == len(raw) and (item.get('width'), item.get('height')) == (width, height),
            'Original attachment dimensions or byte size differ')
    require(sum(item['byte_size'] for item in images) <= MAX_ORIGINAL_IMAGES*LIMITS.images.max_image_bytes,
        'Complete original images exceed the finite archive byte bound')

    current_raw = archive.read(selected['source_reference'], role='clip', mime='video/mp4', maximum=LIMITS.max_video_bytes)
    full, _ = inspect_full_media(current_raw)
    videos = [{'video_index': 1, 'role': 'current', 'reference': selected['source_reference'],
        'clip_id': selected['clip_id'], 'full_media_evidence': full, 'sample_proof': None}]
    continuity = task['CONTINUITY']
    sources = []
    previous_id = continuity.get('previous_clip_artifact_id')
    if previous_id is not None:
        require(predecessor is not None and predecessor.get('run_id') == selected['run_id']
            and predecessor.get('id') == acceptance.get('predecessor_take_id'), 'Exact accepted predecessor row required')
        record = predecessor['record']
        require(record.get('format') == 'morpheus.clip_acceptance/v1'
            and record['artifact']['artifact_id'] == previous_id, 'Accepted predecessor artifact differs from original continuity')
        observation = archive.document(record['observation'], role='observation')
        require(observation in continuity.get('observations', [])
            and record['observation'] in continuity.get('observation_artifacts', []),
            'Predecessor observation is not the exact original director context')
        sources.append(('accepted_predecessor', record['artifact'], predecessor['clip_id'], record['observation_evidence']))
    else:
        require(predecessor is None and acceptance.get('predecessor_take_id') is None, 'Unrequested predecessor source refused')
    rejected = continuity.get('rejected_take')
    rejected_candidate_original_json = None
    if rejected is not None:
        review = rejected_review
        require(review is not None and review.get('run_id') == selected['run_id']
            and review.get('stage') == 'clips' and review.get('target_id') == selected['clip_id']
            and review.get('decision') == 'rejected' and review.get('reviewer_user_id') == selected['user_id']
            and review.get('reason') == rejected.get('owner_review_reason') and rejected.get('accepted') is False,
            'Exact owner-rejected target review required')
        old = archive.document(review['candidate_reference'])
        rejected_candidate_original_json = archive.read(review['candidate_reference'], role='manifest',
            mime='application/json').decode('utf-8')
        require(old.get('format') == 'ms.director_review/v1' and old.get('stage') == 'clips'
            and old.get('target_id') == selected['clip_id'] and old.get('revision_stamp') == review.get('revision_stamp')
            and old.get('artifact_reference') == rejected.get('artifact'), 'Rejected candidate differs from its exact owner review')
        old_acceptance = old['acceptance']
        observation = archive.document(old_acceptance['observation_reference'], role='observation')
        require(observation == rejected.get('observation'), 'Rejected observation differs from the original task')
        sources.append(('rejected_target', rejected['artifact'], selected['clip_id'], old_acceptance['observation_evidence_reference']))
    else:
        require(rejected_review is None, 'Unrequested rejected video source refused')
    require(director['video_sample_references'] == [row[3] for row in sources],
        'Every temporal source must be the ordered exact accepted predecessor or rejected target')
    require(task.get('MEDIA', {}).get('temporal_evidence') == [archive.document(row[3]) for row in sources],
        'Complete original temporal context differs from the exhaustive authorized source set')
    sample_bindings = {}
    for role, source, clip_id, sample_reference in sources:
        require(source['sha256'] not in [item['reference']['sha256'] for item in videos],
            'Duplicate video sources have ambiguous scopes')
        sample = archive.document(sample_reference)
        require(sample.get('format') == 'morpheus.video_samples/v1' and sample.get('source') == source
            and sample.get('clip_id') == clip_id and sample.get('representation') == 'temporal_samples'
            and sample.get('sample_semantics') == 'first_decoded_frame_at_or_after_timestamp'
            and sample.get('audio_inspected') is False and bool(sample.get('limitations')),
            'Exact original temporal sample manifest required')
        require(sample in task.get('MEDIA', {}).get('temporal_evidence', []),
            'Sample manifest is absent from the complete original temporal task')
        raw = archive.read(source, role='clip', mime='video/mp4', maximum=LIMITS.max_video_bytes)
        sample_bytes = {}
        for item in sample['samples']:
            ref = item['artifact']
            require(ref in image_refs, 'Sample is absent from the complete original attachment index')
            sample_bytes[ref['artifact_id']] = archive.read(ref, role='video_sample', mime='image/png',
                maximum=LIMITS.images.max_image_bytes)
        proof = reproduce_video_sample_pixels(raw, sample['samples'], sample_bytes)
        measured = proof['full_media_evidence']['measured_media']
        require(sample['measured_media'] == {key: measured[key] for key in
            ('duration_ms', 'width', 'height', 'has_audio_stream')}, 'Original measured sample source differs from full decoding')
        index = len(videos)+1
        videos.append({'video_index': index, 'role': role, 'reference': source, 'clip_id': clip_id,
            'sample_manifest_reference': sample_reference, 'full_media_evidence': proof['full_media_evidence'],
            'sample_proof': proof})
        for binding in proof['samples']:
            identity = binding['sample_reference']['artifact_id']
            sample_bindings.setdefault(identity, []).append({'video_index': index, 'video_role': role,
                'video_reference': source, 'sample': binding})
    require(len(videos) <= 3 and sum(row['full_media_evidence']['measured_media']['duration_ms']
        for row in videos) <= MAX_COMBINED_MS, 'Complete video sources exceed the finite combined 45-second bound')
    partition, stills = [], []
    for index, item in enumerate(images, 1):
        bindings = sample_bindings.get(item['artifact_id'])
        if bindings and item['artifact_id'] not in protected:
            require(len({entry['video_index'] for entry in bindings}) == 1,
                'One sample attachment cannot silently stand for multiple source-video scopes')
            bound_video = videos[bindings[0]['video_index']-1]
            require(item.get('source_ids') == [bound_video['clip_id']] and item.get('allowed_reference_roles') == []
                and item.get('annotated') is False, 'Independent or annotated image semantics cannot become a sample-only video binding')
            partition.append({'original_image_index': index, 'original_attachment': item,
                'representation': 'verified_full_video_source', 'bindings': bindings})
        else:
            stills.append(reference(item))
            partition.append({'original_image_index': index, 'original_attachment': item,
                'representation': 'original_still', 'provider_image_index': len(stills),
                'protected_renderer_or_independent_input': item['artifact_id'] in protected})
    require(len(stills) <= 10, 'Complete remaining original stills exceed the ten-image provider bound; no images were dropped')
    result = {'format': FORMAT, 'selection': deepcopy(selected), 'source_rows': {
        'run': deepcopy(run), 'predecessor': deepcopy(predecessor), 'rejected_review': deepcopy(rejected_review),
        'current_candidate_original_json': current_candidate_original_json,
        'rejected_candidate_original_json': rejected_candidate_original_json},
        'archive_index': archive.index(), 'videos': videos, 'images': stills, 'attachment_partition': partition,
        'semantic_context': {'format': 'ms.multivideo_av_semantic_context/v1',
            'director_input_reference': selected['director_input_reference'], 'director_input': director,
            'direction_reference': selected['direction_reference'], 'direction': direction,
            'compiled_request_reference': selected['compiled_request_reference'], 'compiled_request': projected_compiled,
            'candidate_reference': selected['candidate_reference'], 'candidate': candidate,
            'board_provenance': board_provenance, 'current_historical_observation': current_observation,
            'current_historical_sample_evidence': current_samples},
        'requested_video_fps': 24, 'maximum_combined_duration_ms': MAX_COMBINED_MS,
        'automatic_acceptance': False, 'provider_frame_coverage_verified': False,
        'provider_preprocessing_equivalence_verified': False,
        'independent_audio_scope': {'video_index': 1, 'source_reference': selected['source_reference']},
        'limitations': ['Original sample PNG bytes remain archived; verified full-video sources replace only their provider representation.',
            'Local pixel equality does not establish identical provider preprocessing, attention, or per-frame inspection.',
            'Historical sampled observations remain audio_inspected:false. Whisper audits the current video only.']}
    result['projection_digest'] = digest(result)
    return result
