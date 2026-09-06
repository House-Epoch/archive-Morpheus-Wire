"""Offline preparation tests; only separate cloud reports establish paid proof."""
import base64
import hashlib
import json
from uuid import uuid4

import pytest

from pipeline.directing.media import DirectorMediaLimits, restore_image_director
from pipeline.directing.video_routes import (
    VideoProfileError,
    measured_video_timing,
    validate_compiled_video_request,
    video_quality_warnings,
)
from pipeline.production.artifacts import CloudArtifacts
from scripts.ms_canary_reasoning_input import prepare
from scripts.ms_provider_canary import (
    NEUTRAL_CASES,
    QUALITY_CASES,
    case_id,
    compile_case,
    validate_spec,
)
from tests.test_ms_cloud_artifacts import StorageDouble
from tests.test_ms_director_media import fixture, pixels
from tests.test_ms_video_routes import compiled, reference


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


def test_neutral_seedance_probe_has_one_distinct_identity_and_no_image_or_reasoning_spend():
    from dataclasses import asdict

    from pipeline.production.tariffs import Meter, TariffSnapshot

    run=str(uuid4())
    case=NEUTRAL_CASES[0]
    assert case_id(run,case)!=case_id(run,'seedance_opening')
    category,request=compile_case(case,references=[reference()],revision={'branch_id':'neutral'})
    assert category=='video' and request['request_profile_id']=='seedance_i2v_v2'
    assert request['payload']['input']['duration']==4 and 'archivist' not in request['payload']['input']['prompt']
    assert 'brass key and round blue tag' in request['payload']['input']['prompt']
    price=asdict(TariffSnapshot('test','replicate','bytedance/seedance-2.5','image_to_video',
        '2026-09-05T00:00:00Z',(Meter('generated_ms',102800,1000),),fees_and_taxes_included=True))
    spec={'format':'ms.provider_canary/v1','project_id':'neutral','user_id':str(uuid4()),'run_id':run,
        'authorized_micro_usd':750000,'new_calls_expires_at':'2026-09-10T00:00:00Z',
        'evidence_references':[reference()], 'tariffs':{name:price for name in ('image','xai','seedance','reasoning')},
        'cases':[case],'reasoning_input_reference':None,'image_request_profile_id':'unused-test',
        'source_image_references':[reference()]}
    assert validate_spec(spec)==spec
    for changed in ({'authorized_micro_usd':750001},{'source_image_references':[reference(),reference('two')]},
            {'reasoning_input_reference':reference()}):
        with pytest.raises(ValueError):validate_spec({**spec,**changed})


@pytest.mark.asyncio
async def test_media_canary_setup_rejects_missing_wallet_mode_before_creating_cloud_state(monkeypatch):
    from types import SimpleNamespace

    import scripts.ms_provider_canary_setup as setup

    monkeypatch.setattr(setup,'per_item_media_billing_enabled',lambda:False)
    def forbidden():
        raise AssertionError('No cloud project, budget, or claim may precede the billing prerequisite')
    monkeypatch.setattr(setup,'get_persistence_client',forbidden)
    with pytest.raises(ValueError,match='billing mode'):
        await setup.prepare(SimpleNamespace(reasoning_only=False))


@pytest.mark.parametrize(('case','resolution','count'),[(QUALITY_CASES[0],'1080p',1),(QUALITY_CASES[1],'720p',2)])
def test_quality_cases_use_distinct_profiles_keep_all_inputs_and_reject_output_downgrades(case,resolution,count):
    raw=pixels('blue',(1376,768))
    refs=[{**reference(name), 'sha256':hashlib.sha256(raw).hexdigest(),
        'uri':'data:image/png;base64,'+base64.b64encode(raw).decode()} for name in ('a','b')][:count]
    category,request=compile_case(case,references=refs,revision={'branch_id':'canary'})
    assert category=='video' and validate_compiled_video_request(request)==request
    assert request['payload']['resolution']==resolution and request['payload']['duration']==4
    assert [r['artifact_id'] for r in request['references']]==[r['artifact_id'] for r in refs]
    assert request['output_timing_policy']['maximum_returned_duration_ms']==4042
    good={'width':1920 if count==1 else 1280,'height':1088 if count==1 else 720,
        'frame_rate':'24/1','has_audio_stream':True,'full_stream_decode_passed':True}
    assert video_quality_warnings(request,good)==[]
    assert video_quality_warnings(request,{**good,'height':480})[0]['code']=='provider_output_resolution_below_profile'
    assert video_quality_warnings(request,{**good,'frame_rate':'30/1'})[0]['code']=='provider_output_frame_rate_outside_profile'
    assert video_quality_warnings(request,{**good,'has_audio_stream':False})[0]['code']=='provider_output_audio_stream_missing'
    assert video_quality_warnings(request,{**good,'full_stream_decode_passed':False})[0]['code']=='provider_output_full_stream_decode_failed'
    for width,height in ((720,1280),(1080,1080),(3840,2160),(1952,1088)):
        assert 'provider_output_geometry_outside_profile' in [w['code'] for w in video_quality_warnings(request,{**good,'width':width,'height':height})]
    geometry=request['output_geometry_policy']
    if count==1:
        assert (geometry['expected_width'],geometry['expected_height'])==(1935,1080)
        assert geometry['source_sha256']==refs[0]['sha256'] and geometry['source_width']==1376
        assert video_quality_warnings(request,{**good,'height':1080})==[]
    from pipeline.directing.video_routes import compile_video_request
    historical=compile_video_request(request_profile_id=request['request_profile_id'],prompt=request['payload']['prompt'],
        references=request['references'],selected_frame_ids=request['selected_frame_ids'],target_duration_ms=4000,
        expected_artifact_ids=[r['artifact_id'] for r in refs],branch_revision=request['branch_revision'],
        visual_input_mode=request['visual_input_mode'],include_output_geometry_policy=False)
    assert historical['payload']==request['payload'] and validate_compiled_video_request(historical)==historical
    with pytest.raises(VideoProfileError,match='recovery-only'):
        validate_compiled_video_request(historical,for_submission=True)
    changed={**request}
    changed.pop('output_timing_policy')
    with pytest.raises(VideoProfileError,match='timing bound'):validate_compiled_video_request(changed)
    old=compiled(include_output_timing_policy=False)
    assert 'output_quality_policy' not in old and validate_compiled_video_request(old)==old
