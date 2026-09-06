import json
import unittest
from copy import deepcopy

from storyatom.contracts import ContractError, digest
from storyatom.contracts.production_authoring import production_target_context
from storyatom.contracts.clip_authoring import (
    accept_clip_authoring,
    prepare_clip_authoring,
)
from tests import test_ms_production_authoring as production_tests
from tests.test_ms_intent_authoring import fixture


class ClipAuthoringTests(unittest.TestCase):
    def setUp(self):
        basis = production_tests.ProductionAuthoringTests()
        basis.setUp()
        coverage = basis.response()['result']
        basis.clips()
        self.args = basis.args
        runtime = self.args['runtime_context']
        # Accept the complete new source-owned coverage including speech.
        coverage['frame_intents'] = [row['intent'] for row in runtime['assignment']['accepted_frames']]
        runtime.update(phase='clip_planning', plan_id='clip_plan_1', coverage_plan=coverage,
            accepted_frames=runtime['assignment']['accepted_frames'], clip_policy=runtime['assignment']['clip_policy'],
            clip_slots=[{'clip_id': 'clip_new_'+str(index), 'delivery_plan_id': 'delivery_'+str(index)} for index in range(6)])
        capability = fixture('valid-capability')
        capability['capability_revision'] = runtime['revision_stamp']['capability_revision']
        runtime['operation_options'] = [{'enabled': True, 'eligibility': 'eligible', 'capability': capability}]
        self.args['source_grid'] = runtime['source_grid']
        self.old = self.args['projected_graph']['nodes'][-1]['fields']
        # Historical W10 frame IDs are stale after new accepted coverage. Its
        # actual authored clocks remain usable without guessing a retiming.
        for row in self.old['video_clip_plan_v2']['clips']:
            row['frames'][0]['frame_id'] = 'frame_obsolete_'+str(row['sequence'])

    def prepared(self):
        return prepare_clip_authoring(**self.args)

    def plan(self):
        runtime = self.args['runtime_context']
        return deepcopy({'format': 'storyatom.clip_plan/v1', 'plan_id': runtime['plan_id'], 'revision_stamp': runtime['revision_stamp'],
            'coverage_sha256': digest(runtime['coverage_plan']), 'clips': [
                {**runtime['clip_slots'][index], 'scene_id': frame['scene_id'], 'lane_id': frame['story_time']['lane_id'],
                 'frame_ids': [frame['frame_id']], 'chr_ids': frame['chr_ids'], 'utterance_ids': frame['dialogue_ids'],
                 'target_duration_ms': 5000, 'existing_clock_id': 'clip_'+str(index), 'narrative_purpose': frame['narrative_purpose']}
                for index, frame in enumerate(runtime['coverage_plan']['frame_intents'])]})

    def accept(self, result):
        prepared = self.prepared()
        return accept_clip_authoring(prepared=prepared, raw_response=json.dumps({'request_id': prepared['request_id'],
            'status': 'ready', 'result': result, 'missing_ids': [], 'errors': [], 'decision_summary': 'Preserve coverage and clocks.'}))

    def test_new_frame_plan_rebinds_historical_clock_without_old_frame_dependency(self):
        prepared = self.prepared()
        self.assertEqual(prepared['task']['existing_clocks'][0]['original_frame_ids'], ['frame_obsolete_1'])
        self.assertEqual(self.accept(self.plan())['status'], 'accepted')

    def test_replacement_clip_authoring_cannot_reuse_stale_clock(self):
        self.args['projected_graph']['nodes'][-1]['stale'] = True
        with self.assertRaisesRegex(ContractError, 'STALE_VIDEO_CLOCK'):
            self.prepared()

    def test_clock_or_spoken_ownership_change_is_rejected(self):
        plan = self.plan()
        plan['clips'][0]['target_duration_ms'] = 6000
        self.assertEqual(self.accept(plan)['diagnostic']['code'], 'CLOCK_CHANGED')
        plan = self.plan()
        plan['clips'][0]['utterance_ids'] = []
        self.assertEqual(self.accept(plan)['diagnostic']['code'], 'CLOCK_CHANGED')

    def test_complete_frame_partition_and_chronology_preserved(self):
        plan = self.plan()
        plan['clips'].pop()
        self.assertEqual(self.accept(plan)['diagnostic']['code'], 'FRAME_PARTITION')
        plan = self.plan()
        plan['clips'][0]['chr_ids'].pop()
        self.assertEqual(self.accept(plan)['diagnostic']['code'], 'CHRONOLOGY_CHANGED')

    def performance(self):
        plan = self.plan()
        runtime = self.args['runtime_context']
        runtime.update(phase='clip_performance', clip_plan=deepcopy(plan))
        clocks = {row['clock_id']: row for row in self.prepared()['task']['existing_clocks']}
        clips = []
        for index, row in enumerate(plan['clips']):
            clip = fixture('valid-clip-intent')
            clip.update({key: row[key] for key in ['clip_id', 'delivery_plan_id', 'scene_id', 'lane_id', 'chr_ids', 'narrative_purpose']})
            clip.update(required_frame_ids=row['frame_ids'], opening_frame_id=row['frame_ids'][0], allowed_changes=runtime['clip_policy']['allowed_changes'][:])
            clip['base_design'].update(selected_frame_ids=row['frame_ids'], target_duration_ms=row['target_duration_ms'],
                dialogue_timing=clocks[row['existing_clock_id']]['dialogue_timing'])
            clip['base_design']['references'][0]['artifact_id'] = 'take_'+str(index)
            clips.append(clip)
        return {'format': 'morpheus.clip_lane/v1', 'clip_intents': clips}

    def test_performance_preserves_old_exact_milliseconds_and_plan(self):
        result = self.performance()
        self.assertEqual(self.accept(result)['status'], 'accepted')
        result['clip_intents'][0]['base_design']['dialogue_timing'][0]['end_ms'] = 2101
        self.assertEqual(self.accept(result)['diagnostic']['code'], 'CLOCK_CHANGED')

    def target_context(self):
        intent = self.performance()['clip_intents'][0]
        runtime = self.args['runtime_context']
        reference = deepcopy(runtime['source_reference'])
        reference.update(artifact_id='accepted_plan_artifact', sha256=digest(runtime['clip_plan']))
        runtime['clip_plan_reference'] = reference
        intent['locks'] = [{'pointer': '/base_design/target_duration_ms', 'source_id': runtime['clip_plan']['plan_id'],
                            'reason': 'Preserve accepted timing.'}]
        return intent

    def test_director_receives_exact_accepted_clip_plan(self):
        intent = self.target_context()
        result = production_target_context(**self.args, intent=intent)
        self.assertEqual(result['story_slice']['accepted_clip_plan']['plan'], self.args['runtime_context']['clip_plan'])
        self.assertIn('clip_plan_1', result['context_manifest']['loaded_ids'])
        self.assertIn('accepted_plan_artifact', result['context_manifest']['required_ids'])
        self.args['runtime_context']['revision_stamp']['board_revision'] = 'board_after_clip'
        production_target_context(**self.args, intent=intent)

    def test_director_rejects_changed_plan_evidence_and_target(self):
        intent = self.target_context()
        runtime = self.args['runtime_context']
        runtime['clip_plan_reference']['sha256'] = 'f' * 64
        with self.assertRaisesRegex(ContractError, 'CLIP_PLAN_HASH'):
            production_target_context(**self.args, intent=intent)
        runtime['clip_plan_reference']['sha256'] = digest(runtime['clip_plan'])
        intent['base_design']['target_duration_ms'] += 1
        with self.assertRaisesRegex(ContractError, 'CLIP_PLAN_TARGET'):
            production_target_context(**self.args, intent=intent)

    def test_plan_does_not_authorize_unknown_or_story_locks(self):
        intent = self.target_context()
        intent['locks'][0]['source_id'] = 'unknown_plan'
        with self.assertRaisesRegex(ContractError, 'UNKNOWN_SOURCE_ID'):
            production_target_context(**self.args, intent=intent)
        intent['locks'][0].update(source_id='clip_plan_1', pointer='/narrative_purpose')
        with self.assertRaisesRegex(ContractError, 'CLIP_PLAN_AUTHORITY'):
            production_target_context(**self.args, intent=intent)

    def test_director_requires_current_plan_authorization_and_reference(self):
        intent = self.target_context()
        runtime = self.args['runtime_context']
        runtime['clip_plan']['revision_stamp']['budget_revision'] = 'another_budget'
        runtime['clip_plan_reference']['sha256'] = digest(runtime['clip_plan'])
        with self.assertRaisesRegex(ContractError, 'STALE_CONTEXT'):
            production_target_context(**self.args, intent=intent)
        del runtime['clip_plan_reference']
        with self.assertRaisesRegex(ContractError, 'CLIP_PLAN_REQUIRED'):
            production_target_context(**self.args, intent=intent)

    def test_performance_cannot_expand_rendering_authority_or_invent_media(self):
        result = self.performance()
        result['clip_intents'][0]['allowed_changes'].append('target_duration_ms')
        self.assertEqual(self.accept(result)['diagnostic']['code'], 'DIRECTOR_POLICY_CHANGED')
        result = self.performance()
        result['clip_intents'][0]['base_design']['references'][0]['artifact_id'] = 'invented_take'
        self.assertEqual(self.accept(result)['diagnostic']['code'], 'UNKNOWN_SOURCE_ID')

    def test_performance_can_bind_exact_preceding_accepted_frame_for_continuity(self):
        result = self.performance()
        previous = deepcopy(result['clip_intents'][0]['base_design']['references'][0])
        previous.update(binding_id='prior_context', role='previous_frame')
        result['clip_intents'][1]['base_design']['references'].append(previous)
        self.assertEqual(self.accept(result)['status'], 'accepted')
        previous['role'] = 'opening_anchor'
        self.assertEqual(self.accept(result)['diagnostic']['code'], 'UNKNOWN_SOURCE_ID')
        previous.update(role='previous_frame', artifact_id='take_2')
        self.assertEqual(self.accept(result)['diagnostic']['code'], 'UNKNOWN_SOURCE_ID')
        previous['artifact_id'] = 'unknown'
        self.assertEqual(self.accept(result)['diagnostic']['code'], 'UNKNOWN_SOURCE_ID')

    def test_first_clip_cannot_invent_a_previous_frame(self):
        result = self.performance()
        reference = deepcopy(result['clip_intents'][0]['base_design']['references'][0])
        reference.update(binding_id='future_context', role='previous_frame', artifact_id='take_1')
        result['clip_intents'][0]['base_design']['references'].append(reference)
        self.assertEqual(self.accept(result)['diagnostic']['code'], 'UNKNOWN_SOURCE_ID')

    def test_new_untimed_speech_is_owned_not_mechanically_retimed(self):
        self.args['projected_graph']['nodes'].pop()
        plan = self.plan()
        for clip in plan['clips']:
            clip['existing_clock_id'] = None
            clip['target_duration_ms'] = 4500
        self.assertEqual(self.accept(plan)['status'], 'accepted')
        # Without old clocks the planner owns new duration. Source words/speaker
        # and complete utterance assignment remain pinned, not word-count guesses.
        plan['clips'][0]['utterance_ids'] = []
        self.assertEqual(self.accept(plan)['diagnostic']['code'], 'DIALOGUE_COVERAGE_INCOMPLETE')

    def test_invalid_response_remains_auditable(self):
        raw = '{bad'
        result = accept_clip_authoring(prepared=self.prepared(), raw_response=raw)
        self.assertEqual(result['status'], 'rejected')
        self.assertEqual(result['raw_response'], raw)
