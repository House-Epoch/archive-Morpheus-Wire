"""Bounded compatibility projection for already-paid generated-moment replies.

The provider response remains an immutable observation. This projection may
copy only chronology IDs from the exact selected, committed frame moments and
represent an explicit first-clip no-transition answer with the schema enum.
It never supplies creative direction or an absent provider selection.
"""
from __future__ import annotations

import json
from copy import deepcopy

from pipeline.directing.prompts import SEMANTICS_RELEASES

FORMAT = 'ms.video_decision_projection/v1'
def project_paid_video_decision(prepared, response: dict) -> tuple[dict, list[str]] | None:
    if (prepared.assembled.prompt_release not in SEMANTICS_RELEASES
            or not isinstance(response, dict)):
        return None
    task = json.loads(prepared.assembled.task_json)
    intent = task.get('TARGET_CLIP', {}).get('intent') or {}
    if (intent.get('format') != 'morpheus.video_assignment/v1'
            or task.get('CALL', {}).get('selected_moment_video_contract') != 'morpheus.selected_moment_video/v1'):
        return None
    envelope = response.get('envelope')
    if not isinstance(envelope, dict) or envelope.get('status') != 'ready':
        return None
    result = envelope.get('result')
    if not isinstance(result, dict) or result.get('clip_id') != intent.get('clip_id'):
        return None
    projected = deepcopy(response)
    target = projected['envelope']['result']
    changed = []
    if intent.get('chr_ids') == [] and target.get('chr_ids') == []:
        choices = task['CALL'].get('available_video_moments')
        selected = target.get('selected_frame_ids')
        if (not isinstance(choices, list) or not isinstance(selected, list) or not selected
                or any(not isinstance(identity, str) for identity in selected)):
            return None
        if any(not isinstance(row, dict) or not isinstance(row.get('decision_id'), str)
               for row in choices):
            return None
        by_id = {row['decision_id']: row for row in choices}
        if len(by_id) != len(choices) or len(selected) != len(set(selected)):
            return None
        chronology = []
        for identity in selected:
            row = by_id.get(identity)
            context = row.get('chronology_context') if row else None
            chr_id = context.get('chr_id') if isinstance(context, dict) else None
            if not isinstance(chr_id, str) or not chr_id:
                return None
            chronology.append(chr_id)
        known = task.get('STORY_SLICE', {}).get('complete_chronology_ids') or []
        if (not isinstance(known, list) or any(not isinstance(identity, str) for identity in known)
                or not set(chronology).issubset(set(known))):
            return None
        target['chr_ids'] = list(dict.fromkeys(chronology))
        changed.append('/envelope/result/chr_ids')
    transition = target.get('transition')
    if (isinstance(transition, str) and (transition.strip().lower() == 'none'
            or transition.strip().lower().startswith('no incoming transition'))
            and target.get('previous_clip_artifact_id') is None
            and not task.get('CONTINUITY', {}).get('previous_clip_artifact_id')):
        target['transition'] = 'continue'
        changed.append('/envelope/result/transition')
    return (projected, changed) if changed else None
