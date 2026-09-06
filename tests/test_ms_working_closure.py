from pathlib import Path

import pytest

from storyatom.context.working_set import resolve
from storyatom.contracts import ContractError
from storyatom.store.db import Store


def chain(store, length=8):
    for i in range(length):
        store.write_node(cid=f'chr_{i:04d}', type='chr', wave='3', authored_by='chrono_agent',
                         run='r1', fields={'next': f'chr_{(i + 1) % length:04d}'})
    return [store.node('chr_0000')]


def test_runtime_working_set_follows_deep_cycles_to_completion():
    with Store(Path(':memory:'), 'project') as store:
        roots = chain(store)
        found = resolve(store, roots, prefixes=('chr_',), scope=None)
        assert len(found.nodes) == 7
        assert found.unresolved == []
        bounded = resolve(store, roots, prefixes=('chr_',), scope=None, max_hops=1)
        assert bounded.unresolved == ['chr_0002']


def test_required_overflow_fails_instead_of_silent_partial_context():
    with Store(Path(':memory:'), 'project') as store:
        roots = chain(store)
        with pytest.raises(ContractError, match='CONTEXT_OVERFLOW'):
            resolve(store, roots, prefixes=('chr_',), scope=None, max_objects=3)


def test_other_scope_is_not_treated_as_a_loaded_dependency():
    with Store(Path(':memory:'), 'project') as store:
        store.write_node(cid='chr_0001', type='chr', wave='3', authored_by='chrono_agent',
                         run='r1', scope='comic', fields={})
        store.write_node(cid='scene_0001', type='scene', wave='4', authored_by='scene_agent',
                         run='r1', scope='short-film', fields={'events': ['chr_0001']})
        found = resolve(store, [store.node('scene_0001', scope='short-film')],
                        prefixes=('chr_',), scope='short-film')
        assert found.nodes == []
        assert found.unresolved == ['chr_0001']


def test_renamed_self_reference_terminates_without_losing_the_old_handle():
    with Store(Path(':memory:'), 'project') as store:
        store.write_node(cid='cast_ren', type='cast', wave='2', authored_by='cast_agent',
                         run='r1', fields={'name': 'Ren', 'related': 'cast_ren'})
        store.write_node(cid='scene_0001', type='scene', wave='4', authored_by='scene_agent',
                         run='r1', fields={'cast': ['cast_ren']})
        renamed = store.rename('cast_ren', 'Wren', author='user', run='r2')
        found = resolve(store, [store.node('scene_0001')], prefixes=('cast_',), scope=None)
        assert [node.cid for node in found.nodes] == [renamed]
        assert found.unresolved == []


def test_author_tags_do_not_invent_required_story_objects():
    # Exact provenance shape retained in the hosted Paper Boat graph.
    with Store(Path(':memory:'), 'project') as store:
        store.write_node(cid='prop_paper_boat', type='prop', wave='2', authored_by='prop_agent',
            run='r1', fields={'tags': {'wave': '2', 'kind': 'declare', 'authored_by': 'prop_agent'},
                             'name': 'the paper boat'})
        store.write_node(cid='scene_0001', type='scene', wave='4', authored_by='scene_agent',
            run='r1', fields={'tags': {'authored_by': 'scene_agent'}, 'prop': 'prop_paper_boat'})
        found = resolve(store, [store.node('scene_0001')], prefixes=('scene_', 'prop_'), scope=None)
        assert [node.cid for node in found.nodes] == ['prop_paper_boat']
        assert found.unresolved == []
        assert store.node('prop_paper_boat').fields['tags']['authored_by'] == 'prop_agent'


def test_author_metadata_exclusion_does_not_hide_missing_story_references():
    with Store(Path(':memory:'), 'project') as store:
        store.write_node(cid='scene_0001', type='scene', wave='4', authored_by='scene_agent',
            run='r1', fields={'tags': {'authored_by': 'scene_agent', 'required': 'prop_tag_missing'},
                             'prop': 'prop_agent', 'detail': {'authored_by': 'prop_nested_missing'}})
        found = resolve(store, [store.node('scene_0001')], prefixes=('scene_', 'prop_'), scope=None)
        assert found.unresolved == ['prop_agent', 'prop_nested_missing', 'prop_tag_missing']
