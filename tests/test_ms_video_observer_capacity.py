"""Exact cloud preparation and real sample-plan count; no provider requests."""
import shutil
import subprocess
from dataclasses import replace
from types import SimpleNamespace

import pytest

from pipeline.directing import runtime as runtime_module
from pipeline.directing.media import ImageSelection
from pipeline.directing.observer import (
    preflight_video_observer_capacity,
    prepare_observer,
)
from pipeline.directing.prompts import DirectorInputError
from pipeline.directing.video_media import prepare_video_director
from pipeline.directing.video_samples import (
    VIDEO_OBSERVER_SAMPLE_PLAN,
    derive_video_samples,
    video_observer_sample_timestamps,
)
from tests.test_ms_director_media import pixels
from tests.test_ms_still_observer_capacity import lane_runtime
from tests.test_ms_video_media import LIMITS, setup


async def prepared_context(monkeypatch, count):
    db, cloud, _, _, _, _, options, put = await setup(monkeypatch)
    limits = replace(LIMITS, images=replace(LIMITS.images, max_images=14))
    options['limits'] = limits
    for index in range(1, count):
        image = await put(pixels((index, index + 20, index + 40)), 'identity', 'image/png')
        options['selections'].append(ImageSelection(image.reference(), (f'entity_{index}',), ('identity',)))
    prepared = await prepare_video_director(**options)
    return db, cloud, prepared, limits, put


@pytest.fixture(scope='module')
def moving_clip(tmp_path_factory):
    if not shutil.which('ffmpeg') or not shutil.which('ffprobe'):
        pytest.skip('FFmpeg required for actual temporal samples')
    path = tmp_path_factory.mktemp('observer-sample-plan') / 'moving.mp4'
    subprocess.run(['ffmpeg', '-v', 'error', '-nostdin', '-f', 'lavfi',
        '-i', 'testsrc2=size=160x90:rate=24', '-t', '5', '-c:v', 'libx264', '-pix_fmt', 'yuv420p',
        str(path)], check=True, capture_output=True, timeout=30)
    return path.read_bytes()


@pytest.mark.parametrize(('duration', 'expected'), [
    (1, (0,)), (100, (0, 50)), (400, (0, 200)), (1000, (0, 500, 800)),
    (4000, (0, 2000, 3800)), (15000, (0, 7500, 14800)),
])
def test_shared_sample_plan_preserves_exact_existing_timestamps(duration, expected):
    assert video_observer_sample_timestamps(duration) == expected
    assert len(expected) <= len(VIDEO_OBSERVER_SAMPLE_PLAN)


@pytest.mark.asyncio
@pytest.mark.parametrize('count', [11, 12])
async def test_capacity_matches_actual_cloud_video_observer_and_all_three_decoded_samples(monkeypatch, moving_clip, count):
    db, cloud, prepared, limits, put = await prepared_context(monkeypatch, count)
    original = prepared.record()
    if count == 11:
        preflight_video_observer_capacity(prepared, limits=limits)
    else:
        with pytest.raises(DirectorInputError, match=r'15 image slots \(12 exact director images plus 3 planned temporal samples\)'):
            preflight_video_observer_capacity(prepared, limits=limits)
    assert prepared.record() == original
    source = await put(moving_clip, 'clip', 'video/mp4')
    sampled = await derive_video_samples(cloud=cloud, project_id='test-project', user_id=db.user,
        reference=source.reference(), clip_id='clip_0001', timestamps_ms=video_observer_sample_timestamps(5000), limits=limits)
    samples = sampled['evidence']['samples']
    assert len({row['artifact']['artifact_id'] for row in samples}) == len(VIDEO_OBSERVER_SAMPLE_PLAN) == 3
    assert [row['timestamp_ms'] for row in samples] == [0, 2500, 4800]
    input_ref = await put(original, 'manifest')
    observe = {'cloud': cloud, 'project_id': 'test-project', 'user_id': db.user,
        'director_input_reference': input_ref.reference(), 'artifact_reference': source.reference(),
        'observation_id': 'observation_target', 'limits': limits,
        'observation_evidence_reference': sampled['manifest']}
    if count == 11:
        observed = await prepare_observer(**observe)
        assert len(observed.attachments) == 14
        assert [image.artifact.artifact_id for image in observed.attachments] == [
            *(row['artifact']['artifact_id'] for row in samples),
            *(image.artifact.artifact_id for image in prepared.attachments)]
    else:
        with pytest.raises(DirectorInputError, match='Observer image count exceeded'):
            await prepare_observer(**observe)


def test_video_capacity_counts_existing_predecessor_samples_once_and_respects_actual_executor_bounds():
    prior = tuple(SimpleNamespace(artifact=SimpleNamespace(artifact_id=f'previous-sample-{index}'), content=b'pixels') for index in range(3))
    frame = SimpleNamespace(artifact=SimpleNamespace(artifact_id='accepted-opening-frame'), content=b'frame')
    prepared = SimpleNamespace(attachments=(*prior, frame, prior[0]),
                               assembled=SimpleNamespace(task_json='{"CALL": {}}'))
    limits = replace(LIMITS, images=replace(LIMITS.images, max_images=7))
    preflight_video_observer_capacity(prepared, limits=limits)
    with pytest.raises(DirectorInputError, match='authorized observer limit is 6'):
        preflight_video_observer_capacity(prepared, limits=replace(limits, images=replace(limits.images, max_images=6)))
    with pytest.raises(DirectorInputError, match='authorized evidence limit is 2'):
        preflight_video_observer_capacity(prepared, limits=replace(limits, max_samples=2))


@pytest.mark.asyncio
@pytest.mark.parametrize(('count', 'max_samples', 'blocked'), [(11, 3, False), (12, 3, True), (11, 2, True)])
@pytest.mark.skip(reason='Legacy slot-based Video Director runtime is retired; selected-moment coverage is exercised separately.')
async def test_video_capacity_preflight_before_input_persistence_or_any_paid_reservation(monkeypatch, count, max_samples, blocked):
    _, _, prepared, limits, _ = await prepared_context(monkeypatch, count)
    runtime = lane_runtime(prepared, replace(limits, max_samples=max_samples), stage='clips')
    monkeypatch.setattr(runtime_module, 'preflight_video_renderer', lambda _: None)
    monkeypatch.setattr(runtime_module, 'director_route', lambda _: object())
    if blocked:
        with pytest.raises(DirectorInputError, match='before generation'):
            await runtime.execute_lane('clips')
        runtime.put.assert_not_awaited()
        runtime.attempt_id.assert_awaited_once_with('target-1', 'director', {'board_revision': 'board-1'})
        runtime._attempt_exists.assert_awaited_once_with(runtime.attempt_id.return_value)
        runtime.directors['clips'].reserve.assert_not_awaited()
        runtime.directors['clips'].execute.assert_not_awaited()
    else:
        assert (await runtime.execute_lane('clips'))['status'] == 'awaiting_provider'
        runtime.put.assert_awaited_once_with(prepared.record())
        runtime.directors['clips'].reserve.assert_awaited_once()
        runtime.directors['clips'].execute.assert_awaited_once()
    runtime._prepare_target.assert_awaited_once()
    runtime.renderers['clips'].reserve.assert_not_awaited()
    runtime.renderers['clips'].execute.assert_not_awaited()
    runtime.observer.reserve.assert_not_awaited()
    runtime.observer.execute.assert_not_awaited()
