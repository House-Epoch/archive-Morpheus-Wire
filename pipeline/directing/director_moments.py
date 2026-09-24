"""Director-owned chronological moment selection.

Story Atom chronology is immutable context. This module deliberately does not
create omit records or authored frame slots; a Director may choose a moment,
choose a later moment, or finish before the ceiling.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Sequence


FRAME_TURN_CONTRACT = 'morpheus.frame_director_turn/v2'
LEGACY_FRAME_TURN_CONTRACT = 'morpheus.frame_director_turn/v1'
def _frame_turn_schema(complete_status: str) -> dict[str, Any]:
    return {
    'type': 'object', 'additionalProperties': False,
    'properties': {
        'agent_role': {'type': 'string', 'enum': ['image_director']},
        'status': {'type': 'string', 'enum': ['ready']},
        'result': {'anyOf': [
            {'type': 'object', 'additionalProperties': False,
             'properties': {'status': {'type': 'string', 'enum': [complete_status]}},
             'required': ['status']},
            {'type': 'object', 'additionalProperties': False, 'properties': {
                'status': {'type': 'string', 'enum': ['render_frame']},
                'chronology_context': {'type': 'object', 'minProperties': 1},
                'prompt': {'type': 'string', 'minLength': 1},
                'reference_ids': {'type': 'array', 'uniqueItems': True,
                                  'items': {'type': 'string', 'minLength': 1}},
                'model': {'type': 'string', 'minLength': 1},
            }, 'required': ['status', 'chronology_context', 'prompt', 'reference_ids', 'model']},
        ]},
    }, 'required': ['agent_role', 'status', 'result'],
    }


FRAME_TURN_SCHEMA = _frame_turn_schema('sequence_complete')
LEGACY_FRAME_TURN_SCHEMA = _frame_turn_schema('finished')


@dataclass(frozen=True)
class MomentSelection:
    status: str
    position: int | None = None
    context: dict[str, Any] | None = None


def validate_director_frame_result(value: dict[str, Any], *, frame_budget: int,
                                   selected_count: int,
                                   chronology: Sequence[dict[str, Any]] | None = None,
                                   available_reference_ids: set[str] | None = None,
                                   allowed_models: set[str] | None = None,
                                   contract: str = FRAME_TURN_CONTRACT) -> dict[str, Any]:
    """Validate the explicit Director choice boundary before paid rendering."""
    if contract not in {FRAME_TURN_CONTRACT, LEGACY_FRAME_TURN_CONTRACT}:
        raise ValueError('Unknown Frame Director turn contract')
    complete_status = ('sequence_complete' if contract == FRAME_TURN_CONTRACT else 'finished')
    if not isinstance(value, dict) or value.get('status') not in {'render_frame', complete_status}:
        raise ValueError(f'Director must return render_frame or {complete_status}')
    if value['status'] == complete_status:
        if set(value) != {'status'}:
            raise ValueError(f'{complete_status} result may contain only status')
        return {'status': complete_status}
    if set(value) != {'status', 'chronology_context', 'prompt', 'reference_ids', 'model'}:
        raise ValueError('render_frame result must contain exactly its declared fields')
    if selected_count >= frame_budget:
        raise ValueError('Director cannot render beyond the frame budget')
    context = value.get('chronology_context')
    if not isinstance(context, dict) or not context:
        raise ValueError('render_frame requires chronology_context')
    if chronology is not None and not any(context == item for item in chronology):
        raise ValueError('render_frame chronology_context must match supplied Story Atom chronology')
    prompt = value.get('prompt')
    if not isinstance(prompt, str) or not prompt.strip():
        raise ValueError('render_frame requires a prompt')
    references = value.get('reference_ids', [])
    if not isinstance(references, list) or any(not isinstance(item, str) or not item for item in references):
        raise ValueError('render_frame reference_ids must be string IDs')
    if len(references) != len(set(references)):
        raise ValueError('render_frame reference_ids must be unique and ordered')
    if available_reference_ids is not None and not set(references).issubset(available_reference_ids):
        raise ValueError('render_frame selected a reference outside the supplied visual context')
    model = value.get('model')
    if not isinstance(model, str) or not model.strip():
        raise ValueError('render_frame requires a chosen model')
    if allowed_models is not None and model not in allowed_models:
        raise ValueError('render_frame selected a model outside the configured image capabilities')
    return {'status': 'render_frame', 'chronology_context': dict(context),
            'prompt': prompt, 'reference_ids': list(references), 'model': model}


def chronology_context_from_story(*, graph: dict[str, Any], source: dict[str, Any]) -> list[dict[str, Any]]:
    """Project existing Story Atom chronology into read-only Director context.

    The projection accepts the published graph's common chronology containers
    and never emits production IDs, slots, permissions, or omission state.
    """
    candidates = (graph.get('chronology'), graph.get('events'), source.get('chronology'))
    raw = next((value for value in candidates if isinstance(value, list)), None)
    if raw is None:
        # Canonical Story Atom rehydration publishes `nodes` with machine CIDs
        # and authored values under fields (with display values under
        # rehydrated.fields). Preserve that source order; do not invent a
        # chronology from unrelated graph edges or source prose.
        raw = []
        canonical_nodes = [node for node in graph.get('nodes') or []
            if isinstance(node, dict) and str(node.get('cid') or node.get('id') or '').startswith('chr_')]
        def chronology_order(node):
            fields = node.get('fields') if isinstance(node.get('fields'), dict) else {}
            rehydrated = node.get('rehydrated') if isinstance(node.get('rehydrated'), dict) else {}
            display = rehydrated.get('fields') if isinstance(rehydrated.get('fields'), dict) else {}
            value = display.get('lane_seq', fields.get('lane_seq'))
            return (value is None, value if isinstance(value, (int, float)) else 0,
                str(node.get('cid') or node.get('id') or ''))
        canonical_nodes.sort(key=chronology_order)
        for node in canonical_nodes:
            if not isinstance(node, dict):
                continue
            cid = str(node.get('cid') or node.get('id') or '')
            if not cid.startswith('chr_'):
                continue
            fields = node.get('fields') if isinstance(node.get('fields'), dict) else {}
            rehydrated = node.get('rehydrated') if isinstance(node.get('rehydrated'), dict) else {}
            display = rehydrated.get('fields') if isinstance(rehydrated.get('fields'), dict) else {}
            row = {'chr_id': cid}
            for key in ('line', 'lane', 'grain', 'participants', 'extent', 'lane_seq'):
                value = display.get(key, fields.get(key))
                if value not in (None, '', []):
                    row[key] = value
            if 'line' in display:
                row['summary'] = display['line']
            raw.append(row)
    result: list[dict[str, Any]] = []
    for item in raw:
        if isinstance(item, str):
            result.append({'chr_id': item})
        elif isinstance(item, dict) and (item.get('chr_id') or item.get('id')):
            value = dict(item)
            value.setdefault('chr_id', value.get('id'))
            result.append(value)
    return result


def next_chronology_context(*, chronology: Sequence[dict[str, Any]], selected_positions: set[int],
                            frame_budget: int, selected_count: int) -> MomentSelection:
    """Return the next unselected chronology context or a clean finish.

    Positions are one-based and belong to the immutable chronology order. The
    Director is free to skip any number of contexts; skipped positions are not
    persisted as production state.
    """
    if frame_budget < 0 or selected_count < 0:
        raise ValueError('Moment budget and selected count must be non-negative')
    if selected_count >= frame_budget:
        return MomentSelection('finished')
    for position, value in enumerate(chronology, 1):
        if position in selected_positions:
            continue
        if not isinstance(value, dict):
            raise ValueError('Chronology context must be object-shaped')
        return MomentSelection('available', position, dict(value))
    return MomentSelection('finished')
