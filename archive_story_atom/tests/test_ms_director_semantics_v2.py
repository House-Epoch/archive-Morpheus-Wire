"""Opt-in reference semantics preserve strict archived v1 interpretation."""
import unittest
import json
import subprocess
import sys
from copy import deepcopy

from storyatom.contracts import ContractError, canonical_bytes, digest, validate
from tests.test_ms_handoff import fixture


class DirectorSemanticsV2Tests(unittest.TestCase):
    def binding(self):
        legacy = deepcopy(fixture('valid-frame-direction')['references'][0])
        return {**legacy, 'schema_version': '2.0.0'}

    def test_optional_reference_semantics_and_input_immutability(self):
        binding = self.binding()
        validate('ReferenceBindingV2', binding)
        binding.update(preserve=['character_identity', 'wardrobe'],
                       allow_change=['camera_angle', 'gaze'],
                       exclude_inheritance=['prior_pose', 'unwanted_background'])
        before = canonical_bytes(binding)
        validate('ReferenceBindingV2', binding)
        self.assertEqual(canonical_bytes(binding), before)

    def test_legacy_bindings_stay_strict_and_do_not_gain_semantic_fields(self):
        binding = fixture('valid-frame-direction')['references'][0]
        validate('ReferenceBinding', binding)
        for field in ('schema_version', 'preserve', 'allow_change', 'exclude_inheritance'):
            value = {**binding, field: '2.0.0' if field == 'schema_version' else ['wardrobe']}
            with self.subTest(field=field), self.assertRaises(ContractError):
                validate('ReferenceBinding', value)

    def test_explicit_new_version_required(self):
        for version in (None, '1.0.0', '3.0.0'):
            value = self.binding()
            if version is None:
                value.pop('schema_version')
            else:
                value['schema_version'] = version
            with self.subTest(version=version), self.assertRaises(ContractError):
                validate('ReferenceBindingV2', value)

    def test_reference_semantics_reject_malformed_or_contradictory_values(self):
        for field in ('preserve', 'allow_change', 'exclude_inheritance'):
            for invalid in ('wardrobe', None, {}, [None], [['wardrobe']], [''], ['  '], ['x', 'x']):
                with self.subTest(field=field, value=invalid), self.assertRaises(ContractError):
                    validate('ReferenceBindingV2', {**self.binding(), field: invalid})
        for field in ('allow_change', 'exclude_inheritance'):
            with self.subTest(field=field), self.assertRaisesRegex(ContractError, 'REFERENCE_CONSTRAINT_CONFLICT'):
                validate('ReferenceBindingV2', {**self.binding(), 'preserve': ['wardrobe'], field: ['wardrobe']})

    def test_mandatory_negative_constraints_are_semantic_ordered_and_not_mutated(self):
        constraints = ['no direct eye contact with camera', 'no unauthorized prop movement']
        before = list(constraints)
        validate('NegativeConstraintsV2', constraints)
        self.assertEqual(constraints, before)
        self.assertNotEqual(digest(constraints), digest(list(reversed(constraints))))
        validate('NegativeConstraintsV2', [])

    def test_negative_constraints_reject_native_fields_and_invalid_elements(self):
        for invalid in ({'negative_prompt': 'eye contact'}, 'no eye contact', None,
                        [1], [' '], [['no text']], ['no text', 'no text']):
            with self.subTest(value=invalid), self.assertRaises(ContractError):
                validate('NegativeConstraintsV2', invalid)

    def test_subprocess_exposes_only_explicitly_requested_new_schema(self):
        def call(request):
            proc = subprocess.run([sys.executable, '-m', 'storyatom.contracts'],
                                  input=json.dumps(request), capture_output=True, text=True, check=False)
            return proc.returncode, json.loads(proc.stdout)
        code, response = call({'operation': 'schema', 'type': 'ReferenceBindingV2'})
        self.assertEqual(code, 0)
        self.assertEqual(response['result']['$id'], 'urn:storyatom:director-semantics:2.0.0')
        _, legacy = call({'operation': 'schema'})
        self.assertNotIn('ReferenceBindingV2', legacy['result']['$defs'])
        code, response = call({'operation': 'validate', 'type': 'ReferenceBindingV2', 'value': self.binding()})
        self.assertEqual((code, response['ok']), (0, True))
        code, response = call({'operation': 'validate', 'type': 'ReferenceBinding', 'value': self.binding()})
        self.assertEqual((code, response['code']), (2, 'INVALID_SHAPE'))


if __name__ == '__main__':
    unittest.main()
