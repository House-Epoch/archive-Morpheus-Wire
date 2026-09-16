"""Exact original byte accounting plus worst-case allowed future image headroom."""
from dataclasses import replace
from types import SimpleNamespace

import pytest

from pipeline.directing import runtime as runtime_module
from pipeline.directing.media import DirectorMediaLimits
from pipeline.directing.observer import (
    preflight_still_observer_capacity,
    preflight_video_observer_capacity,
)
from pipeline.directing.prompts import DirectorInputError
from pipeline.directing.video_samples import VideoEvidenceLimits
from tests.test_ms_still_observer_capacity import lane_runtime
from tests.test_ms_still_observer_capacity import prepared_context as still_context
from tests.test_ms_video_observer_capacity import prepared_context as clip_context


@pytest.mark.asyncio
@pytest.mark.parametrize('stage', ['frames', 'clips'])
@pytest.mark.parametrize('headroom_delta', [-1, 0, 1])
async def test_exact_cloud_original_bytes_and_complete_allowed_output_headroom(monkeypatch, stage, headroom_delta):
    if stage == 'frames':
        _, _, _, prepared, limits = await still_context(4)
        preflight, count = preflight_still_observer_capacity, 1
    else:
        _, _, prepared, limits, _ = await clip_context(monkeypatch, 4)
        preflight, count = preflight_video_observer_capacity, 3
    original = prepared.record()
    pixels = tuple(image.content for image in prepared.attachments)
    source_bytes = sum(map(len, pixels))
    required = source_bytes + count * limits.images.max_image_bytes
    limits = replace(limits, images=replace(limits.images, max_images=32, max_total_bytes=required+headroom_delta))
    if headroom_delta < 0:
        with pytest.raises(DirectorInputError, match=rf'{required} image bytes.*{source_bytes} exact director image bytes'):
            preflight(prepared, limits=limits)
    else:
        preflight(prepared, limits=limits)
    assert prepared.record() == original
    assert tuple(image.content for image in prepared.attachments) == pixels


@pytest.mark.asyncio
@pytest.mark.parametrize('stage', ['frames', 'clips'])
async def test_byte_shortfall_stops_real_lane_before_new_paid_direction_or_render(monkeypatch, stage):
    if stage == 'frames':
        _, _, _, prepared, limits = await still_context(4)
        count = 1
    else:
        _, _, prepared, limits, _ = await clip_context(monkeypatch, 4)
        count = 3
    required = sum(len(image.content) for image in prepared.attachments) + count * limits.images.max_image_bytes
    limits = replace(limits, images=replace(limits.images, max_images=32, max_total_bytes=required-1))
    runtime = lane_runtime(prepared, limits, stage=stage)
    monkeypatch.setattr(runtime_module, 'preflight_video_renderer', lambda _: None)
    with pytest.raises(DirectorInputError, match='observer byte capacity'):
        await runtime.execute_lane(stage)
    runtime.put.assert_not_awaited()
    for service in (runtime.directors[stage], runtime.renderers[stage], runtime.observer):
        service.reserve.assert_not_awaited()
        service.execute.assert_not_awaited()


def test_byte_accounting_deduplicates_exact_existing_predecessor_and_keeps_32_slot_config():
    images = tuple(SimpleNamespace(artifact=SimpleNamespace(artifact_id=str(index)), content=b'x'*20)
        for index in range(29))
    prepared = SimpleNamespace(attachments=(*images, images[0]),
                               assembled=SimpleNamespace(task_json='{"CALL": {}}'))
    limits = VideoEvidenceLimits(DirectorMediaLimits(32, 20, 640, 1000))
    preflight_video_observer_capacity(prepared, limits=limits)
    with pytest.raises(DirectorInputError, match='640 image bytes'):
        preflight_video_observer_capacity(prepared, limits=replace(limits,
            images=replace(limits.images, max_total_bytes=639)))
    assert len(prepared.attachments) == 30 and prepared.attachments[-1] is images[0]


@pytest.mark.parametrize('content', [b'', None, b'x'*21])
def test_preflight_requires_exact_usable_per_image_bytes(content):
    prepared = SimpleNamespace(attachments=(SimpleNamespace(artifact=SimpleNamespace(artifact_id='source'), content=content),),
                               assembled=SimpleNamespace(task_json='{"CALL": {}}'))
    limits = VideoEvidenceLimits(DirectorMediaLimits(32, 20, 100, 1000))
    with pytest.raises(DirectorInputError, match='exact bounded source image bytes'):
        preflight_still_observer_capacity(prepared, limits=limits)
