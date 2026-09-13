"""Reference-family integration tests using the existing EntityCatalog shape.

Fixtures are metadata only, not real image bytes or authenticated cloud reads.
The actual selected-binding validator is exercised without import stubs.
"""
from copy import deepcopy
from dataclasses import replace
import hashlib
import unittest

from pipeline.directing.reference_bindings import DirectorInputError, validate_selected_bindings
from pipeline.directing.reference_inputs import (
    CATALOG_REFERENCE_POLICY, CatalogReferenceError, CatalogReferenceInputs,
    validate_catalog_selection,
)


def artifact(name):
    return {'artifact_id': name, 'sha256': hashlib.sha256(name.encode()).hexdigest(),
            'media_type': 'image/png'}


def fixture():
    definitions = [
        ('cast_ren', 'cast', 'state_ren_work',
         ['cast_ren', 'age_ren_adult', 'state_ren_work', 'state_ren_wet'], 'plate-ren', 'state'),
        ('cast_ada', 'cast', 'state_ada_work',
         ['cast_ada', 'age_ada_adult', 'state_ada_work'], 'plate-ada', 'state'),
        ('loc_market', 'location', 'loc_market', ['loc_market'], 'place-market', 'place'),
        ('prop_parcel', 'prop', 'prop_parcel', ['prop_parcel'], 'prop-parcel', 'identity'),
    ]
    entries, candidates, attachments = [], [], {}
    for entity, kind, variant, parts, image, role in definitions:
        ref = artifact(image)
        entries.append({'entity_id': entity, 'kind': kind, 'variants': [{
            'variant_id': variant, 'component_ids': parts, 'availability': 'ready',
            'assets': [{'artifact': ref, 'role': role, 'approval': 'approved',
                        'look_revision': 2, 'width': 1024, 'height': 1024, 'duration_ms': None}],
        }]})
        candidates.append({'binding_id': 'ref_'+str(len(candidates)+1),
                           'artifact_id': image, 'allowed_roles': [role], 'source_ids': list(parts)})
        attachments[image] = ref
    frame = artifact('frame-image-1')
    attachments['frame-image-1'] = frame
    candidates.append({'binding_id': 'ref_5', 'artifact_id': 'frame-image-1',
                       'allowed_roles': ['previous_frame','opening_anchor'],
                       'source_ids': ['frame_0001','state_ren_work','state_ada_work']})
    call = {'reference_policy': CATALOG_REFERENCE_POLICY,
            'reference_candidates': candidates,
            'reference_binding_ids': [row['binding_id'] for row in candidates],
            'required_state_ids': ['state_ren_work','state_ada_work'],
            'required_reference_variant_ids': ['loc_market','prop_parcel']}
    bindings = [{'binding_id': row['binding_id'], 'artifact_id': row['artifact_id'],
                 'role': row['allowed_roles'][0], 'variant_id': entries[i]['variants'][0]['variant_id']}
                for i,row in enumerate(candidates[:4])]
    frame_binding = {'binding_id': 'ref_5', 'artifact_id': 'frame-image-1',
                     'role': 'previous_frame', 'variant_id': None}
    inputs = CatalogReferenceInputs({'look_revision': 2, 'entries': entries}, attachments,
                                    {'frame-image-1': frame})
    return call, bindings, frame_binding, inputs


