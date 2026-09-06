"""Unpaid candidate-contract checks; these do not prove provider quality."""
import base64
import hashlib
import subprocess
from copy import deepcopy

import pytest

from pipeline.directing.video_routes import (
    SEEDANCE_ADAPTIVE_PROFILE,
    VideoProfileError,
    measured_video_timing,
    validate_compiled_video_request,
    video_quality_warnings,
)
from pipeline.directing.video_samples import _decode
from pipeline.production.board import canonical
from pipeline.production.media_execution import PaidMediaExecution
from pipeline.production.tariffs import Meter, TariffSnapshot
from scripts.ms_provider_canary import ADAPTIVE_CASES, compile_case
from tests.test_ms_cloud_artifacts import StorageDouble
from tests.test_ms_director_media import pixels
from tests.test_ms_paid_media_execution import setup
from tests.test_ms_video_routes import compiled, reference


def adaptive_request():
    raw = pixels('blue', (1376, 768))
    ref = {**reference(), 'sha256': hashlib.sha256(raw).hexdigest(),
        'uri': 'data:image/png;base64,' + base64.b64encode(raw).decode()}
    return compiled(request_profile_id=SEEDANCE_ADAPTIVE_PROFILE, target_duration_ms=4000, references=[ref])


def test_adaptive_contract_binds_full_source_and_separates_delivery_from_billing():
    request = adaptive_request()
    assert validate_compiled_video_request(request, for_submission=True) == request
    assert request['payload']['input']['aspect_ratio'] == 'adaptive'
    assert request['payload']['input']['duration'] == 4
    assert request['output_geometry_policy']['source_sha256'] == request['references'][0]['sha256']
    facts = PaidMediaExecution(StorageDouble(), transport=None, category='video').request_facts(request)
    assert facts['generated_ms'] == facts['quantities']['generated_ms'] == 4064
    assert request['billing_quantity_policy']['maximum_metric_quantity'] == 4
    assert measured_video_timing(request, 4064)['delivered_end_ms'] == 4064
    with pytest.raises(VideoProfileError):
        measured_video_timing(request, 4065)
    assert compile_case(ADAPTIVE_CASES[0], references=request['references'], revision=request['branch_revision'])[1]['payload']['input']['aspect_ratio'] == 'adaptive'
    old = compiled(request_profile_id='seedance_i2v_v2')
    assert old['payload']['input']['aspect_ratio'] == '16:9' and validate_compiled_video_request(old) == old
    with pytest.raises(VideoProfileError, match='recovery-only'):
        validate_compiled_video_request(old, for_submission=True)


def measured(**changes):
    return {'width':864, 'height':480, 'duration_ms':4064, 'frame_rate':'24/1',
        'motion_duration_ms':4042, 'audio_duration_ms':4064, 'audio_stream_count':1,
        'motion_frame_count':97, 'has_audio_stream':True, 'full_stream_decode_passed':True, **changes}


@pytest.mark.parametrize('change', [{'width':640,'height':640}, {'width':1280,'height':720},
    {'motion_duration_ms':4043}, {'audio_duration_ms':4065}, {'audio_stream_count':2},
    {'frame_rate':'25/1'}, {'full_stream_decode_passed':False}])
def test_adaptive_candidate_rejects_geometry_track_or_decode_discrepancies(change):
    assert video_quality_warnings(adaptive_request(), measured()) == []
    assert video_quality_warnings(adaptive_request(), measured(**change))


