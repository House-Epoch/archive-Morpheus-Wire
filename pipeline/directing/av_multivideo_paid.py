"""Finite paid multi-video contracts; execution authority remains the cloud grant.

This module does not submit, reserve or publish. It preserves the prototype and
all historical single-video envelopes under their original validators.
"""
from __future__ import annotations

import time
from copy import deepcopy
from datetime import datetime, timezone
from urllib.parse import urlsplit

from pipeline.directing.av_multivideo import FORMAT, MAX_COMBINED_MS, require
from pipeline.directing.av_multivideo_profile import MULTIVIDEO, SYSTEM, parse_report
from pipeline.directing.av_profiles import (
    AUDIO,
    AV,
    EVIDENCE_SHA,
    AVAuditError,
    observed_cost,
    profile,
    tariff,
)
from pipeline.directing.cloud_images import _token
from pipeline.production.board import canonical, digest

PAID_FORMAT = 'ms.paid_multivideo_av_observation/v1'
ARCHIVE_FORMAT = 'ms.multivideo_av_cloud_archive/v1'
APPROVAL_FORMAT = 'ms.operator_multivideo_av_approval/v1'
PROFILES = (MULTIVIDEO, AUDIO)


def paid_profile(identity):
    require(identity in PROFILES, 'Exact multi-video audit profile required')
    value = profile(AV if identity == MULTIVIDEO else AUDIO)
    return {**value, 'request_profile_id': identity, 'operator_only': True,
        'representation_profile': 'three_full_sources_with_exact_sample_partition/v1'}


def paid_tariff(identity, *, revision, recorded_at):
    return tariff(AV if identity == MULTIVIDEO else identity, revision=revision, recorded_at=recorded_at)


def archive_sources(archive):
    """Validate complete immutable original-to-copy identities, not decoder claims."""
    require(archive.get('format') == ARCHIVE_FORMAT and archive.get('automatic_acceptance') is False,
        'Exact immutable multi-video archive required')
    projection = archive['projection']
    require(projection.get('format') == FORMAT and digest({key: value for key, value in projection.items()
        if key != 'projection_digest'}) == projection.get('projection_digest'), 'Archived original projection digest differs')
    copies = archive['copies']
    originals = projection['archive_index']
    require(isinstance(copies, list) and len(copies) == len(originals)
        and [row['source_reference'] for row in copies] == [row['reference'] for row in originals],
        'Archive must retain every original entry in exact order')
    mapping = {}
    for original, copied in zip(originals, copies, strict=True):
        ref = copied['copied_reference']
        require(copied['role'] == original['role'] and copied['byte_size'] == original['byte_size']
            and ref['sha256'] == original['reference']['sha256']
            and ref['media_type'] == original['reference']['media_type'], 'Archive copy changed original bytes or media identity')
        mapping[original['reference']['artifact_id']] = ref
    videos = projection['videos']
    require([row['role'] for row in videos] in [['current'], ['current','accepted_predecessor'],
        ['current','rejected_target'], ['current','accepted_predecessor','rejected_target']]
        and [row['video_index'] for row in videos] == list(range(1,len(videos)+1))
        and len(projection['images']) <= 10 and projection['requested_video_fps'] == 24,
        'Archived finite video and image scope differs')
    total = 0
    for row in videos:
        proof = row['full_media_evidence']
        duration = proof['measured_media']['duration_ms']
        require(proof.get('source_sha256') == row['reference']['sha256'] and proof.get('all_packets_decoded') is True
            and proof.get('requested_video_fps') == 24 and type(duration) is int and 0 < duration <= 15_064,
            'Archived full-video preparation is incomplete')
        total += duration
    require(total <= MAX_COMBINED_MS, 'Archived full-video duration exceeds the combined bound')
    video_refs = [mapping[row['reference']['artifact_id']] for row in videos]
    images = [mapping[row['artifact_id']] for row in projection['images']]
    require(archive['source_reference'] == video_refs[0] and archive['video_references'] == video_refs
        and archive['image_references'] == images, 'Copied provider input indices differ from original provenance')
    return video_refs, images


