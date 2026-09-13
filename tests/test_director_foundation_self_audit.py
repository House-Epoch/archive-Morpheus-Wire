"""Adversarial regressions found by reviewing the initial foundation itself."""
from copy import deepcopy
import json
import unittest

from pipeline.directing.director_cache import CACHE_LAYOUT, director_user_content
from pipeline.directing.reference_bindings import (
    DirectorInputError, STATE_REFERENCE_POLICY, validate_selected_bindings,
)
from pipeline.directing.sequential_contract import (
    SequentialContractError, required_visible_states,
)


def call_fixture():
    return {
        'reference_policy': STATE_REFERENCE_POLICY,
        'required_state_ids': ['state_ada_work'],
        'reference_binding_ids': ['ref_1'],
        'reference_candidates': [{
            'binding_id': 'ref_1', 'artifact_id': 'image-1',
            'allowed_roles': ['state'],
            'source_ids': ['state_ren_work', 'state_ada_work'],
        }],
    }


def chosen(variant='state_ren_work'):
    return [{'binding_id': 'ref_1', 'artifact_id': 'image-1',
             'role': 'state', 'variant_id': variant}]


def state_fixture():
    states = {f'state_ren_{name}': {
        'cid': f'state_ren_{name}', 'cast_id': 'cast_ren', 'age_id': 'age_ren_adult',
        'kind': 'wardrobe', 'lane': 'lane_1', 'applies': ['chr_0001'],
    } for name in ('work', 'formal')}
    states['state_ren_wet'] = {**states['state_ren_work'], 'cid': 'state_ren_wet', 'kind': 'condition'}
    return states, {'cast_ren': ['age_ren_adult']}


def appearance(state='work', start=0, end=5000):
    return {'cast_id': 'cast_ren', 'age_id': 'age_ren_adult',
            'base_state_id': 'state_ren_'+state, 'condition_state_ids': [],
            'chr_id': 'chr_0001', 'lane_id': 'lane_1',
            'start_ms': start, 'end_ms': end, 'visible': True}


class ReferenceEvidenceRegressions(unittest.TestCase):
    def test_source_lineage_alone_is_not_depiction_proof(self):
        with self.assertRaises(DirectorInputError):
            validate_selected_bindings(call_fixture(), chosen())

    def test_depicted_subject_does_not_credit_an_unpictured_ancestor(self):
        with self.assertRaisesRegex(DirectorInputError, 'state_ada_work'):
            validate_selected_bindings(call_fixture(), chosen(),
                depicted_states_by_artifact={'image-1': ('state_ren_work',)})

    def test_model_cannot_select_an_ancestor_as_a_depicted_variant(self):
        with self.assertRaisesRegex(DirectorInputError, 'depiction'):
            validate_selected_bindings(call_fixture(), chosen('state_ada_work'),
                depicted_states_by_artifact={'image-1': ('state_ren_work',)})

    def test_confirmed_composite_can_credit_both_depicted_states(self):
        validate_selected_bindings(call_fixture(), chosen(),
            depicted_states_by_artifact={'image-1': ('state_ren_work', 'state_ada_work')})

    def test_unselected_image_evidence_does_not_satisfy_required_subject(self):
        with self.assertRaisesRegex(DirectorInputError, 'state_ada_work'):
            validate_selected_bindings(call_fixture(), chosen(), depicted_states_by_artifact={
                'image-1': ('state_ren_work',), 'image-2': ('state_ada_work',)})

    def test_depiction_cannot_name_states_absent_from_selected_source_binding(self):
        with self.assertRaisesRegex(DirectorInputError, 'source binding'):
            validate_selected_bindings(call_fixture(), chosen(),
                depicted_states_by_artifact={'image-1': ('state_ren_work', 'state_ada_work', 'state_other_work')})

    def test_call_field_cannot_supply_the_separate_runtime_evidence(self):
        call = call_fixture()
        call['depicted_states_by_artifact'] = {'image-1': ['state_ren_work', 'state_ada_work']}
        with self.assertRaisesRegex(DirectorInputError, 'verified depiction'):
            validate_selected_bindings(call, chosen())

    def test_duplicate_depiction_id_is_rejected(self):
        with self.assertRaises(DirectorInputError):
            validate_selected_bindings(call_fixture(), chosen(),
                depicted_states_by_artifact={'image-1': ('state_ren_work', 'state_ren_work', 'state_ada_work')})

    def test_legacy_request_stays_on_legacy_contract_without_new_evidence(self):
        call = call_fixture(); call.pop('reference_policy')
        validate_selected_bindings(call, chosen())


