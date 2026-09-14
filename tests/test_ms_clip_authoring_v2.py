"""Fresh v2 authoring uses existing source, clock, and accepted-frame checks."""
import json
import unittest
from copy import deepcopy

from storyatom.contracts import ContractError, digest, validate
from storyatom.contracts.director_semantics import VERSION
from storyatom.contracts.clip_authoring import prepare_clip_authoring, accept_clip_authoring
from storyatom.contracts.production_authoring import production_target_context
from tests import test_ms_clip_authoring as legacy_tests
from tests.test_ms_director_duration_v2 import new_intent


class ClipAuthoringV2Tests(unittest.TestCase):
    def setUp(self):
        old = legacy_tests.ClipAuthoringTests()
        old.setUp()
        self.plan = old.plan()
        self.lane = old.performance()
        self.args = deepcopy(old.args)
        runtime = self.args['runtime_context']
        runtime['director_contract_version'] = VERSION
        coverage = runtime['coverage_plan']
        coverage.update(schema_version='2.0.0', director_contract_version=VERSION)
        coverage['frame_intents'] = [new_intent(row) for row in coverage['frame_intents']]
        for accepted, intent in zip(runtime['accepted_frames'], coverage['frame_intents'], strict=True):
            accepted['intent'] = deepcopy(intent)
        self.plan.update(format='storyatom.clip_plan/v2', director_contract_version=VERSION,
                         coverage_sha256=digest(coverage))
        for row in self.plan['clips']:
            row['duration_authority'] = {'mode': 'fixed', 'fixed_ms': 5000, 'minimum_ms': 5000,
                'maximum_ms': 5000, 'locked_dialogue_ms': 2800}
        self.lane.update(format='morpheus.clip_lane/v2', director_contract_version=VERSION)
        self.lane['clip_intents'] = [new_intent(row) for row in self.lane['clip_intents']]
        for row, planned in zip(self.lane['clip_intents'], self.plan['clips'], strict=True):
            row['duration_authority'] = deepcopy(planned['duration_authority'])
            row['allowed_changes'] = [key for key in row['allowed_changes'] if key != 'target_duration_ms']
        runtime.update(phase='clip_planning', clip_plan=deepcopy(self.plan))

    def accept(self, result):
        prepared = prepare_clip_authoring(**self.args)
        response = json.dumps({'request_id': prepared['request_id'], 'status': 'ready',
            'result': result, 'missing_ids': [], 'errors': [], 'decision_summary': 'Preserve narrative authority.'})
        return prepared, response, accept_clip_authoring(prepared=prepared, raw_response=response)

    def test_fixed_plan_and_performance_accept_without_upgrading_old_clocks(self):
        _, _, receipt = self.accept(self.plan)
        self.assertEqual(receipt['status'], 'accepted', receipt['diagnostic'])
        self.args['runtime_context']['phase'] = 'clip_performance'
        prepared, raw, receipt = self.accept(self.lane)
        self.assertEqual(receipt['status'], 'accepted', receipt['diagnostic'])
        restored = json.loads(json.dumps(prepared))
        self.assertEqual(accept_clip_authoring(prepared=restored, raw_response=raw), receipt)
        self.assertEqual(restored['director_contract_version'], VERSION)

    def test_existing_clock_cannot_become_selectable(self):
        self.plan['clips'][0]['duration_authority'].update(mode='director_selectable', fixed_ms=None, minimum_ms=3000)
        _, _, receipt = self.accept(self.plan)
        self.assertEqual(receipt['diagnostic']['code'], 'CLOCK_CHANGED')

    def test_performance_cannot_change_planner_envelope(self):
        self.args['runtime_context']['phase'] = 'clip_performance'
        self.lane['clip_intents'][0]['duration_authority']['locked_dialogue_ms'] = 3000
        _, _, receipt = self.accept(self.lane)
        self.assertEqual(receipt['diagnostic']['code'], 'DURATION_AUTHORITY_CHANGED')

    def test_performance_rejects_frame_id_as_lock_authority(self):
        self.args['runtime_context']['phase'] = 'clip_performance'
        self.lane['clip_intents'][0]['locks'] = [{
            'pointer': '/base_design/selected_frame_ids',
            'source_id': 'frame_scene_0001_001',
            'reason': 'Accepted opening frame is the current media binding.',
        }]
        _, _, receipt = self.accept(self.lane)
        self.assertEqual(receipt['diagnostic'], {'code': 'UNKNOWN_SOURCE_ID', 'pointer': '/locks'})

    def test_performance_accepts_plan_id_for_plan_owned_locks(self):
        self.args['runtime_context']['phase'] = 'clip_performance'
        plan_id = self.args['runtime_context']['clip_plan']['plan_id']
        self.lane['clip_intents'][0]['locks'] = [
            {'pointer': '/base_design/selected_frame_ids', 'source_id': plan_id,
             'reason': 'Preserve accepted frame selection.'},
            {'pointer': '/base_design/target_duration_ms', 'source_id': plan_id,
             'reason': 'Preserve accepted timing.'},
        ]
        _, _, receipt = self.accept(self.lane)
        self.assertEqual(receipt['status'], 'accepted', receipt['diagnostic'])

    def test_performance_rejects_duration_lock_when_delegated(self):
        runtime = self.args['runtime_context']
        old = self.args['projected_graph']['nodes'][-1]['fields']
        clock = self.plan['clips'][-1]['existing_clock_id']
        old['video_clip_plan_v2']['clips'] = [row for row in old['video_clip_plan_v2']['clips']
            if row['clip_id'] != clock]
        old['video_clip_plan_v2']['clip_count'] -= 1
        planned = self.plan['clips'][-1]
        planned.update(existing_clock_id=None, duration_authority={'mode': 'director_selectable',
            'fixed_ms': None, 'minimum_ms': 3000, 'maximum_ms': 6000, 'locked_dialogue_ms': 0})
        _, _, receipt = self.accept(self.plan)
        self.assertEqual(receipt['status'], 'accepted', receipt['diagnostic'])
        runtime.update(phase='clip_performance', clip_plan=deepcopy(self.plan))
        runtime['clip_policy']['allowed_changes'].append('target_duration_ms')
        intent = self.lane['clip_intents'][-1]
        intent['duration_authority'] = deepcopy(planned['duration_authority'])
        intent['allowed_changes'].append('target_duration_ms')
        intent['locks'] = [{'pointer': '/base_design/target_duration_ms',
            'source_id': self.plan['plan_id'], 'reason': 'Planner target duration is source-owned'}]
        _, _, receipt = self.accept(self.lane)
        self.assertEqual(receipt['diagnostic'],
                         {'code': 'DURATION_AUTHORITY_CONFLICT', 'pointer': '/duration_authority'})

    def test_copied_zero_floor_may_time_new_speech_inside_clock(self):
        intent = deepcopy(self.lane['clip_intents'][-1])
        intent['duration_authority'] = {'mode': 'director_selectable', 'fixed_ms': None,
            'minimum_ms': 3000, 'maximum_ms': 6000, 'locked_dialogue_ms': 0}
        intent['allowed_changes'] = [key for key in intent['allowed_changes'] if key != 'target_duration_ms']
        intent['allowed_changes'].append('target_duration_ms')
        intent['locks'] = [lock for lock in intent.get('locks', [])
            if lock.get('pointer') not in ('/base_design', '/base_design/target_duration_ms')]
        intent['base_design']['target_duration_ms'] = 5000
        intent['base_design']['dialogue_timing'] = [{'utterance_id': 'dlg_new', 'start_ms': 0,
            'end_ms': 2000, 'delivery': 'Hello.'}]
        validate('ClipIntentV2', intent)
        intent['base_design']['dialogue_timing'][0]['end_ms'] = 6000
        with self.assertRaisesRegex(ContractError, 'DURATION_OUTSIDE_AUTHORITY'):
            validate('ClipIntentV2', intent)

    def test_target_context_pins_exact_version_and_duration_authority(self):
        runtime = self.args['runtime_context']
        reference = deepcopy(runtime['source_reference'])
        reference.update(artifact_id='accepted_plan_artifact', sha256=digest(self.plan))
        runtime['clip_plan_reference'] = reference
        intent = self.lane['clip_intents'][0]
        context = production_target_context(**self.args, intent=intent)
        self.assertEqual(context['story_slice']['accepted_clip_plan']['plan'], self.plan)
        intent['duration_authority']['locked_dialogue_ms'] = 3000
        from storyatom.contracts import ContractError
        with self.assertRaisesRegex(ContractError, 'DURATION_AUTHORITY_CHANGED'):
            production_target_context(**self.args, intent=intent)

    def test_new_silent_plan_can_delegate_bounded_pacing(self):
        runtime = self.args['runtime_context']
        # Fixture has silent clips plus one existing dialogue clock. Remove
        # only the final silent clock to represent a newly authored interval.
        old = self.args['projected_graph']['nodes'][-1]['fields']
        clock = self.plan['clips'][-1]['existing_clock_id']
        old['video_clip_plan_v2']['clips'] = [row for row in old['video_clip_plan_v2']['clips'] if row['clip_id'] != clock]
        old['video_clip_plan_v2']['clip_count'] -= 1
        planned = self.plan['clips'][-1]
        self.assertEqual(planned['utterance_ids'], [])
        planned.update(existing_clock_id=None, duration_authority={'mode': 'director_selectable',
            'fixed_ms': None, 'minimum_ms': 3000, 'maximum_ms': 6000, 'locked_dialogue_ms': 0})
        _, _, receipt = self.accept(self.plan)
        self.assertEqual(receipt['status'], 'accepted', receipt['diagnostic'])
        runtime.update(phase='clip_performance', clip_plan=deepcopy(self.plan))
        runtime['clip_policy']['allowed_changes'].append('target_duration_ms')
        intent = self.lane['clip_intents'][-1]
        intent['duration_authority'] = deepcopy(planned['duration_authority'])
        intent['allowed_changes'].append('target_duration_ms')
        _, _, receipt = self.accept(self.lane)
        self.assertEqual(receipt['status'], 'accepted', receipt['diagnostic'])


if __name__ == '__main__':
    unittest.main()
