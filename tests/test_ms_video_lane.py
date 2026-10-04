from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from pipeline.production.video_lane import default_video_lane, validate_default_lane


def test_higgsfield_lane_intersects_four_second_floor_with_run_fuse():
    lane = default_video_lane(run_id=str(uuid4()), revision_stamp={}, scene_id='s1',
        look={'snapshot_id': 'look'}, chronology_ids=['chr1'], minimum_duration_ms=4000,
        maximum_duration_ms=8000)
    assert lane['clip_intents'][0]['duration_authority']['minimum_ms'] == 4000
    assert lane['clip_intents'][0]['duration_authority']['maximum_ms'] == 8000
    for maximum, preferred in [(3000, 3000), (8000, 3000)]:
        with pytest.raises(ValueError, match='authorized run duration bound'):
            default_video_lane(run_id=str(uuid4()), revision_stamp={}, scene_id='s1',
                look={'snapshot_id': 'look'}, chronology_ids=['chr1'], minimum_duration_ms=4000,
                maximum_duration_ms=maximum, preferred_duration_ms=preferred)


def test_default_lane_is_run_bound_single_standalone_preferred_duration_assignment():
    run_id = str(uuid4())
    revision = {'story_revision': 'story-1', 'board_revision': 'board-2'}
    look = {'snapshot_id': 'look-1'}
    lane = default_video_lane(run_id=run_id, revision_stamp=revision, scene_id='scene-1',
        look=look, chronology_ids=['chr-2', 'chr-3', 'chr-2'], preferred_duration_ms=6000,
        brief='A quiet handoff.')
    validate_default_lane(lane, revision_stamp=revision, director_contract_version=None)
    again = default_video_lane(run_id=run_id, revision_stamp=revision, scene_id='scene-1',
        look=look, chronology_ids=['chr-2', 'chr-3', 'chr-2'], preferred_duration_ms=6000,
        brief='A quiet handoff.')
    assert lane == again
    assert len(lane['clip_intents']) == 1
    intent = lane['clip_intents'][0]
    assert intent['base_design']['target_duration_ms'] == 6000
    assert intent['duration_authority']['mode'] == 'director_selectable'
    assert intent['allowed_changes'].count('target_duration_ms') == 1
    assert intent['chr_ids'] == ['chr-2', 'chr-3']
    assert intent['brief'] == 'A quiet handoff.'


def test_default_lane_rejects_missing_accepted_chronology_before_persisting():
    with pytest.raises(ValueError, match='Story Atom chronology IDs'):
        default_video_lane(run_id=str(uuid4()), revision_stamp={'story_revision': 'story-1'},
            scene_id='scene-1', look={'snapshot_id': 'look-1'}, chronology_ids=[])


@pytest.mark.parametrize('change', ['scene', 'duration', 'brief', 'revision', 'clip_count'])
def test_default_lane_rejects_changed_assignment_or_revision(change):
    revision = {'story_revision': 'story-1', 'board_revision': 'board-2'}
    lane = default_video_lane(run_id=str(uuid4()), revision_stamp=revision, scene_id='scene-1',
        look={'snapshot_id': 'look-1'}, chronology_ids=['chr-1'])
    broken = deepcopy(lane)
    if change == 'scene':
        broken['clip_intents'][0]['scene_id'] = ''
    elif change == 'duration':
        broken['clip_intents'][0]['base_design']['target_duration_ms'] = 9000
    elif change == 'brief':
        broken['clip_intents'][0]['brief'] = ' '
    elif change == 'revision':
        broken['revision_stamp']['board_revision'] = 'foreign'
    else:
        broken['clip_intents'].append(deepcopy(broken['clip_intents'][0]))
    with pytest.raises(ValueError):
        validate_default_lane(broken, revision_stamp=revision, director_contract_version=None)


