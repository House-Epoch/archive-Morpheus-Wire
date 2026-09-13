"""Explicit graph boundary; retired records are readable historical evidence."""
FORMAT = 'storyatom.graph/v2'
LEGACY_FORMAT = 'storyatom.graph/v1.5'
RETIRED_AGENTS = frozenset({'viewer_agent'})
RETIRED_PREFIXES = ('vw_',)


def capability():
    return {'format': FORMAT, 'legacy_read_formats': [LEGACY_FORMAT],
            'retired_namespaces': list(RETIRED_PREFIXES),
            'optional_derived_context': ['storyatom.audience_context/v1'],
            'derived_context_is_graph_authority': False}


def is_legacy_record(cid):
    return isinstance(cid, str) and cid.startswith(RETIRED_PREFIXES)


def canonical_projection(payload):
    """Copy a read projection without retired evidence; never mutate its source."""
    from copy import deepcopy
    value = deepcopy(payload)
    value['nodes'] = [row for row in value.get('nodes', []) if not is_legacy_record(row.get('cid'))]
    if 'edges' in value:
        value['edges'] = [edge for edge in value['edges']
            if not is_legacy_record(edge.get('from_cid')) and not is_legacy_record(edge.get('to_cid'))]
    if 'unfinished_authoring_calls' in value and isinstance(value['unfinished_authoring_calls'], list):
        calls = [call for call in value['unfinished_authoring_calls']
                 if not (isinstance(call, dict) and call.get('agent') in RETIRED_AGENTS)]
        if calls:
            value['unfinished_authoring_calls'] = calls
        else:
            value.pop('unfinished_authoring_calls')
    if isinstance(value.get('counts'), dict):
        value['counts']['nodes'] = len(value['nodes'])
        if isinstance(value['counts'].get('by_type'), dict):
            value['counts']['by_type'].pop('vw', None)
        if 'edges' in value:
            value['counts']['edges'] = len(value['edges'])
    if isinstance(value.get('unresolved'), list):
        value['unresolved'] = [cid for cid in value['unresolved'] if not is_legacy_record(cid)]
    return value
