"""Narrative timing delegation is opt-in and cannot change archived authority."""
import json
import unittest
from copy import deepcopy

from storyatom.contracts import ContractError, digest, validate
from storyatom.contracts.director_semantics import VERSION, validate_duration_authority, validate_duration_choice
from storyatom.contracts.video import validate_video_tool_decision
from storyatom.contracts.direction import validate_direction
from tests.test_ms_handoff import fixture
from tests import test_ms_video_tools as video_tests
from tests import test_ms_production_authoring as production_tests
from storyatom.contracts.production_authoring import prepare_production_authoring, accept_production_authoring


def new_intent(intent):
    """Create fresh test fixtures, never a production migration helper."""
    value = deepcopy(intent)
    value.update(schema_version='2.0.0', director_contract_version=VERSION, negative_constraints=[])
    if 'clip_id' in value:
        value['base_design']['director_contract_version'] = VERSION
        for ref in value['base_design']['references']:
            ref['schema_version'] = '2.0.0'
    return value


class DirectorDurationV2Tests(unittest.TestCase):
    def setUp(self):
        legacy = video_tests.VideoToolTests()
        legacy.setUp()
        self.decision, self.context = deepcopy(legacy.decision), deepcopy(legacy.context)

    def enable(self, mode='director_selectable'):
        self.context['director_contract_version'] = VERSION
        intent = self.context['intent'] = new_intent(self.context['intent'])
        locked = max((row['end_ms'] for row in intent['base_design']['dialogue_timing']), default=0)
        intent['duration_authority'] = {'mode': mode, 'fixed_ms': 5000 if mode == 'fixed' else None,
            'minimum_ms': 5000 if mode == 'fixed' else 3000, 'maximum_ms': 5000 if mode == 'fixed' else 6000,
            'locked_dialogue_ms': max(locked, 2800)}
        intent['allowed_changes'] = [key for key in intent['allowed_changes'] if key != 'target_duration_ms']
        if mode == 'director_selectable':
            intent['allowed_changes'].append('target_duration_ms')
        self.decision.update(format='ms.video-tools/3.0.0', director_contract_version=VERSION)
        envelope = self.decision['envelope']
        envelope.update(schema_version='2.0.0', director_contract_version=VERSION)
        result = envelope['result']
        result.update(schema_version='2.0.0', director_contract_version=VERSION,
            negative_constraints=[], duration_reason='Allow the authorized reaction to settle.')
        for reference in result['references']:
            reference['schema_version'] = '2.0.0'
        return result

    def check(self):
        validate_video_tool_decision(self.decision, **self.context)

    def test_legacy_duration_remains_locked(self):
        self.decision['envelope']['result']['target_duration_ms'] = 4000
        with self.assertRaisesRegex(ContractError, 'LOCKED_FIELD'):
            self.check()

    def test_fixed_duration_rejects_change(self):
        result = self.enable('fixed')
        self.check()
        result['target_duration_ms'] = 4000
        with self.assertRaisesRegex(ContractError, 'DURATION_OUTSIDE_AUTHORITY'):
            self.check()

    def test_legal_delegated_duration_preserves_intent_and_dialogue(self):
        result = self.enable()
        before = deepcopy(self.context['intent'])
        result['target_duration_ms'] = 4200
        self.check()
        self.assertEqual(self.context['intent'], before)
        self.assertEqual(result['dialogue_timing'], before['base_design']['dialogue_timing'])

    def test_bounds_and_dialogue_floor(self):
        result = self.enable()
        for duration in (2999, 6001, True):
            result['target_duration_ms'] = duration
            with self.subTest(duration=duration), self.assertRaises(ContractError):
                self.check()
        result['target_duration_ms'] = 3200
        self.context['intent']['duration_authority']['locked_dialogue_ms'] = 3500
        with self.assertRaisesRegex(ContractError, 'DURATION_OUTSIDE_AUTHORITY'):
            self.check()

    def test_delegated_duration_reason_required(self):
        result = self.enable()
        for reason in (None, '', ' '):
            result['duration_reason'] = reason
            with self.subTest(reason=reason), self.assertRaises(ContractError):
                self.check()
        result.pop('duration_reason')
        with self.assertRaises(ContractError):
            self.check()

    def test_authority_does_not_unlock_dialogue(self):
        result = self.enable()
        result['dialogue_timing'] = [{'utterance_id': 'dlg_unauthorized', 'start_ms': 0,
                                    'end_ms': 1000, 'delivery': 'Additional speech.'}]
        with self.assertRaisesRegex(ContractError, 'LOCKED_FIELD'):
            self.check()

    def test_invalid_authority_is_not_repaired(self):
        self.enable()
        authority = self.context['intent']['duration_authority']
        for changes in ({'minimum_ms': 7000}, {'locked_dialogue_ms': 6500}, {'fixed_ms': 5000}):
            with self.subTest(changes=changes), self.assertRaisesRegex(ContractError, 'DURATION_AUTHORITY_CONFLICT'):
                validate_duration_authority({**authority, **changes})
        with self.assertRaisesRegex(ContractError, 'DURATION_AUTHORITY_CONFLICT'):
            validate_duration_choice(authority, 5000, dialogue_timing=[{'end_ms': 4000}])

    def test_runtime_cannot_silently_upgrade_or_downgrade(self):
        before = deepcopy(self.context)
        self.context['director_contract_version'] = VERSION
        with self.assertRaisesRegex(ContractError, 'DIRECTOR_CONTRACT_MISMATCH|INVALID_SHAPE'):
            self.check()
        self.context = before
        self.enable()
        self.context.pop('director_contract_version')
        with self.assertRaises(ContractError):
            self.check()

    def test_mandatory_negative_cannot_disappear(self):
        result = self.enable()
        self.context['intent']['negative_constraints'] = ['no added dialogue']
        with self.assertRaisesRegex(ContractError, 'NEGATIVE_CONSTRAINT_DROPPED'):
            self.check()
        result['negative_constraints'] = ['no added dialogue']
        self.check()

    def test_selected_reference_constraints_cannot_be_removed_or_expanded(self):
        result = self.enable()
        baseline = self.context['intent']['base_design']['references'][0]
        # Bind the same accepted source used by the selected route.
        baseline.update(artifact_id=result['references'][0]['artifact_id'], role=result['references'][0]['role'],
                        preserve=['wardrobe'], exclude_inheritance=['compression_artifacts'], allow_change=['gaze'])
        with self.assertRaisesRegex(ContractError, 'REFERENCE_CONSTRAINT_DROPPED'):
            self.check()
        result['references'][0].update(preserve=['wardrobe'], exclude_inheritance=['compression_artifacts'], allow_change=['gaze'])
        self.check()
        result['references'][0]['allow_change'].append('identity')
        with self.assertRaisesRegex(ContractError, 'REFERENCE_AUTHORITY_EXPANDED'):
            self.check()

    def test_known_provider_range_conflict_blocks(self):
        self.enable('fixed')
        self.context['operation_options'][0]['capability'].update(min_output_duration_ms=6000, max_output_duration_ms=8000)
        with self.assertRaisesRegex(ContractError, 'CAPABILITY_BLOCK'):
            self.check()

    def test_copied_zero_floor_speech_may_direct_inside_clock(self):
        result = self.enable()
        intent = self.context['intent']
        speech = [{'utterance_id': 'dlg_new', 'start_ms': 0, 'end_ms': 2000, 'delivery': 'Hello.'}]
        intent['duration_authority']['locked_dialogue_ms'] = 0
        intent['base_design']['dialogue_timing'] = speech
        result['dialogue_timing'] = deepcopy(speech)
        result['target_duration_ms'] = 4200
        self.check()
        result['target_duration_ms'] = 1500
        with self.assertRaisesRegex(ContractError, 'TIMING_CONFLICT|DURATION_OUTSIDE_AUTHORITY'):
            self.check()

    def test_explicit_timing_lock_cannot_become_delegation(self):
        self.enable()
        self.context['intent']['locks'].append({'pointer': '/base_design/target_duration_ms',
            'source_id': 'chr_0002', 'reason': 'Exact authored duration.'})
        with self.assertRaisesRegex(ContractError, 'DURATION_AUTHORITY_CONFLICT'):
            self.check()


