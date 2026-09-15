"""Director prompt cache layers: full graph prefix, scene look, live slice."""
from copy import deepcopy

from pipeline.directing.director_cache import (
    director_user_text_parts,
    live_director_call,
)
from tests.test_ms_director_release import task


def _frame_task(chr_ids, *, scene='scene_01', notes=None):
    value = task('image_director')
    value['PROJECT'] = {'project_id': 'test-project'}
    value['STORY_SLICE'] = {
        'scope': 'full-feature',
        'source_sha256': 'a' * 64,
        'authored_sources': [{'object_id': 'chr_0001'}, {'object_id': 'chr_0002'}],
        'authored_edges': [],
        'complete_chronology_ids': ['chr_0001', 'chr_0002'],
        'target_chr_ids': chr_ids,
        'target_slice': {'chr_ids': chr_ids, 'scene_id': scene, 'beat_ids': [], 'focus': {}},
    }
    value['CATALOG'] = {'snapshot': {'catalog_revision': 'cat_1'}}
    value['LOOK'] = {'snapshot': {'snapshot_id': 'look_1', 'scene_id': scene, 'look_revision': 'look_1'}}
    value['TARGET_FRAME'] = {
        'intent': {'frame_id': 'frame_' + chr_ids[0], 'scene_id': scene, 'chr_ids': chr_ids, 'dialogue_ids': []},
        'intent_sha256': 'b' * 64,
        'pinned_references': None,
    }
    value['CONTINUITY'] = {'previous': chr_ids[0]}
    value['USER_NOTES'] = notes or {}
    return value


def test_two_frames_share_story_and_scene_prefix():
    first = _frame_task(['chr_0001'])
    second = _frame_task(['chr_0002'])
    a, b = director_user_text_parts(first), director_user_text_parts(second)
    assert a[0] == b[0]
    assert a[1] == b[1]
    assert a[2] != b[2]
    live = live_director_call(second)
    assert live['TARGET_SLICE']['chr_ids'] == ['chr_0002']
    assert 'authored_sources' not in live
    assert 'STORY_SLICE' not in live
    assert 'CATALOG' not in live
    assert 'LOOK' not in live


def test_changed_graph_or_look_breaks_the_matching_cache_layer():
    base = _frame_task(['chr_0001'])
    other = deepcopy(base)
    other['STORY_SLICE']['authored_sources'] = [{'object_id': 'chr_0001'}, {'object_id': 'chr_0099'}]
    story_a, scene_a, live_a = director_user_text_parts(base)
    story_b, scene_b, _live_b = director_user_text_parts(other)
    assert story_a != story_b
    assert scene_a == scene_b
    shifted = deepcopy(base)
    shifted['LOOK']['snapshot']['look_revision'] = 'look_2'
    _story_c, scene_c, live_c = director_user_text_parts(shifted)
    assert scene_c != scene_a
    assert live_c == live_a


def test_frame_and_clip_assignment_preserve_source_identity_without_changing_cache():
    from pipeline.directing.handoff import production_assignment
    frame = _frame_task(['chr_0001'])
    frame['TARGET_FRAME']['intent'].update(beat_ids=['beat_1'], evt_ids=['evt_1'])
    before = deepcopy(frame)
    assignment = production_assignment(frame)
    assert assignment['source'] == {'chr_ids': ['chr_0001'], 'beat_ids': ['beat_1'],
        'evt_ids': ['evt_1'], 'dialogue_ids': []}
    clip = deepcopy(frame)
    target = clip.pop('TARGET_FRAME')
    target['intent'].pop('frame_id')
    target['intent'].update(clip_id='clip_1', required_frame_ids=['frame_chr_0001'])
    clip['TARGET_CLIP'] = target
    other = production_assignment(clip)
    assert other['source'] == assignment['source']
    assert other['frame_inputs']['required_frame_ids'] == ['frame_chr_0001']
    assignment['source']['chr_ids'].append('chr_bad')
    assert frame == before


def test_new_assignment_transport_is_opt_in_for_archived_request_bytes():
    value = _frame_task(['chr_0001'])
    assert 'PRODUCTION_ASSIGNMENT' not in live_director_call(value)
    value['CALL']['production_assignment_contract'] = 'ms.production_assignment/v1'
    assert live_director_call(value)['PRODUCTION_ASSIGNMENT']['source']['chr_ids'] == ['chr_0001']
