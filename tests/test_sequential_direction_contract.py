"""Executable policy tests; no providers, credentials, database, or fake receipts."""
from copy import deepcopy
import unittest

from pipeline.directing.sequential_contract import (
    CACHE_LAYOUT, SequentialContractError, SequentialPolicy, admit_frame_position,
    authoring_waves, remaining_frame_slots, required_visible_states,
    validate_state_reference_coverage, validate_story_completion,
)


def appearance(cast='ren', state='work', *, start=0, end=5000, visible=True):
    return {'cast_id': 'cast_'+cast, 'age_id': 'age_'+cast+'_adult',
            'base_state_id': 'state_'+cast+'_'+state if visible else None,
            'condition_state_ids': [], 'chr_id': 'chr_0001', 'lane_id': 'lane_1',
            'start_ms': start, 'end_ms': end, 'visible': visible}


def registries():
    states = {f'state_{cast}_work': {'cid': f'state_{cast}_work',
        'cast_id': f'cast_{cast}', 'age_id': f'age_{cast}_adult', 'kind': 'wardrobe',
        'lane': 'lane_1', 'applies': ['chr_0001']} for cast in ('ren', 'ada')}
    states['state_ren_wet'] = {**states['state_ren_work'], 'cid': 'state_ren_wet', 'kind': 'condition'}
    return states, {f'cast_{cast}': [f'age_{cast}_adult'] for cast in ('ren','ada')}


class SequentialPolicyTests(unittest.TestCase):
    def setUp(self):
        self.policy = SequentialPolicy(frame_budget=3, story_revision='story-1')

    def test_saved_policy_round_trip_is_exact(self):
        self.assertEqual(SequentialPolicy.from_document(self.policy.document()), self.policy)
        self.assertEqual(self.policy.context_layout, CACHE_LAYOUT)

    def test_policy_rejects_boolean_float_zero_and_string_frame_budgets(self):
        for value in (True, 3.0, 0, -1, '3'):
            with self.subTest(value=value), self.assertRaises(SequentialContractError):
                SequentialPolicy(value, 'story-1')

    def test_saved_policy_cannot_be_inferred_or_widened(self):
        for change in ({'format':'future'}, {'aspect_ratio':'9:16'},
                       {'preferred_video_resolution':'1080p'}, {'story_profile':'all-waves'}):
            value = self.policy.document(); value.update(change)
            with self.subTest(change=change), self.assertRaises(SequentialContractError):
                SequentialPolicy.from_document(value)
        value = self.policy.document(); value.pop('finishing_policy')
        with self.assertRaises(SequentialContractError):
            SequentialPolicy.from_document(value)
        value = self.policy.document(); value['wallet_ceiling'] = 10
        with self.assertRaises(SequentialContractError):
            SequentialPolicy.from_document(value)

    def test_single_pass_finishes_before_scene_construction(self):
        for freedom in ('strict','balanced','creative'):
            waves = authoring_waves(freedom=freedom, expand_prompt=False)
            self.assertEqual(waves[-1], '3.5')
            self.assertEqual(len(waves),len(set(waves)))
            self.assertTrue(all(float(w) < 4 for w in waves))
            self.assertEqual('3.2' in waves, freedom != 'strict')

    def test_expansion_is_explicit_and_strict_does_not_author_more(self):
        self.assertEqual(authoring_waves(freedom='creative',expand_prompt=True)[0],'0.5')
        for freedom, expand in (('strict',True),('unknown',False),('balanced',1)):
            with self.subTest(freedom=freedom,expand=expand),self.assertRaises(SequentialContractError):
                authoring_waves(freedom=freedom,expand_prompt=expand)

    def test_positions_are_budgeted_and_exact_reacceptance_is_idempotent(self):
        self.assertEqual(admit_frame_position(self.policy, ['frame-1'], 'frame-2'),1)
        full=['frame-1','frame-2','frame-3']
        self.assertEqual(admit_frame_position(self.policy,full,'frame-2'),0)
        with self.assertRaises(SequentialContractError):
            admit_frame_position(self.policy,full,'frame-4')

    def test_duplicate_or_over_budget_accepted_frames_are_not_hidden(self):
        for ids in (['frame-1','frame-1'],['f1','f2','f3','f4'],'frame-1'):
            with self.subTest(ids=ids),self.assertRaises(SequentialContractError):
                remaining_frame_slots(self.policy,ids)

    def test_one_frame_can_cover_multiple_events_without_padding_to_budget(self):
        validate_story_completion(policy=self.policy,accepted_frame_ids=['frame-1'],
            required_chr_ids=['chr_0001','chr_0002'],required_dialogue_ids=['spk_0001'],
            coverage={'frame-1':{'chr_ids':['chr_0001','chr_0002'],'dialogue_ids':['spk_0001']}})

    def test_missing_or_invented_coverage_cannot_complete(self):
        for events, dialogue in (([],['spk_0001']),(['chr_0001'],[]),(['chr_0001','chr_9999'],['spk_0001'])):
            with self.subTest(events=events,dialogue=dialogue),self.assertRaises(SequentialContractError):
                validate_story_completion(policy=self.policy,accepted_frame_ids=['frame-1'],
                    required_chr_ids=['chr_0001'],required_dialogue_ids=['spk_0001'],
                    coverage={'frame-1':{'chr_ids':events,'dialogue_ids':dialogue}})

    def test_unselected_frame_cannot_supply_missing_coverage(self):
        with self.assertRaises(SequentialContractError):
            validate_story_completion(policy=self.policy,accepted_frame_ids=['frame-1'],
                required_chr_ids=['chr_0001'],required_dialogue_ids=[],
                coverage={'other-frame':{'chr_ids':['chr_0001'],'dialogue_ids':[]}})

    def test_empty_story_roster_cannot_complete_by_vacuous_success(self):
        with self.assertRaises(SequentialContractError):
            validate_story_completion(policy=self.policy,accepted_frame_ids=[],
                required_chr_ids=[],required_dialogue_ids=[],coverage={})


