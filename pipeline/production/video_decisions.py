"""Fenced clip decisions bound to the generated Director moment sequence."""
from __future__ import annotations

import json
from uuid import UUID

from pipeline.production.budget import ProductionBudget
from pipeline.production.board import canonical, digest
from pipeline.directing.media import ImageSelection, _dimensions
from pipeline.directing.prompts import DirectorInputError

MOMENT_STORYBOARD_FORMAT = 'morpheus.visual_board/v1'
MOMENT_REFERENCE_ROLES = ('previous_frame', 'opening_anchor', 'closing_anchor', 'action_beat', 'montage_cut')


def moment_reference_candidates(available: list[dict]) -> list[dict]:
    """Issue V2 identities for exact moments whose pixels may be rehydrated later."""
    result = []
    for row in available:
        reference = row.get('artifact_reference') if isinstance(row, dict) else None
        decision_id = row.get('decision_id') if isinstance(row, dict) else None
        if (not isinstance(decision_id, str) or not decision_id
                or not isinstance(reference, dict) or not isinstance(reference.get('artifact_id'), str)):
            raise VideoDecisionError('Reference candidates require exact selected-moment identities')
        result.append({'binding_id': 'ref_' + str(len(result) + 1),
            'artifact_id': reference['artifact_id'], 'allowed_roles': list(MOMENT_REFERENCE_ROLES),
            'source_ids': [decision_id]})
    return result


class VideoDecisionError(DirectorInputError):
    pass


async def build_moment_storyboard(runtime, moments: list[dict]) -> tuple[ImageSelection, dict]:
    """Persist a bounded, labelled visual index of every selected moment."""
    import asyncio
    import math
    from pipeline.production.visual_board import _render

    if not moments:
        raise VideoDecisionError('Video storyboard requires generated selected moments')
    board = runtime.board
    limit = board.limits
    columns = min(6, len(moments))
    cell_width, cell_height = 256, 144
    height = math.ceil(len(moments) / columns) * (cell_height + 24)
    if columns * cell_width * height > limit.max_pixels:
        cell_width, cell_height = 160, 90
        height = math.ceil(len(moments) / columns) * (cell_height + 24)
    if columns * cell_width * height > limit.max_pixels:
        raise DirectorInputError('Complete selected-moment storyboard exceeds the configured pixel budget')
    sources, labels, cells, total = [], [], [], 0
    for moment in moments:
        reference = moment['artifact_reference']
        remaining = min(limit.max_image_bytes, limit.max_total_bytes - total)
        if remaining < 1:
            raise DirectorInputError('Complete selected-moment storyboard exceeds the configured source-byte budget')
        artifact, raw = await board.cloud.read(project_id=runtime.identity['project_id'],
            user_id=runtime.identity['user_id'], artifact_id=reference['artifact_id'], maximum_bytes=remaining)
        if artifact.reference() != reference or artifact.role != 'frame':
            raise DirectorInputError('Selected-moment storyboard source differs from its durable generated frame')
        await asyncio.to_thread(_dimensions, raw, artifact.media_type, limit.max_pixels)
        total += len(raw)
        sources.append(raw)
        label = 'M' + str(moment['position']).zfill(4)
        labels.append(label)
        cells.append({'cell_id': 'moment_' + str(moment['position']), 'label': label,
            'frame_id': moment['decision_id'],
            'generated_media_id': moment['generated_media_id'], 'source_artifact_id': reference['artifact_id'],
            'source_sha256': reference['sha256'], 'chronology_context': moment['chronology_context']})
    raw, boxes = await asyncio.to_thread(_render, sources, labels, columns=columns,
        cell_width=cell_width, cell_height=cell_height, annotate=True)
    if len(raw) > limit.max_image_bytes:
        raise DirectorInputError('Complete selected-moment storyboard exceeds the configured output-byte budget')
    image = await board.cloud.put(project_id=runtime.identity['project_id'], user_id=runtime.identity['user_id'],
        content=raw, media_type='image/png', role='provider_storyboard')
    for cell, box in zip(cells, boxes, strict=True):
        cell['bbox'] = box
    board_manifest = {**image.reference(), 'branch_id': runtime.context['revision_stamp']['branch_id'],
        'board_revision': runtime.context['revision_stamp']['board_revision'], 'purpose': 'video_moment_selection',
        'annotation_mode': 'minimal_labels', 'reading_order': [row['cell_id'] for row in cells], 'cells': cells}
    provenance = {'format': MOMENT_STORYBOARD_FORMAT, 'run_id': runtime.context['run_id'],
        'revision_stamp': runtime.context['revision_stamp'], 'moment_authority': 'morpheus.director_moments/v1',
        'moments': [{'decision_id': row['decision_id'], 'moment_id': row['moment_id'],
            'generated_media_id': row['generated_media_id'], 'artifact_reference': row['artifact_reference']}
            for row in moments], 'board': board_manifest, 'renderer': 'pillow-contain-png/v1',
        'geometry': {'columns': columns, 'cell_width': cell_width, 'cell_height': cell_height}}
    record = await board.cloud.put(project_id=runtime.identity['project_id'], user_id=runtime.identity['user_id'],
        content=canonical(provenance), media_type='application/json', role='manifest')
    return ImageSelection({key: board_manifest[key] for key in (
        'artifact_id', 'sha256', 'media_type', 'durable_uri')}, tuple(labels), ('storyboard',)), record.reference()


