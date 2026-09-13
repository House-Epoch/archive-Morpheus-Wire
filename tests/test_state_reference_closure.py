"""Selected renderer references must cover the explicitly saved state roster."""
from copy import deepcopy
from types import SimpleNamespace
import unittest

from pipeline.directing.reference_bindings import (
    DirectorInputError, STATE_REFERENCE_POLICY, validate_candidates, validate_selected_bindings,
)


def fixture():
    candidates = [{'binding_id': 'ref_'+str(i), 'artifact_id': 'image-'+str(i),
                   'allowed_roles': ['state', 'identity'], 'source_ids': ['state_'+name]}
                  for i,name in enumerate(('ren_work','ada_work'),1)]
    return {'reference_candidates': candidates, 'reference_binding_ids': ['ref_1','ref_2'],
            'reference_policy': STATE_REFERENCE_POLICY,
            'required_state_ids': ['state_ren_work','state_ada_work']}


def selected(call):
    return [{'binding_id': row['binding_id'], 'artifact_id': row['artifact_id'],
             'role': 'state', 'variant_id': row['source_ids'][0]}
            for row in call['reference_candidates']]


def validate(call, bindings, *, depicted=None):
    # Independent exact depiction fixtures, not a union of candidate lineage.
    if depicted is None:
        depicted = {'image-1': ('state_ren_work',), 'image-2': ('state_ada_work',)}
    return validate_selected_bindings(call, bindings, depicted_states_by_artifact=depicted)


class StateReferenceClosureTests(unittest.TestCase):
    def test_all_clip_appearances_must_be_selected_even_when_in_catalog(self):
        call=fixture()
        with self.assertRaisesRegex(DirectorInputError,'state_ada_work'):
            validate(call,selected(call)[:1])
        validate(call,selected(call))

    def test_identity_role_cannot_replace_required_state_role(self):
        call=fixture();rows=selected(call);rows[1]['role']='identity'
        with self.assertRaisesRegex(DirectorInputError,'state_ada_work'):
            validate(call,rows)

    def test_state_variant_is_required_for_new_policy(self):
        call=fixture();rows=selected(call);rows[1]['variant_id']=None
        with self.assertRaisesRegex(DirectorInputError,'explicit state'):
            validate(call,rows)

    def test_composite_state_reference_can_preserve_its_condition_overlay(self):
        call=fixture();call['required_state_ids'].append('state_ren_wet')
        call['reference_candidates'][0]['source_ids'].append('state_ren_wet')
        with self.assertRaisesRegex(DirectorInputError,'state_ren_wet'):
            validate(call,selected(call))
        validate(call,selected(call), depicted={
            'image-1': ('state_ren_work','state_ren_wet'), 'image-2': ('state_ada_work',)})

    def test_historical_policy_does_not_gain_new_requirements(self):
        call=fixture();call.pop('reference_policy')
        validate(call,[])

    def test_unknown_or_missing_new_policy_data_fails_closed(self):
        call=fixture();call['reference_policy']='future'
        with self.assertRaises(DirectorInputError):validate(call,selected(call))
        call=fixture();call.pop('required_state_ids')
        with self.assertRaises(DirectorInputError):validate(call,selected(call))

    def test_duplicate_hydrated_artifacts_cannot_hide_behind_a_dict(self):
        call=fixture()
        selections=[SimpleNamespace(reference={'artifact_id': row['artifact_id']},
                    allowed_reference_roles=tuple(row['allowed_roles']),source_ids=tuple(row['source_ids']))
                    for row in call['reference_candidates']]
        with self.assertRaisesRegex(DirectorInputError,'duplicate artifact'):
            validate_candidates(call,[selections[0],*selections])
        validate_candidates(call,selections)
        validate_candidates(call,iter(selections))

    def test_binding_substitution_is_still_rejected(self):
        for field,value in (('artifact_id','image-other'),('binding_id','ref_other'),
                            ('variant_id','state_wrong'),('role','storyboard')):
            call=fixture();rows=selected(call);rows[0][field]=value
            with self.subTest(field=field),self.assertRaises(DirectorInputError):
                validate(call,rows)

    def test_validation_does_not_modify_the_saved_request(self):
        call=fixture();rows=selected(call);before=deepcopy((call,rows))
        validate(call,rows)
        self.assertEqual((call,rows),before)


if __name__ == '__main__':
    unittest.main()