class FrameDirectorV2Tests(unittest.TestCase):
    def setUp(self):
        self.envelope = fixture('valid-agent-envelope')
        self.intent = new_intent(fixture('valid-frame-intent'))
        result = self.envelope['result']
        self.envelope.update(schema_version='2.0.0', director_contract_version=VERSION,
                             decision_summary=result['decision_summary'])
        result.update(schema_version='2.0.0', director_contract_version=VERSION,
            negative_constraints=[], strategy='reference_guided_generation', intent_sha256=digest(self.intent))
        for reference in result['references']:
            reference['schema_version'] = '2.0.0'
        self.context = fixture('valid-context')
        self.context.update(context_manifest_id=result['context_manifest_id'], target_id=self.intent['frame_id'],
                            revision=result['revision'])

    def check(self):
        result = self.envelope['result']
        validate_direction(self.envelope, intent=self.intent, context=self.context,
            decision_id=result['decision_id'], binding_ids=[ref['binding_id'] for ref in result['references']],
            director_contract_version=VERSION)

    def test_visible_variants_are_the_director_decision(self):
        result = self.envelope['result']
        result['visible_variant_ids'] = list(result.get('visible_variant_ids') or []) + ['director_chosen_variant']
        self.check()

    def test_new_strategy_and_reference_semantics_preserve_narrative_lock(self):
        result = self.envelope['result']
        result['references'][0].update(preserve=['wardrobe'], allow_change=['gaze'], exclude_inheritance=['pose'])
        self.check()
        result['shot']['action'] = 'Conceal the key before its authorized event.'
        with self.assertRaisesRegex(ContractError, 'LOCKED_FIELD'):
            self.check()

    def test_edit_reuse_and_variation_use_existing_operations(self):
        result = self.envelope['result']
        for operation, strategy in [('edit', 'edit_existing_frame'), ('edit', 'angle_variation'),
                                    ('edit', 'state_variation'), ('reuse', 'reuse_accepted_frame')]:
            result.update(operation=operation, strategy=strategy, base_artifact_id=result['references'][0]['artifact_id'])
            if operation == 'reuse':
                result['change'] = []
            with self.subTest(strategy=strategy):
                self.check()
        result['strategy'] = 'new_generation'
        with self.assertRaisesRegex(ContractError, 'STRATEGY_OPERATION_CONFLICT'):
            self.check()