class VisibleAppearanceTests(unittest.TestCase):
    def setUp(self):
        self.states,self.ages=registries()

    def resolve(self,rows, duration=5000):
        return required_visible_states(rows,duration_ms=duration,state_nodes=self.states,cast_ages=self.ages)

    def test_entrant_after_opening_frame_is_still_required(self):
        self.assertEqual(self.resolve([appearance(),appearance('ada',start=2500)]),
                         ('state_ren_work','state_ada_work'))

    def test_condition_overlay_is_required_alongside_wardrobe(self):
        row=appearance();row['condition_state_ids']=['state_ren_wet']
        self.assertEqual(self.resolve([row]),('state_ren_work','state_ren_wet'))

    def test_voice_only_speaker_does_not_become_an_on_screen_subject(self):
        self.assertEqual(self.resolve([appearance(),appearance('ada',visible=False)]),('state_ren_work',))

    def test_repeated_appearance_reuses_the_same_state_reference(self):
        self.assertEqual(self.resolve([appearance(end=2000),appearance(start=3000)]),('state_ren_work',))

    def test_wrong_cast_age_lane_event_and_kind_are_rejected(self):
        for field,value in (('cast_id','cast_ada'),('age_id','age_ren_child'),
                            ('lane','lane_other'),('applies',['chr_9999']),('kind','condition')):
            with self.subTest(field=field):
                original=deepcopy(self.states['state_ren_work'])
                self.states['state_ren_work'][field]=value
                with self.assertRaises(SequentialContractError):self.resolve([appearance()])
                self.states['state_ren_work']=original

    def test_age_must_belong_to_the_cast_registry(self):
        self.ages['cast_ren']=['age_ren_child']
        with self.assertRaises(SequentialContractError):self.resolve([appearance()])

    def test_missing_state_is_not_replaced_with_a_cast_portrait(self):
        del self.states['state_ren_work']
        with self.assertRaises(SequentialContractError):self.resolve([appearance()])

    def test_invalid_intervals_and_boolean_times_are_rejected(self):
        for start,end in ((-1,2000),(3000,2000),(0,6000),(0,0),(True,2000)):
            with self.subTest(start=start,end=end),self.assertRaises(SequentialContractError):
                self.resolve([appearance(start=start,end=end)])

    def test_unknown_visibility_and_voice_only_state_are_rejected(self):
        row=appearance();row['visible']='yes'
        with self.assertRaises(SequentialContractError):self.resolve([row])
        row=appearance();row['visible']=False
        with self.assertRaises(SequentialContractError):self.resolve([row])

    def test_base_is_not_a_condition_overlay(self):
        row=appearance();row['condition_state_ids']=['state_ren_work']
        with self.assertRaises(SequentialContractError):self.resolve([row])

    def test_required_reference_must_be_supplied_not_merely_in_the_catalog(self):
        required=self.resolve([appearance(),appearance('ada',start=2500)])
        with self.assertRaisesRegex(SequentialContractError,'state_ada_work'):
            validate_state_reference_coverage(required,['state_ren_work'])
        validate_state_reference_coverage(required,['state_ren_work','state_ada_work'])

    def test_generic_cast_id_does_not_satisfy_a_state_requirement(self):
        with self.assertRaises(SequentialContractError):
            validate_state_reference_coverage(['state_ren_work'],['cast_ren'])

    def test_inputs_are_not_modified(self):
        rows=[appearance()];before=deepcopy((rows,self.states,self.ages))
        self.resolve(rows)
        self.assertEqual((rows,self.states,self.ages),before)


if __name__ == '__main__':
    unittest.main()
