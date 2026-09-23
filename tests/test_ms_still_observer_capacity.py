"""Exact preparation/observation count boundaries; synthetic cloud, no paid calls."""
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from pipeline.directing import runtime as runtime_module
from pipeline.directing.media import ImageSelection, prepare_image_director
from pipeline.directing.observer import (
    preflight_still_observer_capacity,
    prepare_observer,
)
from pipeline.directing.prompts import DirectorInputError
from pipeline.directing.video_samples import VideoEvidenceLimits
from pipeline.production.board import canonical
from tests.test_ms_director_media import LIMITS, args, pixels, setup_inputs
from tests.test_ms_director_runtime import setup_runtime


async def prepared_context(count):
    db, cloud, _, previous, observation, task = await setup_inputs()
    options = args(db, cloud, previous, observation, task)
    limits = VideoEvidenceLimits(replace(LIMITS, max_images=14))
    options['limits'] = limits.images
    for index in range(1, count):
        image = await cloud.put(project_id='test-project', user_id=db.user,
                                content=pixels((index, index + 20, index + 40)), media_type='image/png', role='identity')
        options['selections'].append(ImageSelection(image.reference(), (f'entity_{index}',), ('identity',)))
    prepared = await prepare_image_director(**options)
    return db, cloud, previous, prepared, limits


@pytest.mark.asyncio
@pytest.mark.parametrize('count', [13, 14])
async def test_capacity_matches_actual_observer_with_prior_frame_already_in_exact_context(count):
    db, cloud, previous, prepared, limits = await prepared_context(count)
    original = prepared.record()
    assert len(prepared.attachments) == count
    assert sum(image.artifact.artifact_id == previous.artifact_id for image in prepared.attachments) == 1
    if count == 13:
        preflight_still_observer_capacity(prepared, limits=limits)
    else:
        with pytest.raises(DirectorInputError, match=r'15 image slots \(14 exact director images plus 1 generated frame\)'):
            preflight_still_observer_capacity(prepared, limits=limits)
    assert prepared.record() == original
    record = await cloud.put(project_id='test-project', user_id=db.user,
                             content=canonical(original), media_type='application/json', role='manifest')
    generated = await cloud.put(project_id='test-project', user_id=db.user,
                                content=pixels('green'), media_type='image/png', role='frame')
    observe = {'cloud': cloud, 'project_id': 'test-project', 'user_id': db.user,
               'director_input_reference': record.reference(), 'artifact_reference': generated.reference(),
               'observation_id': 'observation_target', 'limits': limits}
    if count == 13:
        observed = await prepare_observer(**observe)
        assert len(observed.attachments) == 14
        assert [image.artifact.artifact_id for image in observed.attachments] == [
            generated.artifact_id, *(image.artifact.artifact_id for image in prepared.attachments)]
    else:
        # Exercise the unchanged observer boundary as well: no paid dispatch is
        # involved in either builder, and the new preflight predicts this error.
        with pytest.raises(DirectorInputError, match='Observer image count exceeded'):
            await prepare_observer(**observe)


def test_capacity_uses_authorized_observer_limit_and_same_artifact_identity_deduplication():
    images = tuple(SimpleNamespace(artifact=SimpleNamespace(artifact_id=f'image-{index}'), content=b'pixels') for index in range(4))
    prepared = SimpleNamespace(attachments=(*images, images[0]),
                               assembled=SimpleNamespace(task_json='{"CALL": {}}'))
    limits = VideoEvidenceLimits(replace(LIMITS, max_images=5))
    preflight_still_observer_capacity(prepared, limits=limits)
    with pytest.raises(DirectorInputError, match='authorized observer limit is 4'):
        preflight_still_observer_capacity(prepared, limits=replace(limits, images=replace(limits.images, max_images=4)))