def validate_approval(value, *, project_id, user_id, run_id, source_reference, for_submission):
    require(value.get('format') == APPROVAL_FORMAT and value.get('project_id') == project_id
        and value.get('owner_user_id') == user_id and value.get('run_id') == run_id
        and value.get('source_reference') == source_reference and value.get('request_profile_ids') == list(PROFILES)
        and value.get('maximum_micro_usd') == 6_000_000 and value.get('evidence_sha256') == EVIDENCE_SHA
        and value.get('automatic_acceptance') is False and value.get('operator_authorized') is True
        and isinstance(value.get('reason'),str) and bool(value['reason'].strip()) and value.get('archive_reference'),
        'Separate exact operator multi-video approval required')
    try:
        start,end = [datetime.fromisoformat(value[key].replace('Z','+00:00')) for key in ('recorded_at','expires_at')]
        require(start.tzinfo and end.tzinfo and 0 < (end-start).total_seconds() <= 86400,
            'Finite multi-video operator validity required')
        if for_submission:
            require(start <= datetime.now(timezone.utc) < end, 'Multi-video operator approval expired')
    except (TypeError,KeyError,ValueError) as exc:
        raise AVAuditError('Multi-video operator approval validity differs') from exc


def payload_for(identity, archive, urls):
    videos,_ = archive_sources(archive)
    if identity == AUDIO:
        return {'version': paid_profile(AUDIO)['model_version'], 'input': {'file_url': urls[0]['url'], 'translate': False}}
    require(identity == MULTIVIDEO, 'Exact finite audiovisual profile required')
    original = archive['projection']
    prompt = canonical({'format':'ms.multivideo_av_prompt/v1', 'video_scopes': video_scopes(archive),
        'complete_original_context':original['semantic_context'],
        'attachment_partition':original['attachment_partition'], 'videos':original['videos'],
        'provider_copies':archive['copies'], 'independent_audio_scope':original['independent_audio_scope'],
        'representation_limitations':original['limitations']}).decode()
    count = len(videos)
    return {'input': {'videos':[row['url'] for row in urls[:count]], 'images':[row['url'] for row in urls[count:]],
        'video_fps':24, 'max_output_tokens':4096, 'thinking_level':'high', 'temperature':1, 'top_p':0.95,
        'prompt':prompt, 'system_instruction':SYSTEM}}


def video_scopes(archive):
    return [{'video_index':row['video_index'], 'role':row['role'], 'reference':row['reference'],
        'copied_reference':copy, 'clip_id':row['clip_id'], 'timeline_origin_ms':0,
        'duration_ms':row['full_media_evidence']['measured_media']['duration_ms']}
        for row,copy in zip(archive['projection']['videos'],archive['video_references'],strict=True)]


def report_for(request, response, response_reference):
    validate_request(request)
    if request['request_profile_id'] == AUDIO:
        from pipeline.directing.av_report import report_for as audio_report
        return audio_report(request,response,response_reference)
    projection = request['source_evidence']['projection']
    scope = {'request_digest':request['request_digest'],'projection_digest':projection['projection_digest'],
        'projection':projection,'video_scopes':video_scopes(request['source_evidence'])}
    output = response.get('output')
    # Malformed paid output is still retained and settled at its real metrics.
    try:
        raw = ''.join(output).encode() if isinstance(output,list) and output and all(isinstance(x,str) for x in output) else b'null'
    except UnicodeError:
        raw = b'null'
    if len(raw) > 1_000_000:
        raw = b'null'  # the full original remains in the immutable terminal receipt
    parsed = parse_report(scope,raw)
    return {**parsed, 'format':'ms.operator_multivideo_av_report/v1',
        'request_profile_id':MULTIVIDEO,'source_reference':request['source_reference'],
        'input_reference':request['input_reference'],'provider_response_reference':response_reference,
        'provider_request_id':response['id'],
        'contract_warnings':[parsed['contract_warning']] if parsed['contract_warning'] else [],
        'observation_timeline':{'unit':'source_local_ms','video_scopes':scope['video_scopes']},
        'semantic_audio_inspection':'provider_report_only'}