def test_seedance_named_metric_cost_is_not_container_time_and_requires_exact_tier():
    service = PaidMediaExecution(StorageDouble(), transport=None, category='video')
    facts = service.request_facts(adaptive_request())
    tariff = TariffSnapshot('proof','replicate','bytedance/seedance-2.5','image_to_video',
        '2026-09-06T00:00:00Z',(Meter('generated_ms',102800,1000),Meter('input_images',0)),fees_and_taxes_included=True)
    receipt = {'input':{'duration':4,'resolution':'480p'},'metrics':{'video_output_duration_seconds':4,
        'model_variant':'non_video_in','resolution_target':'480p'}}
    observed = {'generated_ms':4064,'measured_media':measured()}
    assert service._observed_cost(response=receipt,facts=facts,tariff=tariff,observed=observed)[0] == 411200
    for path,value in [('video_output_duration_seconds',None),('video_output_duration_seconds',4.064),
            ('model_variant','video_in'),('resolution_target','720p')]:
        changed=deepcopy(receipt)
        changed['metrics'][path]=value
        assert service._observed_cost(response=changed,facts=facts,tariff=tariff,observed=observed)[0] is None
    bad={'generated_ms':4064,'measured_media':measured(full_stream_decode_passed=False)}
    assert service._observed_cost(response=receipt,facts=facts,tariff=tariff,observed=bad)[0] is None


@pytest.mark.asyncio
async def test_retired_seedance_reservation_cannot_allocate_wallet_or_post(monkeypatch,tmp_path):
    db,service,options,*_=await setup(monkeypatch,tmp_path,'video','replicate',profile_id='seedance_i2v_v2')
    with pytest.raises(VideoProfileError,match='recovery-only'):
        await service.execute(**options)
    assert not db.wallets and not db.events and db.attempt['status']=='reserved'


@pytest.mark.asyncio
async def test_historical_seedance_wallet_settled_before_budget_keeps_original_amount(monkeypatch,tmp_path):
    db,service,options,transport,request,_=await setup(monkeypatch,tmp_path,'video','replicate',profile_id='seedance_i2v_v2')
    response=await transport.recover('provider-one')
    raw_response=await service.cloud.put(project_id='test-project',user_id=db.user,content=canonical(response),
        media_type='application/json',role='observation')
    artifact=await service.cloud.put(project_id='test-project',user_id=db.user,content=b'synthetic paid video bytes',
        media_type='video/mp4',role='clip',source_request_id='provider-one')
    await service._wallet(project_id='test-project',user_id=db.user,run_id=options['run_id'],attempt=db.attempt,
        project_dir=options['project_dir'],stage='clips',facts=service.request_facts(request))
    row=next(iter(db.wallets.values()))
    row.update(status='settled',lease_token=None,provider_request_id='provider-one',actual_cost_usd='0.417780',
        input_hash=request['request_digest'],artifact_content_hash=artifact.sha256,
        metadata={'production_attempt_id':db.attempt['id'],'cloud_artifact':artifact.reference(),
            'response_reference':raw_response.reference(),'cost_basis':'observed_units_at_authorized_fee_inclusive_tariff'})
    db.attempt.update(status='submitted',provider_request_id='provider-one',response_manifest=raw_response.reference())
    async def inspect(raw):
        return {'media_type':'video/mp4','role':'clip','generated_ms':4064}
    service.inspect_output=inspect
    result=await service.execute(**options)
    assert result['attempt']['actual_micro_usd']==417780 and result['attempt']['actual_generated_ms']==4064
    assert not db.settlements and db.events.count('POST')==0
    assert (await service.execute(**options))['attempt']['actual_micro_usd']==417780


def test_real_decoder_opt_in_tracks_does_not_change_legacy_measurement(tmp_path):
    path=tmp_path/'clip.mp4'
    subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','color=c=blue:s=864x480:r=24',
        '-f','lavfi','-i','anullsrc=r=32000:cl=stereo','-t','4','-c:v','libx264','-c:a','aac',str(path)],check=True)
    limits=PaidMediaExecution(StorageDouble(),transport=None,category='video').limits
    legacy,_=_decode(path.read_bytes(),(),limits)
    assert set(legacy)=={'duration_ms','width','height','has_audio_stream'}
    extended,_=_decode(path.read_bytes(),(),limits,include_frame_rate=True,include_track_timing=True,full_stream_decode=True)
    assert extended['motion_duration_ms']==4000 and extended['audio_duration_ms']==4000
    assert extended['motion_frame_count']==96 and extended['audio_stream_count']==1
    assert extended['full_stream_decode_passed'] and extended['frame_rate']=='24/1'