def lane_runtime(prepared, limits, stage='frames'):
    runtime, _, _, _ = setup_runtime()
    target_key = 'frame_id' if stage == 'frames' else 'clip_id'
    state = {'lane': {'intent_reference': {}}, 'revision_stamp': {'board_revision': 'board-1'},
             'slots': [{target_key: 'target-1', 'accepted_take_id': None}]}
    runtime.context.update(refs={'coverage' if stage == 'frames' else 'clip_lane': {}}, usage_job_id=str(uuid4()))
    runtime.board = runtime.clips = SimpleNamespace(snapshot=AsyncMock(return_value=state))
    runtime._review = AsyncMock(return_value=None)
    runtime.read = AsyncMock(return_value={'frame_intents' if stage == 'frames' else 'clip_intents': [{target_key: 'target-1'}]})
    runtime._prepare_target = AsyncMock(return_value=prepared)
    # Capacity tests isolate the input builder; projection recovery is covered
    # separately using the real persisted request and restore operation.
    runtime._restore_clip_director_input = AsyncMock(return_value=prepared)
    runtime._restore_frame_director_input = AsyncMock(return_value=prepared)
    runtime.put = AsyncMock(return_value={'artifact_id': 'exact-input'})
    runtime.attempt_id = AsyncMock(return_value=str(uuid4()))
    runtime._attempt_exists = AsyncMock(return_value=False)
    runtime.limits = limits
    runtime.config = {}
    runtime.directors = {stage: SimpleNamespace(reserve=AsyncMock(), execute=AsyncMock(return_value={
        'status': 'awaiting_provider'}))}
    runtime.renderers = {stage: SimpleNamespace(reserve=AsyncMock(), execute=AsyncMock())}
    runtime.observer = SimpleNamespace(reserve=AsyncMock(), execute=AsyncMock())
    runtime._pending = AsyncMock(return_value={'status': 'awaiting_provider'})
    return runtime


@pytest.mark.asyncio
@pytest.mark.parametrize('count', [13, 14])
@pytest.mark.skip(reason='Legacy slot-based frame lane was replaced by the selected-moment turn runtime.')
async def test_frame_preflight_runs_after_exact_preparation_and_before_any_paid_reservation(monkeypatch, count):
    _, _, _, prepared, limits = await prepared_context(count)
    runtime = lane_runtime(prepared, limits)
    monkeypatch.setattr(runtime_module, 'director_route', lambda _: object())
    if count == 14:
        with pytest.raises(DirectorInputError, match='sufficient observer capacity before generation'):
            await runtime.execute_lane('frames')
        runtime.put.assert_not_awaited()
        runtime.attempt_id.assert_awaited_once_with(
            'target-1', 'director', {'board_revision': 'board-1'})
        runtime._attempt_exists.assert_awaited_once_with(
            runtime.attempt_id.return_value)
        runtime.directors['frames'].reserve.assert_not_awaited()
        runtime.directors['frames'].execute.assert_not_awaited()
    else:
        result = await runtime.execute_lane('frames')
        assert result['status'] == 'awaiting_provider'
        runtime.put.assert_awaited_once_with(prepared.record())
        runtime.directors['frames'].reserve.assert_awaited_once()
        runtime.directors['frames'].execute.assert_awaited_once()
    runtime._prepare_target.assert_awaited_once()
    runtime.renderers['frames'].reserve.assert_not_awaited()
    runtime.renderers['frames'].execute.assert_not_awaited()
    runtime.observer.reserve.assert_not_awaited()
    runtime.observer.execute.assert_not_awaited()


@pytest.mark.asyncio
async def test_video_requires_completed_frames_before_clip_snapshot_or_provider_calls():
    runtime, _, _, _ = setup_runtime()
    runtime.context.update(refs={'clip_lane': {'artifact_id': 'clip-lane'}},
        revision_stamp={'board_revision': 'board-1'})
    runtime.board.director_moment_snapshot = AsyncMock(return_value={
        'revision_stamp': {'board_revision': 'board-1'}, 'finished': None, 'moments': []})
    runtime.clips = SimpleNamespace(snapshot=AsyncMock(side_effect=AssertionError(
        'clip snapshot must wait for completed frame moments')))
    runtime._prepare_target = AsyncMock(side_effect=AssertionError('provider preparation must not run'))
    runtime.put = AsyncMock(side_effect=AssertionError('provider dispatch must not run'))
    with pytest.raises(DirectorInputError, match='finished Frame Director sequence'):
        await runtime.execute_lane('clips')
    runtime.board.director_moment_snapshot.assert_awaited_once()
    runtime.clips.snapshot.assert_not_awaited()
    runtime._prepare_target.assert_not_awaited()
    runtime.put.assert_not_awaited()
