"""Consumer regression through the real pinned vendor subprocess, without mocks."""
from copy import deepcopy

import pytest

from pipeline.storyatom.contracts import contract_call, HandoffContractError


def request(first, second):
    def node(cid, fields, scope='short-film'):
        return {'cid': cid, 'fields': fields, 'scope': scope, 'stale': False}
    graph = {'nodes': [node('cast_ren', {'ages': ['age_ren_adult']}, None),
        node('age_ren_adult', {}, None), node('lane_present', {}),
        node('chr_event', {'lane': 'lane_present'})], 'edges': [], 'unfinished_authoring_calls': []}
    for cid in ('state_a', 'state_b', 'state_c'):
        graph['nodes'].append(node(cid, {'cast_id': 'cast_ren', 'age_id': 'age_ren_adult',
            'lane': 'lane_present', 'applies': ['chr_event'], 'kind': 'wardrobe'}))
    graph['nodes'] += [node('state_trigger_first', {'on': 'chr_event', 'from': 'state_a', 'to': 'state_b'}),
                       node('state_trigger_second', {'on': 'chr_event', 'from': 'state_b', 'to': 'state_c'})]
    row = {'cast_id': 'cast_ren', 'age_id': 'age_ren_adult', 'chr_id': 'chr_event',
           'lane_id': 'lane_present', 'start_ms': 0, 'end_ms': 1000, 'visible': True,
           'trigger_sides': {'state_trigger_first': first, 'state_trigger_second': second}}
    return {'operation': 'resolve_appearances', 'context': {
        'projected_graph': graph, 'scope': 'short-film', 'duration_ms': 1000, 'appearances': [row]}}


@pytest.mark.asyncio
@pytest.mark.parametrize('first,second,expected', [
    ('before', 'before', 'state_a'), ('after', 'before', 'state_b'), ('after', 'after', 'state_c')])
async def test_pinned_vendor_resolves_each_valid_chain_instant(first, second, expected):
    value = request(first, second); original = deepcopy(value)
    response = await contract_call(value)
    assert response['result']['required_state_ids'] == [expected]
    assert response['result']['format'] == 'storyatom.resolved_appearances/v1'
    assert value == original


@pytest.mark.asyncio
async def test_pinned_vendor_preserves_named_error_for_impossible_instant():
    with pytest.raises(HandoffContractError) as raised:
        await contract_call(request('before', 'after'))
    assert raised.value.code == 'APPEARANCE_INSTANT_REQUIRED'


@pytest.mark.asyncio
async def test_pinned_vendor_does_not_guess_a_cyclic_state_occurrence():
    value = request('after', 'after')
    value['context']['projected_graph']['nodes'].append({
        'cid': 'state_trigger_return', 'scope': 'short-film',
        'fields': {'on': 'chr_event', 'from': 'state_c', 'to': 'state_a'}})
    value['context']['appearances'][0]['trigger_sides']['state_trigger_return'] = 'after'
    with pytest.raises(HandoffContractError) as raised:
        await contract_call(value)
    assert raised.value.code == 'APPEARANCE_INPUT_REQUIRED'
