"""Morpheus-owned, read-only projection of canonical Story Atom source data."""
from __future__ import annotations

from typing import Any


def project_video_story_context(*, graph: dict[str, Any], source: dict[str, Any],
                                intent: dict[str, Any], context_manifest_id: str,
                                revision: dict[str, Any], source_reference: dict[str, Any],
                                graph_reference: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    """Expose source facts and exact utterances without Story Atom context RPCs.

    This copies authored graph values; it does not infer a clip lane, alter
    chronology, or grant authority over generated media.
    """
    from pipeline.directing.director_moments import chronology_context_from_story

    chronology = chronology_context_from_story(graph=graph, source=source)
    authored_sources = []
    utterances = []
    by_id = {}
    for node in graph.get('nodes') or []:
        if not isinstance(node, dict):
            continue
        object_id = str(node.get('cid') or node.get('id') or '')
        if not object_id:
            continue
        fields = node.get('fields') if isinstance(node.get('fields'), dict) else {}
        rehydrated = node.get('rehydrated') if isinstance(node.get('rehydrated'), dict) else {}
        display = rehydrated.get('fields') if isinstance(rehydrated.get('fields'), dict) else {}
        fields = dict(fields)
        # Keep raw authored fields authoritative. Rehydrated display values fill
        # only fields absent from the canonical source node.
        for key, value in display.items():
            fields.setdefault(key, value)
        body = node.get('body')
        if not isinstance(body, str):
            body = rehydrated.get('body') if isinstance(rehydrated.get('body'), str) else ''
        row = {'object_id': object_id, 'scope': node.get('scope'),
            'authored_by': node.get('authored_by'), 'wave': node.get('wave'),
            'fields': fields, 'body': body,
            'locked': list(node.get('locked') or []),
            'stale': bool(node.get('stale')), 'stale_reason': node.get('stale_reason') or ''}
        authored_sources.append(row)
        by_id[object_id] = row
        if object_id.startswith(('dlg_', 'dlgx_', 'spk_')):
            text = fields.get('line', fields.get('text'))
            speaker = fields.get('speaker_id', fields.get('speaker'))
            if isinstance(text, str) and text and isinstance(speaker, str) and speaker:
                utterances.append({'utterance_id': object_id, 'text': text,
                    'speaker_id': speaker, 'source_extent': fields.get('extent'),
                    'authored_by': row['authored_by']})

    required_ids = set(intent.get('chr_ids') or [])
    required_ids.update(row.get('utterance_id') for row in intent.get('base_design', {}).get('dialogue_timing', []))
    required_ids.update(intent.get('offscreen_entity_ids') or [])
    required_ids.update(lock.get('source_id') for lock in intent.get('locks', []) if isinstance(lock, dict))
    required_ids.discard(None)
    target_sources = [by_id[identity] for identity in sorted(required_ids) if identity in by_id]
    edges = [edge for edge in graph.get('edges') or []
        if isinstance(edge, dict) and edge.get('from_cid') in required_ids]
    ids = [row.get('chr_id') for row in chronology]
    slice_value = {
        'format': 'morpheus.read_only_story_context/v1',
        'scope': intent.get('scene_id'),
        'source_reference': source_reference,
        'source_sha256': source.get('source_sha256'),
        'source_text': source.get('text'),
        'source_grid': source.get('grid'),
        'graph_reference': graph_reference,
        'authored_sources': target_sources,
        'utterances': utterances,
        'authored_edges': edges,
        'complete_chronology_ids': ids,
        'required_ids': sorted(required_ids),
        'chronology_context': chronology,
        'target_chr_ids': list(intent.get('chr_ids') or []),
        'target_slice': {'chr_ids': list(intent.get('chr_ids') or []),
            'narrative_purpose': intent.get('narrative_purpose')},
    }
    manifest = {'complete': True, 'unresolved_required_ids': [],
        'context_manifest_id': context_manifest_id,
        'target_id': intent['clip_id'], 'look_snapshot_id': intent['look_snapshot_id'],
        'revision': revision}
    return manifest, slice_value
