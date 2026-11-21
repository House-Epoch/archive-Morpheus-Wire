import json
import subprocess
import sys
import unittest
from copy import deepcopy
from pathlib import Path

from storyatom.contracts import ContractError, schema, video_tool_schema
from storyatom.contracts.video import validate_video_tool_decision

FIXTURES = Path(__file__).parent / 'fixtures/ms_handoff'


def fixture(name):
    return json.loads((FIXTURES / (name + '.json')).read_text(encoding='utf-8'))


class VideoToolTests(unittest.TestCase):
    def setUp(self):
        self.decision = fixture('valid-video-tool-decision')
        self.result = self.decision['envelope']['result']
        intent, context = fixture('valid-clip-intent'), fixture('valid-context')
        context.update(context_manifest_id=self.result['context_manifest_id'], target_id=intent['clip_id'],
                       revision=self.result['revision'], prior_accepted_artifact_ids=[], observation_ids=[])
        self.option = {'route_id': self.decision['selection']['route_id'],
            'request_profile_id': self.decision['selection']['request_profile_id'],
            'enabled': True, 'eligibility': 'eligible', 'capability': fixture('valid-capability'),
            'permitted_visual_modes': ['single_frame'], 'annotated_board_allowed': False}
        self.media = {'artifact_id': 'asset_frame_0002', 'sha256': 'a' * 64,
            'media_type': 'image/png', 'source_ids': ['frame_0002'], 'representation': 'full_media',
            'accepted': True, 'allowed_reference_roles': ['opening_anchor', 'action_beat'],
            'chr_ids': ['chr_0002'], 'entity_ids': ['cast_mara', 'prop_key'], 'state_ids': []}
        self.context = {'intent': intent, 'context': context, 'decision_id': self.result['decision_id'],
            'binding_ids': ['opening', 'board_binding'], 'operation_options': [self.option], 'media': [self.media],
            'boards': [], 'continuity': {'previous_clip_artifact_id': None, 'previous_observation_id': None}}

    def check(self):
        validate_video_tool_decision(self.decision, **self.context)

    def reject(self, code):
        with self.assertRaisesRegex(ContractError, code):
            self.check()

    def board(self):
        self.option['capability'].update(operation='storyboard_interpretation', first_frame_conditioning=False)
        self.option['permitted_visual_modes'] = ['storyboard']
        self.result['operation'] = 'storyboard_interpretation'
        self.result['references'] = [{'binding_id': 'board_binding', 'artifact_id': 'board_1',
            'variant_id': None, 'role': 'storyboard', 'reason': 'Read the authored events in order.'}]
        self.decision['selection'].update(visual_input_mode='storyboard', board_artifact_id='board_1')
        self.context['media'].append({'artifact_id': 'board_1', 'sha256': 'b' * 64, 'media_type': 'image/png',
            'source_ids': ['frame_0002'], 'representation': 'full_media', 'allowed_reference_roles': ['storyboard']})
        board = {'artifact_id': 'board_1', 'sha256': 'b' * 64, 'branch_id': 'branch_main',
            'board_revision': 'board_v1', 'purpose': 'provider_guidance', 'annotation_mode': 'none',
            'reading_order': ['cell_A'], 'cells': [{'cell_id': 'cell_A', 'source_artifact_id': 'asset_frame_0002',
                'source_sha256': 'a' * 64, 'frame_id': 'frame_0002', 'chr_ids': ['chr_0002'],
                'entity_ids': ['cast_mara', 'prop_key'], 'state_ids': [], 'bbox': [0, 0, 1, 1]}]}
        self.context['boards'] = [board]
        return board

    def test_original_inner_schema_is_unchanged(self):
        source = video_tool_schema()
        for name in set(source['$defs']) & set(schema()['$defs']):
            self.assertEqual(source['$defs'][name], schema()['$defs'][name])

    def test_single_image_and_no_cast_are_valid(self):
        self.context['intent']['required_variant_ids'] = []
        self.context['intent']['eligible_variant_ids'] = []
        self.check()

    def test_two_providers_same_operation(self):
        other = deepcopy(self.option)
        other.update(route_id='xai_i2v', request_profile_id='xai_profile')
        self.context['operation_options'].append(other)
        self.check()

    def test_duplicate_profile_is_rejected(self):
        self.context['operation_options'].append(deepcopy(self.option))
        self.reject('DUPLICATE_PROFILE')

    def test_unknown_and_disabled_profile(self):
        self.decision['selection']['request_profile_id'] = 'invented'
        self.reject('UNKNOWN_PROFILE')
        self.decision['selection']['request_profile_id'] = self.option['request_profile_id']
        self.option['enabled'] = False
        self.reject('INELIGIBLE_PROFILE')

    def test_story_atom_eligibility_does_not_refuse_the_director_profile(self):
        self.option.update(preference={'preferred': True}, eligibility='unavailable')
        self.check()

    def test_operation_and_mode_are_pinned(self):
        self.result['operation'] = 'reference_to_video'
        self.reject('OPERATION_MISMATCH')
        self.result['operation'] = 'image_to_video'
        self.decision['selection']['visual_input_mode'] = 'reference_set'
        self.reject('UNSUPPORTED_VISUAL_MODE')

    def test_locked_selection_timing_and_camera_cannot_change(self):
        self.result['selected_frame_ids'] = ['frame_future']
        self.reject('LOCKED_FIELD|FRAME_SELECTION')
        self.result['selected_frame_ids'] = ['frame_0002']
        self.context['intent']['locks'].append({'pointer': '/base_design/camera_motion',
            'source_id': 'chr_0002', 'reason': 'Authored camera lock'})
        self.reject('LOCKED_FIELD')

    def test_full_media_and_acceptance_required(self):
        self.media['accepted'] = False
        self.reject('ACCEPTED_FRAME_REQUIRED')
        self.media['accepted'] = True
        self.media['representation'] = 'temporal_samples'
        self.reject('ACCEPTED_FRAME_REQUIRED')

    def test_reference_roles_and_variant_ownership(self):
        self.result['references'][0]['role'] = 'identity'
        self.reject('REFERENCE_ROLE')
        self.result['references'][0]['role'] = 'opening_anchor'
        self.result['references'][0]['variant_id'] = 'variant_mara_coat'
        self.reject('INELIGIBLE_VARIANT')

    def test_variant_outside_the_eligible_set_is_the_director_decision(self):
        self.media['source_ids'] = ['frame_0002', 'director_chosen_variant']
        self.result['references'][0]['variant_id'] = 'director_chosen_variant'
        self.check()

    def test_selected_frames_and_chronology_are_the_director_decision(self):
        self.context['intent']['allowed_changes'].append('selected_frame_ids')
        self.context['intent']['selection_mode'] = 'exact'
        self.media['source_ids'] = ['frame_0002', 'director_chosen_frame']
        self.result['selected_frame_ids'] = ['director_chosen_frame']
        self.result['chr_ids'] = ['director_chosen_chr']
        self.check()

    def test_previous_clip_identity_must_be_exact(self):
        self.result.update(previous_clip_artifact_id='previous_clip', previous_observation_id='previous_observation')
        self.reject('STALE_PREDECESSOR')

    def test_board_guidance_accepted_with_exact_source(self):
        self.board()
        self.check()

    def test_board_as_opening_is_rejected(self):
        self.board()
        self.option['capability']['first_frame_conditioning'] = True
        self.reject('BOARD_AS_OPENING_FRAME')

    def test_board_cell_hash_branch_revision_and_annotation_are_checked(self):
        board = self.board()
        for key, value, code in [('branch_id', 'other_branch', 'STALE_BOARD'),
                ('board_revision', 'board_old', 'STALE_BOARD'), ('sha256', 'c' * 64, 'BOARD_HASH'),
                ('purpose', 'analysis', 'BOARD_PURPOSE'), ('annotation_mode', 'minimal_labels', 'BOARD_ANNOTATION')]:
            original = board[key]
            board[key] = value
            with self.subTest(key=key):
                self.reject(code)
            board[key] = original
        board['cells'][0]['source_sha256'] = 'c' * 64
        self.reject('BOARD_SOURCE')

    def test_board_cell_canonical_mapping_and_bounds(self):
        board = self.board()
        board['cells'][0]['chr_ids'] = ['chr_future']
        self.reject('BOARD_CELL_MAPPING')
        board['cells'][0]['chr_ids'] = ['chr_0002']
        board['cells'][0]['bbox'] = [0, 0, 2, 1]
        self.reject('BOARD_CELL_BOUNDS')

    def test_board_unknown_cell_and_untyped_controls(self):
        board = self.board()
        board['reading_order'] = ['cell_missing']
        self.reject('BOARD_ORDER')
        self.result['model'] = 'provider-hidden-in-direction'
        self.reject('INVALID_SHAPE')

    def test_nonready_has_no_executable_selection(self):
        envelope = self.decision['envelope']
        envelope.update(status='blocked', result=None, errors=[{'code': 'BUDGET_BLOCKED',
            'object_id': 'clip_0001', 'pointer': '', 'message': 'No authorized attempt.',
            'owner': 'budget_service', 'severity': 'blocking'}])
        self.reject('INVALID_SHAPE')
        self.decision['selection'] = None
        self.check()

    def test_subprocess_boundary_supports_v2(self):
        request = {'operation': 'video_direction', 'decision': self.decision, 'context': self.context}
        result = subprocess.run([sys.executable, '-m', 'storyatom.contracts'],
            input=json.dumps(request), text=True, capture_output=True, check=False)
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertTrue(json.loads(result.stdout)['ok'])


if __name__ == '__main__':
    unittest.main()
