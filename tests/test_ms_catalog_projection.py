from copy import deepcopy

import pytest

from storyatom.contracts import ContractError
from storyatom.contracts.catalog_projection import catalog_scaffold
from storyatom.package.projected_store import ProjectedStore
from tests.test_ms_production_authoring import inputs


def projection():
    args = inputs()
    rows = [
        {'cid': 'cast_clerk', 'fields': {'name': 'Clerk', 'ages': ['age_clerk_young']}},
        {'cid': 'age_clerk_young', 'fields': {'name': 'Young clerk'}},
        {'cid': 'state_clerk_wet', 'fields': {'cast_id': 'cast_clerk', 'age_id': 'age_clerk_young', 'condition': 'wet coat'}},
        {'cid': 'xtr_clerk', 'fields': {'name': 'Another clerk', 'appearance': 'A red coat'}},
        {'cid': 'crd_station', 'fields': {'name': 'Station crowd', 'appearance': 'Commuters'}},
        {'cid': 'prop_key', 'fields': {'name': 'Brass key', 'modes': ['mode_key_hidden']}},
        {'cid': 'mode_key_hidden', 'fields': {'appearance': 'Key concealed'}},
        {'cid': 'loc_station', 'fields': {'name': 'Station', 'sub_locations': ['subloc_exit']}},
        {'cid': 'subloc_exit', 'fields': {'name': 'Exit'}},
    ]
    return rows, args['runtime_context']


def test_exact_owner_compositions_and_distinct_supporting_cast():
    rows, runtime = projection()
    catalog, names = catalog_scaffold(ProjectedStore({'nodes': rows}).nodes(), runtime)
    entries = {row['entity_id']: row for row in catalog['entries']}
    state = entries['cast_clerk']['variants'][-1]
    assert state['component_ids'] == ['cast_clerk', 'age_clerk_young', 'state_clerk_wet']
    assert state['availability'] == 'reference_pending' and state['assets'] == []
    assert entries['xtr_clerk']['kind'] == 'extra' and entries['crd_station']['kind'] == 'crowd'
    assert entries['subloc_exit']['variants'][0]['component_ids'] == ['loc_station', 'subloc_exit']
    assert entries['prop_key']['variants'][-1]['component_ids'] == ['prop_key', 'mode_key_hidden']
    assert names['age_clerk_young'] == 'Young clerk'


def test_orphan_missing_and_competing_owners_never_become_aliases():
    rows, runtime = projection()
    for mutate, code in [
        (lambda data: data[2]['fields'].update(cast_id='xtr_missing'), 'CATALOG_OWNER_MISSING'),
        (lambda data: data[0]['fields'].update(ages=['age_missing']), 'CATALOG_AGE_MISSING'),
        (lambda data: data.append({'cid': 'prop_second', 'fields': {'modes': ['mode_key_hidden']}}), 'CATALOG_OWNER_AMBIGUOUS'),
    ]:
        changed = deepcopy(rows)
        mutate(changed)
        with pytest.raises(ContractError, match=code):
            catalog_scaffold(ProjectedStore({'nodes': changed}).nodes(), runtime)


def test_actual_canonical_context_namespaces_and_state_trigger_preserved():
    rows, runtime = projection()
    expected = {'cul_station': 'culture', 'vis_main': 'style', 'aes_main': 'style',
                'syn_main': 'context', 'exp_main': 'context', 'state_trigger_clerk': 'context'}
    rows.extend({'cid': cid, 'fields': {'label': cid}, 'body': 'Exact authored context.'} for cid in expected)
    rows[-1]['fields'].update(cast_id='cast_clerk', from_state='state_clerk_wet', to_state='state_clerk_wet')
    catalog, names = catalog_scaffold(ProjectedStore({'nodes': rows}).nodes(), runtime)
    entries = {row['entity_id']: row for row in catalog['entries']}
    for cid, kind in expected.items():
        assert entries[cid]['kind'] == kind and names[cid] == cid
        assert entries[cid]['variants'][0]['component_ids'] == [cid]
        assert entries[cid]['variants'][0]['availability'] == 'text_only'
        assert entries[cid]['variants'][0]['assets'] == []
        assert 'Exact authored context.' in entries[cid]['description']
    assert 'state_trigger_clerk' not in {row['variant_id'] for row in entries['cast_clerk']['variants']}


def test_projected_belongs_to_edges_retain_exact_sublocation_parent():
    rows, runtime = projection()
    rows[-2]['fields'].pop('sub_locations')
    edges = [{'from_cid': 'subloc_exit', 'to_cid': 'loc_station', 'type': 'belongs_to'}]
    catalog, _ = catalog_scaffold(ProjectedStore({'nodes': rows}).nodes(), runtime, edges=edges)
    entry = next(row for row in catalog['entries'] if row['entity_id'] == 'subloc_exit')
    assert entry['variants'][0]['component_ids'] == ['loc_station', 'subloc_exit']
    for bad_edges, code in [([], 'CATALOG_OWNER_MISSING'),
        ([{**edges[0], 'type': 'appears_in'}], 'CATALOG_OWNER_MISSING'),
        ([{**edges[0], 'to_cid': 'loc_missing'}], 'CATALOG_SOURCE_MISSING')]:
        with pytest.raises(ContractError, match=code):
            catalog_scaffold(ProjectedStore({'nodes': rows}).nodes(), runtime, edges=bad_edges)
    rows.append({'cid': 'loc_other', 'fields': {'sub_locations': ['subloc_exit']}})
    with pytest.raises(ContractError, match='CATALOG_OWNER_AMBIGUOUS'):
        catalog_scaffold(ProjectedStore({'nodes': rows}).nodes(), runtime, edges=edges)


def test_global_variant_ownership_conflict_and_wrong_mode_namespace_are_rejected():
    rows, runtime = projection()
    rows.append({'cid': 'prop_other', 'fields': {}})
    edges = [{'from_cid': 'mode_key_hidden', 'to_cid': 'prop_other', 'type': 'belongs_to'}]
    with pytest.raises(ContractError, match='CATALOG_OWNER_AMBIGUOUS'):
        catalog_scaffold(ProjectedStore({'nodes': rows}).nodes(), runtime, edges=edges)
    rows[5]['fields']['modes'] = ['cast_clerk']
    with pytest.raises(ContractError, match='CATALOG_MODE_INVALID'):
        catalog_scaffold(ProjectedStore({'nodes': rows}).nodes(), runtime)