def available_moments(snapshot: dict) -> list[dict]:
    """Return only fully committed moments and their exact generated artifacts."""
    moments = snapshot.get('moments')
    if not snapshot.get('finished') or not isinstance(moments, list):
        raise VideoDecisionError('Video direction requires a finished Frame Director sequence')
    result = []
    for row in moments:
        generated_id = row.get('generated_media_id')
        generated = row.get('generated_media')
        decision = row.get('decision_reference') or {}
        record = generated.get('record') if isinstance(generated, dict) else None
        artifact = record.get('artifact') if isinstance(record, dict) else None
        if (not generated_id or not isinstance(generated, dict) or generated.get('id') != generated_id
                or not isinstance(decision.get('decision_id'), str)
                or not isinstance(artifact, dict) or not artifact.get('artifact_id')
                or not artifact.get('sha256')):
            raise VideoDecisionError('Every available video frame must be an exact committed selected moment')
        result.append({'moment_id': row['id'], 'position': row['position'],
            'decision_id': decision['decision_id'], 'generated_media_id': generated_id,
            'artifact_reference': artifact, 'chronology_context': row.get('chronology_context') or {}})
    return result


def validate_selected_moments(selected: list, available: list[dict]) -> list[dict]:
    """Validate an ordered Video Director selection against the exact snapshot."""
    if not isinstance(selected, list) or not selected:
        raise VideoDecisionError('Video direction must select at least one generated moment')
    by_decision = {row['decision_id']: row for row in available}
    identities = [row.get('decision_id') if isinstance(row, dict) else None for row in selected]
    if (any(not isinstance(value, str) or value not in by_decision for value in identities)
            or len(identities) != len(set(identities))):
        raise VideoDecisionError('Video direction selected an unknown or repeated Morpheus moment')
    result = []
    for value, row in zip(identities, selected, strict=True):
        source = by_decision[value]
        reference = row.get('artifact_reference')
        if reference != source['artifact_reference']:
            raise VideoDecisionError('Video direction artifact differs from its selected generated moment')
        role = row.get('role')
        if role not in {'opening_anchor', 'closing_anchor', 'action_beat', 'montage_cut', 'context'}:
            raise VideoDecisionError('Video direction selected an unsupported moment role')
        result.append({'moment_id': source['moment_id'], 'decision_id': value,
            'generated_media_id': source['generated_media_id'],
            'artifact_reference': source['artifact_reference'], 'role': role})
    opening = [index for index, row in enumerate(result) if row['role'] == 'opening_anchor']
    closing = [index for index, row in enumerate(result) if row['role'] == 'closing_anchor']
    positions = [next(item['position'] for item in available if item['decision_id'] == row['decision_id'])
        for row in result]
    if positions != sorted(set(positions)):
        raise VideoDecisionError('Selected clip references must preserve the selected-moment chronology order')
    if len(opening) > 1 or opening and opening[0] != 0:
        raise VideoDecisionError('An opening anchor must be first and may appear only once')
    if len(closing) > 1 or closing and closing[0] != len(result)-1:
        raise VideoDecisionError('A closing anchor must be the final selected moment')
    return result


class ProductionVideoDecisions:
    """Supabase authority for per-clip selected-moment decisions."""

    def __init__(self, persistence):
        self.client = persistence

    async def snapshot(self, *, project_id: str, user_id: str, run_id: str) -> dict:
        value = await self.client.rpc('morpheuswire_director_video_decision_snapshot', {
            **ProductionBudget._ids(run_id, user_id)})
        if value.get('project_id') != project_id or value.get('run_id') != run_id:
            raise VideoDecisionError('Video decision state does not belong to the requested run')
        return value

    async def append(self, *, project_id: str, user_id: str, run_id: str, clip_id: str,
                     position: int, intent_sha256: str, decision_id: str,
                     turn_attempt_id: str, input_reference: dict, decision_reference: dict,
                     selected_moments: list, revision_stamp: dict, job_id: str,
                     fence_token: str, fence_version: int) -> dict:
        if type(position) is not int or position < 1 or not clip_id:
            raise VideoDecisionError('Video decision requires an exact authored clip position')
        if not isinstance(intent_sha256, str) or len(intent_sha256) != 64:
            raise VideoDecisionError('Video decision requires the exact authored clip digest')
        if not isinstance(input_reference, dict) or not isinstance(decision_reference, dict):
            raise VideoDecisionError('Video decision requires exact durable input and response references')
        return await self.client.rpc('morpheuswire_append_director_video_decision', {
            **ProductionBudget._ids(run_id, user_id), 'p_clip_id': clip_id,
            'p_position': position, 'p_intent_sha256': intent_sha256,
            'p_decision_id': str(UUID(decision_id)), 'p_turn_attempt_id': str(UUID(turn_attempt_id)),
            'p_input_reference': json.loads(canonical(input_reference)),
            'p_decision_reference': json.loads(canonical(decision_reference)),
            'p_selected_moments': json.loads(canonical(selected_moments)),
            'p_revision_stamp': json.loads(canonical(revision_stamp)),
            'p_job_id': str(UUID(job_id)), 'p_fence_token': str(UUID(fence_token)),
            'p_fence_version': fence_version})
