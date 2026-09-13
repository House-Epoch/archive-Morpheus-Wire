"""Opt-in cache layout keeps growing media out of the semantic prefix."""
from copy import deepcopy
import json
import hashlib
import unittest

from pipeline.directing.director_cache import (
    CACHE_LAYOUT, cached_scene_body, cached_story_body, director_user_content,
    live_call_from_user_content, live_director_call,
)


def task():
    return {'PROJECT': {'project_id': 'project-1'},
            'CALL': {'prompt_release': 'fixture-release',
                     'context_manifest': {'revision': {'story_revision': 'story-1'}}},
            'STORY_SLICE': {'cached_story_context': {
                'source_text': 'Full source, retained.', 'authoring_revision': 'story-1',
                'authored_sources': [{'cid': 'chr_0001', 'text': 'Ren arrives.'}],
                'complete_chronology_ids': ['chr_0001']}},
            'CATALOG': {'entries': [{'entity_id': 'state_ren_work', 'artifact_id': 'image-1'}]},
            'LOOK': {'snapshot': {'snapshot_id': 'look-1', 'look_revision': 'r1'}},
            'TARGET_FRAME': {'intent': {'frame_id': 'frame-1', 'chr_ids': ['chr_0001']}},
            'BOARDS': {'last_frame': None}}


def encoded(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(',', ':'), allow_nan=False)


class DirectorCacheLayoutTests(unittest.TestCase):
    def test_graph_v2_rules_do_not_require_viewer(self):
        value = task()
        legacy = cached_story_body(value)['graph_reading_rules']
        value['STORY_SLICE']['cached_story_context']['graph_contract'] = 'storyatom.graph/v2'
        current = cached_story_body(value)['graph_reading_rules']
        self.assertNotIn('Viewer', current)
        self.assertIn('canonical graph truth wins', current)
        self.assertIn('Viewer disclosures', legacy)  # Historical paid transport stays exact.

    def test_legacy_layout_retains_the_exact_old_three_blocks(self):
        value = task()
        expected = [{'type': 'text', 'text': encoded(part)} for part in (
            {'CACHED_STORY_CONTEXT': cached_story_body(value)},
            {'CACHED_SCENE_CONTEXT': cached_scene_body(value)},
            {'LIVE_DIRECTOR_CALL': live_director_call(value)})]
        self.assertEqual(director_user_content(value), expected)

    def test_legacy_fixture_matches_frozen_baseline_transport_bytes(self):
        digest = hashlib.sha256(encoded(director_user_content(task())).encode()).hexdigest()
        self.assertEqual(digest, 'c7784f6d52c82591a9c0993d6bb062ef5cb312ab620b49a124f8b69aebcb2d51')

    def test_legacy_catalog_mutation_demonstrates_the_existing_prefix_problem(self):
        value = task(); before = director_user_content(value)[0]
        value['CATALOG']['entries'].append({'entity_id': 'prop_parcel', 'artifact_id': 'image-2'})
        self.assertNotEqual(director_user_content(value)[0], before)

    def test_v2_catalog_growth_does_not_change_the_story_or_look_prefix(self):
        value = task(); value['CALL']['context_layout'] = CACHE_LAYOUT
        before = director_user_content(value)
        value['CATALOG']['entries'].append({'entity_id': 'prop_parcel', 'artifact_id': 'image-2'})
        after = director_user_content(value)
        self.assertEqual(before[:3], after[:3])
        self.assertNotEqual(before[3], after[3])
        self.assertEqual(json.loads(after[3]['text'])['CACHED_MEDIA_CATALOG'], value['CATALOG'])

    def test_live_frame_and_board_changes_leave_the_semantic_prefix_unchanged(self):
        value = task(); value['CALL']['context_layout'] = CACHE_LAYOUT
        before = director_user_content(value)
        value['TARGET_FRAME']['intent']['frame_id'] = 'frame-2'
        value['BOARDS']['last_frame'] = 'image-1'
        after = director_user_content(value)
        self.assertEqual(before[:4], after[:4])
        self.assertNotEqual(before[4], after[4])

    def test_real_story_changes_invalidate_the_prefix(self):
        value = task(); value['CALL']['context_layout'] = CACHE_LAYOUT
        before = director_user_content(value)[0]
        value['STORY_SLICE']['cached_story_context']['authored_sources'][0]['text'] = 'Ren leaves.'
        self.assertNotEqual(director_user_content(value)[0], before)

    def test_v2_retains_full_story_and_catalog_without_mutating_the_task(self):
        value = task(); value['CALL']['context_layout'] = CACHE_LAYOUT
        before = deepcopy(value); content = director_user_content(value)
        self.assertEqual(value, before)
        first = json.loads(content[0]['text'])['CACHED_STORY_CONTEXT']
        self.assertNotIn('CATALOG', first)
        self.assertEqual(first['story']['source_text'], 'Full source, retained.')
        self.assertEqual(first['story']['authored_sources'], value['STORY_SLICE']['cached_story_context']['authored_sources'])
        self.assertEqual(live_call_from_user_content(content), live_director_call(value))

    def test_unknown_layout_fails_instead_of_reinterpreting_a_saved_request(self):
        value = task(); value['CALL']['context_layout'] = 'future-layout'
        with self.assertRaisesRegex(ValueError, 'Unsupported saved'):
            director_user_content(value)

    def test_scene_free_task_does_not_manufacture_scene_or_beat_ids(self):
        value = task(); value['CALL']['context_layout'] = CACHE_LAYOUT; value.pop('LOOK')
        content = director_user_content(value)
        scene = json.loads(content[1]['text'])['CACHED_SCENE_CONTEXT']
        self.assertIsNone(scene['scene_id'])
        self.assertEqual(live_call_from_user_content(content)['TARGET_SLICE']['beat_ids'], [])

    def test_explicit_none_retains_legacy_layout(self):
        value = task(); expected = director_user_content(value)
        value['CALL']['context_layout'] = None
        # CALL changes only the live request, not the historical prefix layout.
        self.assertEqual(director_user_content(value)[:2], expected[:2])
        self.assertEqual(len(director_user_content(value)), 3)


if __name__ == '__main__':
    unittest.main()
