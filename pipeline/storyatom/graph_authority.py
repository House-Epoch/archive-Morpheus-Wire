"""Consumer capability boundary and read-only retirement of historical records."""
FORMAT = 'storyatom.graph/v2'
LEGACY_FORMAT = 'storyatom.graph/v1.5'
RETIRED_AGENTS = frozenset({'viewer_agent'})
RETIRED_PREFIXES = ('vw_',)


def validate_graph_contract(value):
    marker = value.get('graph_contract', LEGACY_FORMAT)
    if marker not in (LEGACY_FORMAT, FORMAT):
        raise ValueError('Unsupported Story Atom graph authority contract')
    return marker
