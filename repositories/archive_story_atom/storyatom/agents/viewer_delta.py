"""Lossless Viewer wire encoding; semantic strings are never rewritten.

The model authors each string once and explicit sequence edits. Decoding only
copies those strings and applies the edits in authoritative chronology order.
The canonical vw_ schema stays unchanged for every downstream reader.
"""
from __future__ import annotations

import json

FORMAT = 'viewer.delta.v1'
STATE_FIELDS = ('holds', 'withheld', 'asymmetry')
DELIVERIES = frozenset({'reveal', 'confirmation', 'escalation', 'relief', 'restatement', 'misdirection'})
HOW = frozenset({'shown', 'stated', 'implied'})
# Resource bounds protect deterministic decoding, not a claim about tokenization.
MAX_WIRE_BYTES = 1_048_576
MAX_TEXTS = 8192
MAX_TEXT_BYTES = 4096


def decode(raw: dict, events: list[str]) -> list[dict]:
    """Validate the entire compact replacement before returning any nodes."""
    if raw.get('format') == 'viewer.inline_delta.v1':
        from storyatom.agents.viewer_inline_delta import decode as decode_inline
        return decode_inline(raw, events)
    if raw.get('format') != FORMAT or set(raw) - {'format', 'text', 'nodes', 'edges'}:
        raise ValueError('Viewer requires the exact viewer.delta.v1 envelope')
    if raw.get('edges') not in (None, []):
        raise ValueError('Viewer compact output has no envelope edges')
    if len(json.dumps(raw, ensure_ascii=False, separators=(',', ':')).encode()) > MAX_WIRE_BYTES:
        raise ValueError('Viewer compact wire exceeds the decoding resource limit')
    texts, rows = raw.get('text'), raw.get('nodes')
    if (not isinstance(texts, list) or len(texts) > MAX_TEXTS or
        any(not isinstance(t, str) or not t or len(t.encode()) > MAX_TEXT_BYTES for t in texts)):
        raise ValueError('Viewer text must be a bounded list of nonempty strings')
    if len(texts) != len(set(texts)):
        raise ValueError('Viewer text repeats an identical string; reference its existing index')
    if not isinstance(rows, list) or len(rows) != len(events) or len(events) != len(set(events)):
        raise ValueError('Viewer must cover the complete chronology exactly once')
    used: set[int] = set()

    def ref(value):
        if type(value) is not int or not 0 <= value < len(texts):
            raise ValueError('Viewer text reference is not a valid zero-based index')
        used.add(value)
        return texts[value]

    state: dict[str, list[int]] = {key: [] for key in STATE_FIELDS}
    nodes = []
    for row, event in zip(rows, events):
        if not isinstance(row, dict) or set(row) - {'cid', 'delivery', 'disclosed', 'tension', *STATE_FIELDS}:
            raise ValueError('Viewer row has an unrecognized field')
        cid = 'vw_' + event.removeprefix('chr_')
        if row.get('cid') != cid or not event.startswith('chr_'):
            raise ValueError('Viewer rows must follow the exact authoritative chronology and matching vw_ ordinals')
        if not isinstance(row.get('delivery'), str) or row['delivery'] not in DELIVERIES:
            raise ValueError('Viewer delivery is not an allowed value')
        node = {'cid': cid, 'chr_id': event, 'delivery': row['delivery']}
        for key in STATE_FIELDS:
            if key in row:
                edit = row[key]
                if (not isinstance(edit, list) or len(edit) != 2 or type(edit[0]) is not int or
                    not 0 <= edit[0] <= len(state[key]) or not isinstance(edit[1], list)):
                    raise ValueError('Viewer state edit must be [retained_prefix_length, appended_text_indices]')
                for index in edit[1]:
                    ref(index)
                replacement = state[key][:edit[0]] + edit[1]
                if len(replacement) != len(set(replacement)):
                    raise ValueError('Viewer state cannot repeat a text reference')
                state[key] = replacement
            node[key] = [ref(index) for index in state[key]]
        disclosures = row.get('disclosed')
        if not isinstance(disclosures, list):
            raise ValueError('Viewer disclosed must be an explicit list')
        node['disclosed'] = []
        for disclosure in disclosures:
            if (not isinstance(disclosure, list) or len(disclosure) != 2 or
                not isinstance(disclosure[1], str) or disclosure[1] not in HOW):
                raise ValueError('Viewer disclosure must be [text_index, shown|stated|implied]')
            node['disclosed'].append({'what': ref(disclosure[0]), 'how': disclosure[1]})
        node['tension'] = ref(row.get('tension'))
        nodes.append(node)
    if used != set(range(len(texts))):
        raise ValueError('Viewer text contains unreferenced semantic content')
    return nodes


def encode(nodes: list[dict]) -> dict:
    """Offline capacity/rehearsal encoder; never used to repair an LLM response."""
    texts, indices, rows = [], {}, []
    previous = {key: [] for key in STATE_FIELDS}

    def intern(text):
        if text not in indices:
            indices[text] = len(texts)
            texts.append(text)
        return indices[text]

    for node in nodes:
        tags = node.get('tags', {})
        if not isinstance(tags, dict) or set(tags) - {'wave', 'kind', 'scope', 'authored_by'}:
            raise ValueError('Cannot discard semantic tags during capacity conversion')
        if set(node) - {'cid', 'chr_id', 'tags', 'delivery', 'disclosed', 'tension', *STATE_FIELDS}:
            raise ValueError('Cannot silently discard an authored field during capacity conversion')
        row = {'cid': node['cid'], 'delivery': node['delivery']}
        for key in STATE_FIELDS:
            ids, old = [intern(s) for s in node[key]], previous[key]
            prefix = 0
            while prefix < min(len(ids), len(old)) and ids[prefix] == old[prefix]:
                prefix += 1
            if ids != old:
                row[key] = [prefix, ids[prefix:]]
            previous[key] = ids
        row['disclosed'] = [[intern(d['what']), d['how']] for d in node['disclosed']]
        row['tension'] = intern(node['tension'])
        rows.append(row)
    result = {'format': FORMAT, 'text': texts, 'nodes': rows}
    expected = [{k: v for k, v in n.items() if k != 'tags'} for n in nodes]
    if decode(result, [n['chr_id'] for n in nodes]) != expected:
        raise ValueError('Viewer capacity conversion was not lossless')
    return result
