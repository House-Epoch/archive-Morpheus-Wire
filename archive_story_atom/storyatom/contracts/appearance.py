"""Resolve exact authored appearances at declared instants, without guessing.

The Director declares visibility, timing and before/after each authored trigger.
Story Atom supplies identity, lane and surface truth. No scene or display-name
lookup participates. Returned state IDs are requirements, not attached pixels.
"""
from . import require
from storyatom.package.projected_store import ProjectedStore


def _active_transition_states(states, triggers, trigger_sides):
    """Resolve a cut through each authored, unambiguous transition chain.

    A -> B -> C means B is active only between the two changes. Selecting an
    endpoint independently for every trigger would incorrectly require both A
    and B before the chain, and both B and C after it. From/to links establish
    order without inventing timestamps or relying on lexical trigger IDs.

    Disconnected condition chains stay independent. Branches, merges, repeated
    edges and cycles need explicit occurrence ordering outside this contract;
    never pick one interpretation by dictionary or node order.
    """
    outgoing, incoming, endpoints = {}, {}, set()
    for trigger_id, (before, after) in triggers.items():
        require(trigger_sides[trigger_id] in ('before', 'after'),
                'APPEARANCE_INSTANT_REQUIRED', '/trigger_sides', 'before or after required')
        require(before not in outgoing and after not in incoming,
                'APPEARANCE_INPUT_REQUIRED', '/triggers',
                'branching, merging or repeated state transitions need explicit occurrence ordering')
        outgoing[before] = (trigger_id, after)
        incoming[after] = before
        endpoints.update((before, after))

    active = set(states) - endpoints
    visited = set()
    for root in sorted(endpoints - set(incoming)):
        current = chosen = root
        before_seen = False
        while current in outgoing:
            trigger_id, after = outgoing[current]
            require(trigger_id not in visited, 'APPEARANCE_INPUT_REQUIRED', '/triggers',
                    'cyclic state transitions need explicit occurrence ordering')
            visited.add(trigger_id)
            side = trigger_sides[trigger_id]
            if side == 'after':
                require(not before_seen, 'APPEARANCE_INSTANT_REQUIRED', '/trigger_sides',
                        'a later transition cannot have happened before an earlier transition')
                chosen = after
            else:
                before_seen = True
            current = after
        active.add(chosen)
    require(len(visited) == len(triggers), 'APPEARANCE_INPUT_REQUIRED', '/triggers',
            'cyclic state transitions need explicit occurrence ordering')
    return active