@pytest.mark.asyncio
async def test_finished_frame_run_attaches_default_lane_once(monkeypatch):
    from pipeline.directing.runtime import DirectorRuntime
    from pipeline.production import runs as runs_module

    runtime = DirectorRuntime.__new__(DirectorRuntime)
    run_id = str(uuid4())
    runtime.identity = {'project_id': 'project', 'user_id': str(uuid4()), 'run_id': run_id}
    runtime.context = {**runtime.identity, 'context_version': 3, 'job_id': str(uuid4()),
        'fence_token': str(uuid4()), 'fence_version': 1,
        'revision_stamp': {'story_revision': 'story-1', 'board_revision': 'board-2'},
        'authorized_revision_stamp': {'story_revision': 'story-1', 'board_revision': 'board-1'},
        'plan': {'video_enabled': True, 'scene_ids': ['scene-1'], 'generated_video_ms_fuse': 10000},
        'production_guidance': {'preferred_video_duration_ms': 5000, 'video_brief': 'A short reveal.'},
        'refs': {'looks': {'scene-1': {'artifact_id': 'look-reference'}}}}
    runtime.read = AsyncMock(return_value={'snapshot_id': 'look-1'})
    reference = {'artifact_id': 'lane-reference', 'sha256': 'a' * 64}
    runtime.put = AsyncMock(return_value=reference)
    runtime.client = SimpleNamespace()
    attached = AsyncMock(return_value={'version': 4})
    monkeypatch.setattr(runs_module, 'ProductionRuns', lambda _persistence: SimpleNamespace(attach=attached))

    await runtime._ensure_default_video_lane({'finished': {'frame_budget': 1}}, [
        {'chronology_context': {'chr_id': 'chr-1'}}])

    lane = runtime.put.await_args.args[0]
    assert lane['planner'] == 'morpheus.default_video_lane/v1'
    assert lane['revision_stamp'] == runtime.context['authorized_revision_stamp']
    assert lane['clip_intents'][0]['brief'] == 'A short reveal.'
    assert lane['clip_intents'][0]['chr_ids'] == ['chr-1']
    assert attached.await_args.kwargs['expected_version'] == 3
    assert attached.await_args.kwargs['refs'] == {'clip_lane': reference}
    assert runtime.context['refs']['clip_lane'] == reference
    assert runtime.context['context_version'] == 4


@pytest.mark.asyncio
@pytest.mark.parametrize('fuse', [3000, 8000])
async def test_higgsfield_default_runtime_checks_floor_before_lane_persistence(monkeypatch, fuse):
    from pipeline.directing.runtime import DirectorRuntime
    from pipeline.directing.video_routes import HIGGSFIELD_SEEDANCE_IMAGE_PROFILE
    from pipeline.production import runs as runs_module

    runtime = DirectorRuntime.__new__(DirectorRuntime)
    runtime.config = {'videos': [{'request_profile_id': HIGGSFIELD_SEEDANCE_IMAGE_PROFILE}]}
    runtime.identity = {'project_id': 'project', 'user_id': str(uuid4())}
    runtime.context = {'run_id': str(uuid4()), 'context_version': 1, 'job_id': str(uuid4()),
        'fence_token': str(uuid4()), 'fence_version': 1, 'revision_stamp': {},
        'plan': {'video_enabled': True, 'scene_ids': ['scene'], 'generated_video_ms_fuse': fuse},
        'refs': {'looks': {'scene': {}}}}
    runtime.read = AsyncMock(return_value={'snapshot_id': 'look'})
    runtime.put = AsyncMock(return_value={})
    attached = AsyncMock(return_value={'version': 2})
    runtime.client = SimpleNamespace()
    monkeypatch.setattr(runs_module, 'ProductionRuns', lambda _: SimpleNamespace(attach=attached))
    if fuse < 4000:
        with pytest.raises(ValueError, match='four-second minimum'):
            await runtime._ensure_default_video_lane({'finished': {'frame_budget': 1}}, [
                {'chronology_context': {'chr_id': 'chr1'}}])
        runtime.put.assert_not_awaited()
        attached.assert_not_awaited()
    else:
        await runtime._ensure_default_video_lane({'finished': {'frame_budget': 1}}, [
            {'chronology_context': {'chr_id': 'chr1'}}])
        intent = runtime.put.await_args.args[0]['clip_intents'][0]
        assert intent['duration_authority']['minimum_ms'] == 4000
        assert intent['duration_authority']['maximum_ms'] == 8000
        assert '4 through 8 seconds' in intent['brief']
