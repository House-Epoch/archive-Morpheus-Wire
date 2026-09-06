"""Publish/reproduce exact multi-video originals on the claimed cloud worker."""
from __future__ import annotations

import asyncio
import hashlib

from pipeline.directing.av_media import inspect_full_media
from pipeline.directing.av_multivideo import project_archive, require
from pipeline.directing.av_multivideo_paid import ARCHIVE_FORMAT, archive_sources
from pipeline.production.board import canonical, digest


async def publish_archive(operator, *, inspected, control, binding):
    """Archive every resumable byte before budget creation or paid reservation."""
    projection = inspected['projection']
    copies = []
    for item in inspected['original_entries']:
        await operator.fence(control,binding)
        ref,raw = item['reference'],item['bytes']
        require(hashlib.sha256(raw).hexdigest() == ref['sha256'], 'Original changed before cloud archival')
        copied = await operator.put(control,raw,role=item['role'],mime=ref['media_type'])
        require(copied['sha256'] == ref['sha256'] and copied['media_type'] == ref['media_type'],
            'Immutable cloud copy differs from the complete original')
        copies.append({'source_reference':ref,'copied_reference':copied,'role':item['role'],'byte_size':len(raw)})
    mapping = {row['source_reference']['artifact_id']:row['copied_reference'] for row in copies}
    selected = projection['selection']
    original_source = next(item['bytes'] for item in inspected['original_entries'] if item['reference'] == selected['source_reference'])
    full,wav = await asyncio.to_thread(inspect_full_media,original_source)
    require(full == projection['videos'][0]['full_media_evidence'], 'Current full audio preparation changed before archival')
    await operator.fence(control,binding)
    audio = await operator.put(control,wav,role='observation',mime='audio/wav')

    # Archive the actual clean-contract row, diagnostic and terminal receipt too.
    # These reads occur only during first preparation; known paid recovery reads
    # the isolated copies and never reopens mutable source-project state.
    auth = dict(inspected['source_authentication'])
    attempt = auth['attempt']
    check = await operator.one('morpheuswire_media_contract_checks', {'run_id':'eq.'+selected['run_id'],
        'attempt_id':'eq.'+attempt['id']})
    require(check.get('output_reference') == selected['source_reference'] and check.get('contract_warnings') == []
        and check.get('request_digest') == attempt['request_digest'], 'Exact source contract authority changed')
    auth['media_contract'] = check
    authority_copies = []
    for reference in (check['diagnostic_reference'],attempt['response_manifest']):
        _,raw = await operator.read(selected['project_id'],selected['user_id'],reference,'observation')
        await operator.fence(control,binding)
        copied = await operator.put(control,raw,role='observation')
        require(copied['sha256'] == reference['sha256'], 'Original paid authority bytes changed during copy')
        authority_copies.append({'source_reference':reference,'copied_reference':copied,
            'role':'observation','byte_size':len(raw)})
    await operator.fence(control,binding)
    auth_reference = await operator.put(control,auth)
    result = {'format':ARCHIVE_FORMAT,'project_id':control['project_id'],'owner_user_id':control['user_id'],
        'run_id':control['run_id'],'projection':projection,'copies':copies,
        'source_authentication':auth,'source_authentication_reference':auth_reference,'authority_copies':authority_copies,
        'source_reference':mapping[selected['source_reference']['artifact_id']],
        'video_references':[mapping[row['reference']['artifact_id']] for row in projection['videos']],
        'image_references':[mapping[row['artifact_id']] for row in projection['images']],
        'audio_reference':audio,'audio_pcm':full['audio_pcm'],
        'pcm_timeline_origin_seconds':full['pcm_timeline_origin_seconds'],
        'automatic_acceptance':False,'semantic_audio_inspected':False,'provider_frame_coverage_verified':False}
    archive_sources(result)
    require(len(canonical(result)) <= 4_000_000,'Complete multi-video cloud archive exceeds its finite byte bound')
    await operator.fence(control,binding)
    ref = await operator.put(control,result)
    await restore_archive(operator,project_id=control['project_id'],user_id=control['user_id'],reference=ref,
        run_id=control['run_id'],reproduce=True)
    return ref,result


async def restore_archive(operator, *, project_id, user_id, reference, run_id, reproduce):
    """Read copies only. Re-decode before new spending, never before paid GET recovery."""
    archive = await operator.document(project_id,user_id,reference)
    require(archive.get('project_id') == project_id and archive.get('owner_user_id') == user_id
        and archive.get('run_id') == run_id, 'Exact isolated cloud archive identity required')
    archive_sources(archive)
    auth = await operator.document(project_id,user_id,archive['source_authentication_reference'])
    require(auth == archive['source_authentication'], 'Archived authority rows changed')
    entries = []
    for item in [*archive['copies'],*archive['authority_copies']]:
        ref = item['copied_reference']
        _,raw = await operator.read(project_id,user_id,ref,item['role'],maximum=item['byte_size'],mime=ref['media_type'])
        require(ref['sha256'] == item['source_reference']['sha256'] and len(raw) == item['byte_size'],
            'Copied artifact differs from original exact byte provenance')
        if item in archive['copies']:
            entries.append({'reference':item['source_reference'],'role':item['role'],'bytes':raw})
    if reproduce:
        projection = archive['projection']
        rows = projection['source_rows']
        fresh = await asyncio.to_thread(project_archive,selected=projection['selection'],entries=entries,
            run=rows['run'],predecessor=rows['predecessor'],rejected_review=rows['rejected_review'])
        require(fresh == projection,'Full sample pixels, PTS or original semantic projection changed during cloud reproduction')
        raw = next(item['bytes'] for item in entries if item['reference'] == projection['selection']['source_reference'])
        proof,wav = await asyncio.to_thread(inspect_full_media,raw)
        _,stored = await operator.read(project_id,user_id,archive['audio_reference'],'observation',maximum=10_000_000,mime='audio/wav')
        require(stored == wav and proof['audio_pcm'] == archive['audio_pcm']
            and proof['pcm_timeline_origin_seconds'] == archive['pcm_timeline_origin_seconds'],
            'Complete blind PCM differs from its exact cloud source')
    require(digest(archive) == reference['sha256'],'Exact immutable cloud archive digest differs')
    return archive