def resolve_appearances(*, projected_graph, scope, duration_ms, appearances):
    require(type(duration_ms) is int and duration_ms > 0, 'INVALID_INTERVAL', '/duration_ms', 'positive duration required')
    require(isinstance(appearances, list), 'INVALID_APPEARANCE', '/appearances', 'explicit appearances required')
    require(isinstance(scope, str) and bool(scope), 'INVALID_SCOPE', '/scope', 'explicit scope required')
    require(isinstance(projected_graph, dict) and isinstance(projected_graph.get('nodes'), list)
            and isinstance(projected_graph.get('edges', []), list),
            'INVALID_GRAPH', '/graph', 'complete graph projection required')
    identities = [(row.get('cid'), row.get('scope')) for row in projected_graph['nodes'] if isinstance(row, dict)]
    require(len(identities) == len(projected_graph['nodes']) and len(identities) == len(set(identities)),
            'INVALID_GRAPH', '/graph/nodes', 'duplicate or malformed graph identities')
    store = ProjectedStore(projected_graph)
    require(not store.unfinished_authoring_calls(scope=scope), 'AUTHORING_INCOMPLETE', '/graph', 'complete semantic handoff required')

    def node(cid, prefix):
        require(isinstance(cid, str) and cid.startswith(prefix), 'INVALID_IDENTITY', '/appearances', 'exact canonical identity required')
        value = store.node(cid, scope=scope)
        require(value is not None and value.cid == cid and not value.stale,
                'APPEARANCE_INPUT_REQUIRED', '/graph', 'missing, stale or historical alias identity')
        return value

    def applies(value, event, lane, cast, age):
        fields = value.fields
        return (value.scope in (None, scope)
                and fields.get('cast_id') == cast and fields.get('age_id') == age
                and fields.get('lane') == lane and isinstance(fields.get('applies'), list)
                and event in fields['applies'])

    result, required_states = [], []
    resolved_intervals = {}
    keys = {'cast_id', 'age_id', 'chr_id', 'lane_id', 'start_ms', 'end_ms', 'visible', 'trigger_sides'}
    for appearance in appearances:
        require(isinstance(appearance, dict) and set(appearance) == keys,
                'INVALID_APPEARANCE', '/appearances', 'complete explicit appearance required')
        cast, age, event, lane = (appearance[k] for k in ('cast_id', 'age_id', 'chr_id', 'lane_id'))
        cast_node, age_node = node(cast, 'cast_'), node(age, 'age_')
        event_node = node(event, 'chr_')
        node(lane, 'lane_')
        require(event_node.fields.get('lane') == lane, 'APPEARANCE_LANE_MISMATCH', '/lane_id', 'event must belong to lane')
        # ages[] is canonical ownership; older explicit belongs_to edges may
        # establish it too. An age need not duplicate cast_id in its fields.
        edges = projected_graph.get('edges', [])
        owners = {c.cid for c in store.nodes(prefix='cast_') if c.scope in (None, scope)
                  and isinstance(c.fields.get('ages'), list) and age in c.fields['ages']}
        owners.update(edge['to_cid'] for edge in edges if isinstance(edge, dict)
                      and edge.get('from_cid') == age and isinstance(edge.get('to_cid'), str)
                      and edge['to_cid'].startswith('cast_') and edge.get('type') == 'belongs_to')
        require(owners == {cast}, 'APPEARANCE_AGE_MISMATCH', '/age_id', 'age must belong to exactly this cast')
        require(age_node.fields.get('cast_id', cast) == cast, 'APPEARANCE_AGE_MISMATCH', '/age_id', 'contradictory ownership')
        start, end = appearance['start_ms'], appearance['end_ms']
        require(type(start) is int and type(end) is int and 0 <= start < end <= duration_ms,
                'INVALID_INTERVAL', '/appearances', 'interval must lie inside clip')
        require(type(appearance['visible']) is bool and isinstance(appearance['trigger_sides'], dict),
                'INVALID_APPEARANCE', '/appearances', 'explicit visibility and trigger sides required')
        row = {k: v for k, v in appearance.items() if k != 'trigger_sides'}
        if not appearance['visible']:
            require(not appearance['trigger_sides'], 'INVALID_APPEARANCE', '/trigger_sides', 'voice-only has no visual instant')
            result.append({**row, 'base_state_id': None, 'condition_state_ids': []})
            continue
        state_rows = [s for s in store.nodes(prefix='state_')
                      if not s.cid.startswith('state_trigger_') and applies(s, event, lane, cast, age)]
        states = {s.cid: s for s in state_rows}
        require(len(states) == len(state_rows), 'APPEARANCE_INPUT_REQUIRED', '/states', 'ambiguous scoped state identity')
        require(all(not s.stale for s in states.values()), 'APPEARANCE_INPUT_REQUIRED', '/states', 'applicable state is stale')
        require(all(s.fields.get('kind') in ('wardrobe', 'condition') for s in states.values()),
                'APPEARANCE_INPUT_REQUIRED', '/states', 'state kind must be authored')
        triggers = {}
        for trigger in store.nodes(prefix='state_trigger_'):
            if trigger.scope not in (None, scope) or trigger.fields.get('on') != event:
                continue
            before, after = trigger.fields.get('from'), trigger.fields.get('to')
            if before not in states and after not in states:
                continue
            require(not trigger.stale and before in states and after in states and before != after,
                    'APPEARANCE_INPUT_REQUIRED', '/triggers', 'trigger endpoints must resolve on exact event and lane')
            require(states[before].fields['kind'] == states[after].fields['kind'],
                    'APPEARANCE_INPUT_REQUIRED', '/triggers', 'ambiguous cross-kind transition')
            require(trigger.cid not in triggers, 'APPEARANCE_INPUT_REQUIRED', '/triggers',
                    'ambiguous scoped trigger identity')
            triggers[trigger.cid] = (before, after)
        require(set(appearance['trigger_sides']) == set(triggers), 'APPEARANCE_INSTANT_REQUIRED',
                '/trigger_sides', 'declare the exact side of every applicable mid-event trigger')
        active_ids = _active_transition_states(states, triggers, appearance['trigger_sides'])
        active = [s for cid, s in states.items() if cid in active_ids]
        bases = [s.cid for s in active if s.fields['kind'] == 'wardrobe']
        conditions = sorted(s.cid for s in active if s.fields['kind'] == 'condition')
        require(len(bases) == 1, 'APPEARANCE_INPUT_REQUIRED', '/states', 'exactly one wardrobe base required')
        key = (cast, event, lane)
        realization = (age, bases[0], tuple(conditions))
        for previous_start, previous_end, previous_realization in resolved_intervals.get(key, []):
            require(max(start, previous_start) >= min(end, previous_end) or realization == previous_realization,
                    'APPEARANCE_INSTANT_REQUIRED', '/appearances', 'incompatible simultaneous appearances')
        resolved_intervals.setdefault(key, []).append((start, end, realization))
        for state_id in [bases[0], *conditions]:
            if state_id not in required_states:
                required_states.append(state_id)
        result.append({**row, 'base_state_id': bases[0], 'condition_state_ids': conditions})
    return {'format': 'storyatom.resolved_appearances/v1', 'appearances': result,
            'required_state_ids': required_states}
