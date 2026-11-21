"""Bounded, nonsemantic feedback for a known-invalid compact Viewer response."""
import json


def replacement_diagnostic(store, sequence):
    if sequence is None:
        return ''
    row = store._conn.execute('''SELECT old.sequence,old.response_text FROM authoring_calls old
        JOIN authoring_calls current ON current.project=old.project
        WHERE current.sequence=? AND current.agent='viewer_agent'
        AND old.agent=current.agent AND old.scope=current.scope AND old.target=current.target
        AND old.receipt_hash=current.receipt_hash AND old.source_revision=current.source_revision
        AND old.sequence<current.sequence AND old.status IN ('incomplete','unparsed')
        ORDER BY old.sequence DESC LIMIT 1''', (sequence,)).fetchone()
    if row is None:
        return ''
    try:
        raw = json.loads(row['response_text'])
    except (ValueError, TypeError):
        return ''
    if not isinstance(raw, dict) or raw.get('format') != 'viewer.delta.v1':
        return ''
    texts, nodes = raw.get('text'), raw.get('nodes')
    if not isinstance(texts, list) or not isinstance(nodes, list):
        return ''
    refs = []
    for node in nodes:
        if not isinstance(node, dict):
            continue
        for key in ('holds', 'withheld', 'asymmetry'):
            edit = node.get(key)
            if isinstance(edit, list) and len(edit) == 2 and isinstance(edit[1], list):
                refs.extend(edit[1])
        disclosed = node.get('disclosed')
        if isinstance(disclosed, list):
            refs.extend(item[0] for item in disclosed if isinstance(item, list) and len(item) == 2)
        refs.append(node.get('tension'))
    invalid = sum(type(index) is not int or not 0 <= index < len(texts) for index in refs)
    if not invalid:
        return ''
    return (f'\n\n# VIEWER REPLACEMENT CONTRACT DIAGNOSTIC\n'
        f'The prior matching paid response (sequence {row["sequence"]}) declared {len(texts)} text entries '
        f'but used {invalid} invalid text references across {len(nodes)} event rows. '
        'Return one complete replacement for the authoritative event set above. '
        'A text index addresses the text array; it is NOT an event ordinal. Every reference must be '
        'an integer satisfying 0 <= index < len(text). Reuse an existing index when that exact '
        'authored string applies again; do not increment indices mechanically with each event. '
        'Author any additional required strings explicitly in text. Check every state append, '
        'disclosure, and tension reference against the final table. Do not continue the invalid response, '
        'invent missing text by index arithmetic, or replace distinct semantic fields with a repeated filler.\n')