class CacheMetadataRegressions(unittest.TestCase):
    def fixture(self):
        return {'PROJECT': {'project_id': 'p1', 'progress': 10, 'status': 'running'},
                'CALL': {'context_layout': CACHE_LAYOUT, 'prompt_release': 'fixture'},
                'STORY_SLICE': {'cached_story_context': {'source_text': 'Complete source.',
                    'authoring_revision': 'r1', 'authored_sources': [{'cid': 'chr_0001'}]}},
                'CATALOG': {'entries': []}, 'LOOK': {}}

    def test_project_progress_does_not_invalidate_story_prefix(self):
        task = self.fixture(); before = director_user_content(task)
        task['PROJECT']['progress'] = 80; task['PROJECT']['status'] = 'finishing'
        after = director_user_content(task)
        self.assertEqual(before[:2], after[:2])
        project = json.loads(after[2]['text'])['CACHED_PROJECT_CONTEXT']
        self.assertEqual(project, task['PROJECT'])
        self.assertNotEqual(before[2], after[2])

    def test_cross_project_identity_still_invalidates_semantic_prefix(self):
        task = self.fixture(); before = director_user_content(task)[0]
        task['PROJECT']['project_id'] = 'p2'
        self.assertNotEqual(before, director_user_content(task)[0])

    def test_project_fields_are_retained_without_mutating_input(self):
        task = self.fixture(); original = deepcopy(task)
        blocks = [json.loads(item['text']) for item in director_user_content(task)]
        self.assertEqual(task, original)
        self.assertNotIn('PROJECT', blocks[0]['CACHED_STORY_CONTEXT'])
        self.assertEqual(blocks[2]['CACHED_PROJECT_CONTEXT'], original['PROJECT'])


class AppearanceIntervalRegressions(unittest.TestCase):
    def resolve(self, rows):
        states, ages = state_fixture()
        return required_visible_states(rows, duration_ms=5000, state_nodes=states, cast_ages=ages)

    def test_overlapping_base_states_are_not_a_resolved_appearance(self):
        with self.assertRaisesRegex(SequentialContractError, 'overlap'):
            self.resolve([appearance(), appearance('formal', start=1000)])

    def test_boundary_transition_between_states_is_allowed(self):
        self.assertEqual(self.resolve([appearance(end=2000), appearance('formal', start=2000)]),
                         ('state_ren_work', 'state_ren_formal'))

    def test_disagreeing_condition_overlays_in_same_interval_are_rejected(self):
        wet = appearance(); wet['condition_state_ids'] = ['state_ren_wet']
        with self.assertRaisesRegex(SequentialContractError, 'overlap'):
            self.resolve([appearance(), wet])

    def test_redundant_same_appearance_is_allowed_and_references_deduplicate(self):
        self.assertEqual(self.resolve([appearance(), appearance(start=1000)]), ('state_ren_work',))

    def test_intervals_from_different_lanes_are_not_conflated(self):
        states, ages = state_fixture()
        states['state_ren_formal']['lane'] = 'lane_2'
        other = appearance('formal'); other['lane_id'] = 'lane_2'
        self.assertEqual(required_visible_states([appearance(),other], duration_ms=5000,
            state_nodes=states, cast_ages=ages), ('state_ren_work','state_ren_formal'))


if __name__ == '__main__':
    unittest.main()