class CoverageVersionRecoveryTests(unittest.TestCase):
    def test_fresh_coverage_and_saved_request_keep_explicit_version(self):
        legacy = production_tests.ProductionAuthoringTests()
        legacy.setUp()
        response = legacy.response()
        args = deepcopy(legacy.args)
        args['runtime_context']['director_contract_version'] = VERSION
        prepared = prepare_production_authoring(**args)
        result = response['result']
        result.update(schema_version='2.0.0', director_contract_version=VERSION)
        result['frame_intents'] = [new_intent(row) for row in result['frame_intents']]
        raw = json.dumps(response)
        receipt = accept_production_authoring(prepared=prepared, raw_response=raw)
        self.assertEqual(receipt['status'], 'accepted', receipt['diagnostic'])
        restored = json.loads(json.dumps(prepared))
        self.assertEqual(accept_production_authoring(prepared=restored, raw_response=raw), receipt)
        self.assertEqual(receipt['result']['director_contract_version'], VERSION)
        restored['task']['runtime_context'].pop('director_contract_version')
        restored['request_sha256'] = digest({k: v for k, v in restored.items() if k != 'request_sha256'})
        self.assertEqual(accept_production_authoring(prepared=restored, raw_response=raw)['diagnostic']['code'],
                         'DIRECTOR_CONTRACT_MISMATCH')
        legacy_prepared = legacy.prepared()
        self.assertEqual(accept_production_authoring(prepared=legacy_prepared, raw_response=raw)['status'], 'rejected')


if __name__ == '__main__':
    unittest.main()
