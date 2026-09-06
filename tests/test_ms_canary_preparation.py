"""Offline preparation tests; only separate cloud reports establish paid proof."""
import json
from uuid import uuid4

import pytest

from pipeline.directing.media import DirectorMediaLimits, restore_image_director
from pipeline.directing.video_routes import (
    VideoProfileError,
    measured_video_timing,
    validate_compiled_video_request,
)
from pipeline.production.artifacts import CloudArtifacts
from scripts.ms_canary_reasoning_input import prepare
from scripts.ms_provider_canary import case_id
from tests.test_ms_cloud_artifacts import StorageDouble
from tests.test_ms_director_media import fixture, pixels
from tests.test_ms_video_routes import compiled


@pytest.mark.asyncio
async def test_complete_reasoning_fixture_uses_cloud_pixels_without_fake_human_acceptance():
    db=StorageDouble()
    cloud=CloudArtifacts(db, namespace='canary-test')
    opening=await cloud.put(project_id='test-project',user_id=db.user,content=pixels('blue',(64,48)),
        media_type='image/png',role='frame')
    limits=DirectorMediaLimits(14,1_000_000,10_000_000,1_000_000)
    ref=await prepare(cloud=cloud,project_id='test-project',user_id=db.user,run_id=str(uuid4()),
        revision=fixture('context')['revision'],plan=fixture('budget'),opening_reference=opening.reference(),limits=limits)
    restored=await restore_image_director(cloud=cloud,project_id='test-project',user_id=db.user,input_reference=ref,limits=limits)
    task=json.loads(restored.assembled.task_json)
    assert task['CALL']['context_manifest']['complete']
    assert task['CALL']['context_manifest']['prior_accepted_artifact_ids']==[]
    assert task['CALL']['context_manifest']['observation_ids']==[]
    assert restored.attachments[0].artifact.reference()==opening.reference()
    assert all(variant['assets']==[] and variant['availability']=='text_only'
        for entry in task['CATALOG']['snapshot']['entries'] for variant in entry['variants'])
    assert task['EXECUTION']['operation_options'][0]['capability']['max_output_duration_ms']==0


def test_video_timing_allowance_is_explicit_bounded_and_old_paid_requests_are_unchanged():
    current=compiled(target_duration_ms=15000)
    assert validate_compiled_video_request(current)==current
    assert current['payload']['duration']==15
    assert current['output_timing_policy']['maximum_returned_duration_ms']==15042
    timing=measured_video_timing(current,15042)
    assert timing['target_duration_ms']==15000
    assert timing['delivered_end_ms']==timing['returned_duration_ms']==15042
    for value in (14999,15043):
        with pytest.raises(VideoProfileError,match='timing policy'):measured_video_timing(current,value)
    old=compiled(target_duration_ms=15000,include_output_timing_policy=False)
    assert 'output_timing_policy' not in old and old['payload']==current['payload']
    assert old['request_digest']!=current['request_digest'] and validate_compiled_video_request(old)==old
    with pytest.raises(VideoProfileError,match='timing policy'):measured_video_timing(old,15042)


def test_retired_and_new_canary_case_ids_never_share_a_paid_identity():
    run=str(uuid4())
    assert case_id(run,'image_opening')!=case_id(run,'image_opening_jpeg')
    assert case_id(run,'reasoning')==case_id(run,'reasoning')