class CatalogReferenceInputTests(unittest.TestCase):
    def setUp(self):
        self.call, self.bindings, self.frame, self.inputs = fixture()

    def validate(self, bindings=None, inputs=None):
        return validate_selected_bindings(
            self.call, self.bindings if bindings is None else bindings,
            catalog_inputs=self.inputs if inputs is None else inputs)

    def test_existing_cast_location_and_prop_plates_need_no_new_depiction_pass(self):
        self.validate()

    def test_optional_prior_frame_can_be_added(self):
        self.validate([*self.bindings, self.frame])

    def test_optional_prior_frame_is_not_mandatory(self):
        self.validate(inputs=replace(self.inputs, frame_artifacts={}))

    def test_existing_opening_frame_role_remains_available(self):
        self.frame['role'] = 'opening_anchor'
        self.validate([*self.bindings,self.frame])

    def test_selected_composite_cast_plate_covers_its_bound_condition_without_new_image(self):
        self.call['required_state_ids'].append('state_ren_wet')
        self.validate()

    def test_identity_role_plate_can_cover_its_exact_catalog_state(self):
        self.inputs.catalog['entries'][0]['variants'][0]['assets'][0]['role'] = 'identity'
        self.call['reference_candidates'][0]['allowed_roles'] = ['identity']
        self.bindings[0]['role'] = 'identity'
        self.validate()

    def test_no_cast_in_shot_does_not_require_an_unrelated_cast_plate(self):
        self.call['required_state_ids'] = []
        self.validate(self.bindings[2:])

    def test_no_extra_location_or_prop_is_required_unless_declared(self):
        self.call['required_reference_variant_ids'] = []
        self.validate(self.bindings[:2])

    def test_catalog_membership_does_not_replace_selection_for_late_entrant(self):
        with self.assertRaisesRegex(DirectorInputError,'state_ada_work'):
            self.validate([self.bindings[0],*self.bindings[2:]])

    def test_prior_frame_ancestry_does_not_replace_a_required_cast_plate(self):
        with self.assertRaisesRegex(DirectorInputError,'state_ada_work'):
            self.validate([self.bindings[0],*self.bindings[2:],self.frame])

    def test_candidate_source_union_does_not_replace_catalog_variant_binding(self):
        self.call['reference_candidates'][0]['source_ids'].append('state_ada_work')
        with self.assertRaisesRegex(DirectorInputError,'state_ada_work'):
            self.validate([self.bindings[0],*self.bindings[2:]])

    def test_unselected_plate_variant_does_not_contribute_states(self):
        variant = deepcopy(self.inputs.catalog['entries'][0]['variants'][0])
        variant['variant_id'] = 'state_ren_formal'
        variant['component_ids'] = ['cast_ren','age_ren_adult','state_ren_formal']
        self.inputs.catalog['entries'][0]['variants'].append(variant)
        self.call['required_state_ids'].append('state_ren_formal')
        with self.assertRaisesRegex(DirectorInputError,'state_ren_formal'):
            self.validate()

    def test_state_not_bound_to_selected_plate_remains_missing(self):
        self.call['required_state_ids'].append('state_ren_injured')
        with self.assertRaisesRegex(DirectorInputError,'state_ren_injured'):
            self.validate()

    def test_selected_plate_must_be_actually_attached(self):
        del self.inputs.attached_artifacts['plate-ada']
        with self.assertRaisesRegex(DirectorInputError,'artifact reference'):
            self.validate()

    def test_selected_frame_must_be_in_runtime_eligible_set(self):
        with self.assertRaisesRegex(DirectorInputError,'artifact reference'):
            self.validate([*self.bindings,self.frame], replace(self.inputs,frame_artifacts={}))

    def test_frame_hash_must_match_actual_attachment(self):
        self.inputs.frame_artifacts['frame-image-1'] = {
            **artifact('frame-image-1'), 'sha256': '0'*64}
        with self.assertRaisesRegex(DirectorInputError,'eligible attached frame'):
            self.validate([*self.bindings,self.frame])

    def test_catalog_artifact_hash_must_match_actual_attachment(self):
        self.inputs.attached_artifacts['plate-ada'] = {
            **artifact('plate-ada'), 'sha256': '0'*64}
        with self.assertRaisesRegex(DirectorInputError,'Plate bytes'):
            self.validate()

    def test_pending_reference_is_not_silently_promoted(self):
        self.inputs.catalog['entries'][0]['variants'][0]['availability'] = 'reference_pending'
        with self.assertRaisesRegex(DirectorInputError,'not ready'):
            self.validate()

    def test_old_look_revision_is_not_current_plate(self):
        self.inputs.catalog['entries'][0]['variants'][0]['assets'][0]['look_revision'] = 1
        with self.assertRaisesRegex(DirectorInputError,'look revision'):
            self.validate()

    def test_unapproved_plate_is_not_silently_approved(self):
        self.inputs.catalog['entries'][0]['variants'][0]['assets'][0]['approval'] = 'pending'
        with self.assertRaisesRegex(DirectorInputError,'approval'):
            self.validate()

    def test_duplicate_asset_binding_is_ambiguous(self):
        assets = self.inputs.catalog['entries'][0]['variants'][0]['assets']
        assets.append(deepcopy(assets[0]))
        with self.assertRaisesRegex(DirectorInputError,'one exact catalog asset'):
            self.validate()

    def test_duplicate_variant_identity_is_ambiguous(self):
        self.inputs.catalog['entries'].append({'entity_id':'cast_other','kind':'cast',
            'variants':[deepcopy(self.inputs.catalog['entries'][0]['variants'][0])]})
        with self.assertRaisesRegex(DirectorInputError,'variant identities'):
            self.validate()

    def test_selected_images_cannot_be_arbitrary_new_reference_family(self):
        self.inputs.catalog['entries'][2]['kind'] = 'unverified_style_moodboard'
        with self.assertRaisesRegex(DirectorInputError,'cast plates'):
            self.validate()

    def test_required_location_or_prop_cannot_be_dropped(self):
        with self.assertRaisesRegex(DirectorInputError,'loc_market'):
            self.validate([*self.bindings[:2],self.bindings[3]])
        with self.assertRaisesRegex(DirectorInputError,'prop_parcel'):
            self.validate(self.bindings[:3])

    def test_runtime_catalog_context_cannot_be_replaced_by_model_call_field(self):
        self.call['catalog_inputs'] = self.inputs
        with self.assertRaisesRegex(DirectorInputError,'Runtime-authorized'):
            validate_selected_bindings(self.call,self.bindings)

    def test_required_variant_roster_must_be_explicit(self):
        del self.call['required_reference_variant_ids']
        with self.assertRaisesRegex(DirectorInputError,'explicit list'):
            self.validate()

    def test_required_cast_state_roster_must_be_explicit(self):
        del self.call['required_state_ids']
        with self.assertRaisesRegex(DirectorInputError,'explicit list'):
            self.validate()

    def test_unknown_required_variant_cannot_be_declared_complete(self):
        self.call['required_reference_variant_ids'].append('loc_unknown')
        with self.assertRaisesRegex(DirectorInputError,'absent from the frozen catalog'):
            self.validate()

    def test_duplicate_selected_artifact_is_rejected(self):
        with self.assertRaisesRegex(DirectorInputError,'explicit and unique'):
            self.validate([*self.bindings,self.bindings[0]])

    def test_frame_cannot_be_relabeled_as_a_cast_variant(self):
        self.frame['variant_id'] = 'state_ren_work'
        with self.assertRaisesRegex(DirectorInputError,'eligible attached frame'):
            self.validate([*self.bindings,self.frame])

    def test_scheduler_role_restrictions_still_apply(self):
        self.call['reference_candidates'][0]['allowed_roles'] = ['identity']
        with self.assertRaisesRegex(DirectorInputError,'scheduler-authorized role'):
            self.validate()

    def test_malformed_binding_id_is_a_contract_error_not_a_lookup_crash(self):
        self.bindings[0]['binding_id'] = ['ref_1']
        with self.assertRaisesRegex(DirectorInputError,'explicit binding identities'):
            self.validate()

    def test_malformed_image_type_is_a_contract_error(self):
        self.inputs.attached_artifacts['plate-ren'] = {
            **artifact('plate-ren'), 'media_type': ['image/png']}
        with self.assertRaisesRegex(DirectorInputError,'artifact reference'):
            self.validate()

    def test_legacy_request_does_not_gain_new_catalog_requirement(self):
        self.call.pop('reference_policy')
        validate_selected_bindings(self.call,self.bindings)

    def test_local_family_labels_describe_real_selected_images(self):
        result = validate_catalog_selection([*self.bindings,self.frame],inputs=self.inputs,
            required_state_ids=self.call['required_state_ids'],
            required_variant_ids=self.call['required_reference_variant_ids'])
        self.assertEqual(result, {'plate-ren':'cast_plate','plate-ada':'cast_plate',
            'place-market':'location_image','prop-parcel':'prop_image','frame-image-1':'prior_frame'})

    def test_validation_retains_all_input_metadata_unchanged(self):
        before = deepcopy((self.call,self.bindings,self.inputs))
        self.validate()
        self.assertEqual((self.call,self.bindings,self.inputs),before)

    def test_malformed_metadata_returns_named_contract_errors(self):
        for changes in ({'role':[]},{'artifact_id':None},{'variant_id':{}},):
            with self.subTest(changes=changes):
                binding = {**self.bindings[0],**changes}
                with self.assertRaises(CatalogReferenceError):
                    validate_catalog_selection([binding],inputs=self.inputs,
                        required_state_ids=[],required_variant_ids=[])


if __name__ == '__main__':
    unittest.main()
