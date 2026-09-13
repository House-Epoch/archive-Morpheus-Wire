"""Viewer state edits with literal semantic strings, never model-authored indices."""
from __future__ import annotations

import json

from storyatom.agents.viewer_delta import MAX_TEXT_BYTES, MAX_WIRE_BYTES, STATE_FIELDS

FORMAT = 'viewer.inline_delta.v1'


def decode(raw: dict, events: list[str]) -> list[dict]:
    from storyatom.agents.viewer_delta import FORMAT as INDEXED_FORMAT, decode as decode_indexed

    if raw.get('format') != FORMAT or set(raw) - {'format', 'nodes', 'edges'}:
        raise ValueError('Viewer requires the exact viewer.inline_delta.v1 envelope')
    if len(json.dumps(raw, ensure_ascii=False, separators=(',', ':')).encode()) > MAX_WIRE_BYTES:
        raise ValueError('Viewer compact wire exceeds the decoding resource limit')
    rows = raw.get('nodes')
    if not isinstance(rows, list):
        raise ValueError('Viewer nodes must be a list')
    texts, indices, converted = [], {}, []

    def intern(value):
        if not isinstance(value, str) or not value or len(value.encode()) > MAX_TEXT_BYTES:
            raise ValueError('Viewer semantic text must be a bounded nonempty string, not a text index')
        if value not in indices:
            indices[value] = len(texts)
            texts.append(value)
        return indices[value]

    for row in rows:
        if not isinstance(row, dict):
            raise ValueError('Viewer row must be an object')
        item = dict(row)
        for field in STATE_FIELDS:
            if field in item:
                edit = item[field]
                if not isinstance(edit, list) or len(edit) != 2 or not isinstance(edit[1], list):
                    raise ValueError('Viewer state edit must be [retained_prefix_length, appended_strings]')
                item[field] = [edit[0], [intern(value) for value in edit[1]]]
        disclosures = item.get('disclosed')
        if not isinstance(disclosures, list) or any(not isinstance(d, list) or len(d) != 2 for d in disclosures):
            raise ValueError('Viewer disclosed must be a list of [authored_string, how]')
        item['disclosed'] = [[intern(value), how] for value, how in disclosures]
        item['tension'] = intern(item.get('tension'))
        converted.append(item)
    # This mechanical adapter preserves every string and edit and applies the
    # same canonical validation as historical indexed responses. No graph write
    # occurs until all rows have decoded successfully.
    return decode_indexed({'format': INDEXED_FORMAT, 'text': texts, 'nodes': converted,
                           'edges': raw.get('edges')}, events)


def encode(nodes: list[dict]) -> dict:
    """Offline lossless capacity measurement; never a response repair."""
    from storyatom.agents.viewer_delta import encode as encode_indexed

    indexed = encode_indexed(nodes)
    texts, rows = indexed['text'], []
    for source in indexed['nodes']:
        row = dict(source)
        for field in STATE_FIELDS:
            if field in row:
                keep, append = row[field]
                row[field] = [keep, [texts[index] for index in append]]
        row['disclosed'] = [[texts[index], how] for index, how in row['disclosed']]
        row['tension'] = texts[row['tension']]
        rows.append(row)
    result = {'format': FORMAT, 'nodes': rows}
    expected = [{key: value for key, value in node.items() if key != 'tags'} for node in nodes]
    if decode(result, [node['chr_id'] for node in nodes]) != expected:
        raise ValueError('Viewer inline capacity conversion was not lossless')
    return result