def validate_request(request, *, for_submission=False):
    require(request.get('format') == PAID_FORMAT and digest({key:value for key,value in request.items()
        if key != 'request_digest'}) == request.get('request_digest'), 'Immutable paid multi-video request differs')
    spec = paid_profile(request['request_profile_id'])
    require(request.get('profile') == {key:value for key,value in spec.items() if key not in {'meters','maximum_quantities'}}
        and request.get('automatic_acceptance') is False, 'Exact paid multi-video profile required')
    archive = request['source_evidence']
    require(digest(archive) == request['archive_reference']['sha256']
        and archive['project_id'] == request['project_id'] and archive['owner_user_id'] == request['owner_user_id']
        and archive['run_id'] == request['run_id'], 'Paid request must bind the exact owned archive bytes')
    video_refs,images = archive_sources(archive)
    require(request['source_reference'] == video_refs[0] and request['input_reference'] == request['archive_reference'],
        'Paid source must be the exact current archive copy')
    refs = [*video_refs,*images] if request['request_profile_id'] == MULTIVIDEO else [archive['audio_reference']]
    urls = request['media_urls']
    require([row['reference'] for row in urls] == refs, 'All exact copied media must be supplied in order')
    for row in urls:
        source = urlsplit(row['reference']['durable_uri'])
        require(source.scheme == 'supabase' and source.netloc and source.path, 'Exact copied cloud source required')
        claims = _token(row['url'],origin=request['origin'],bucket=source.netloc,object_key=source.path[1:])
        require(claims['iat'] == row['issued_at'] and claims['exp'] == row['expires_at']
            and claims['exp']-claims['iat'] == 86400, 'Copied source URL lifetime differs')
        if for_submission:
            require(claims['iat'] <= time.time()+60 and claims['exp']-time.time() >= spec['cancel_after_seconds']+300,
                'Copied source URL expires before the complete provider deadline')
    require(request['payload'] == payload_for(request['request_profile_id'],archive,urls),
        'Paid multi-video fields differ from the complete immutable archive')
    require(len(canonical(request)) <= 4_000_000, 'Paid multi-video request exceeds the complete restore byte bound')
    return request


def observed_paid_cost(request, response):
    validate_request(request)
    cost,usage = observed_cost({'request_profile_id':AV if request['request_profile_id'] == MULTIVIDEO else AUDIO},response)
    return cost,{**usage,'request_profile_id':request['request_profile_id']}


def make_request(*, project_id, user_id, run_id, identity, archive_reference, archive,
                 approval_reference, snapshot, approval, media_urls, origin):
    spec = paid_profile(identity)
    result = {'format':PAID_FORMAT,'project_id':project_id,'owner_user_id':user_id,'run_id':run_id,
        'request_profile_id':identity,'profile':{key:value for key,value in spec.items() if key not in {'meters','maximum_quantities'}},
        'source_reference':archive['source_reference'],'source_evidence':deepcopy(archive),
        'input_reference':archive_reference,'archive_reference':archive_reference,'approval_reference':approval_reference,
        'revision_stamp':snapshot['revision_stamp'],'media_urls':media_urls,'origin':origin,'automatic_acceptance':False,
        'tariff_snapshot':paid_tariff(identity,revision=snapshot['plan']['tariff_revision'],
            recorded_at=approval['recorded_at']).reservation_snapshot(spec['maximum_quantities'])}
    result['payload'] = payload_for(identity,archive,media_urls)
    result['request_digest'] = digest(result)
    return validate_request(result)
