"""Real local FFmpeg, synthetic cloud authority; no provider or live export."""
from __future__ import annotations

import asyncio
import json
import shutil
import subprocess
from pathlib import Path
from uuid import uuid4

import numpy as np
import pytest

from pipeline.ensemble.export_policy import MS_NATIVE_SOURCE_POLICY
from pipeline.ensemble.export_runtime import (
    ExportRuntimeError,
    _probe,
    export_ordered_clips,
)


def command(args):
    result = subprocess.run(args, capture_output=True, check=False)
    assert result.returncode == 0, result.stderr.decode(errors='replace')[-1000:]
    return result.stdout


def tools():
    ffmpeg, ffprobe = shutil.which('ffmpeg'), shutil.which('ffprobe')
    if not ffmpeg or not ffprobe:
        pytest.skip('FFmpeg is required')
    return ffmpeg, ffprobe


def clip(path, *, width=1920, height=1088, tone=440, stripes=True, seconds=1, audio_seconds=None):
    ffmpeg, _ = tools()
    pattern = (f"nullsrc=s={width}x{height}:r=24,geq=lum='if(mod(X,2),235,16)':cb=128:cr=128"
               if stripes else f'color=c=blue:s={width}x{height}:r=24')
    command([ffmpeg, '-v', 'error', '-y', '-f', 'lavfi', '-i', pattern, '-f', 'lavfi',
        '-t', str(audio_seconds or seconds), '-i', f'sine=frequency={tone}:sample_rate=48000',
        '-t', str(seconds), '-c:v', 'libx264',
        '-crf', '0', '-pix_fmt', 'yuv420p', '-c:a', 'aac', str(path)])


def contract(path, *, identity='clip'):
    from pipeline.directing.media import DirectorMediaLimits
    from pipeline.directing.video_samples import VideoEvidenceLimits, _decode

    # This is the exact default decoder call used by generated-media commit.
    measured, _ = _decode(path.read_bytes(), (), VideoEvidenceLimits(
        DirectorMediaLimits(14, 7_000_000, 70_000_000, 8_300_000)))
    assert set(measured) == {'duration_ms', 'width', 'height', 'has_audio_stream'}
    return {'id': identity, 'delivery': {'start_ms': 0, 'end_ms': measured['duration_ms']},
            'measured_media': measured}


def export(directory, paths, **kwargs):
    return export_ordered_clips(directory, project_id='native-test', ordered_clip_paths=paths,
        export_policy=MS_NATIVE_SOURCE_POLICY, source_contracts=[contract(p, identity=str(i))
            for i, p in enumerate(paths)], **kwargs)


def test_native_master_keeps_1088_detail_order_audio_and_24fps(tmp_path):
    high, low = tmp_path/'high.mp4', tmp_path/'low.mp4'
    clip(high)
    clip(low, width=1280, height=720, tone=880, stripes=False)
    result = export(tmp_path, [high, low])
    final = tmp_path/result.artifact_id
    assert result.resolution == '1920x1088'
    assert abs(result.duration_seconds-2) < .1
    policy = result.export_policy
    assert policy['frame_rate'] == '24/1'
    assert policy['sources'][0]['transform'] == {'source_width': 1920, 'source_height': 1088,
        'scaled_width': 1920, 'scaled_height': 1088, 'pad_left': 0, 'pad_top': 0, 'crop': None}
    assert policy['sources'][1]['transform']['scaled_width'] == 1920
    assert policy['sources'][1]['transform']['scaled_height'] == 1080
    assert policy['sources'][1]['transform']['pad_top'] == 4
    ffmpeg, ffprobe = tools()
    video = next(s for s in _probe(final, ffprobe)['streams'] if s['codec_type'] == 'video')
    assert video['nb_frames'] == '48'
    # Alternating one-pixel columns cannot survive a720p intermediate. Inspect
    # the native output's original high-frequency region, not just its header.
    raw = command([ffmpeg, '-v', 'error', '-ss', '0.2', '-i', str(final), '-frames:v', '1',
        '-vf', 'crop=256:16:832:536', '-pix_fmt', 'gray', '-f', 'rawvideo', 'pipe:1'])
    image = np.frombuffer(raw, dtype=np.uint8).reshape(16, 256).astype(float)
    assert abs(image[:, 0::2].mean()-image[:, 1::2].mean()) > 150
    second = command([ffmpeg, '-v', 'error', '-ss', '1.2', '-i', str(final), '-frames:v', '1',
        '-vf', 'crop=2:2:960:540', '-pix_fmt', 'rgb24', '-f', 'rawvideo', 'pipe:1'])
    assert np.frombuffer(second, dtype=np.uint8).reshape(-1, 3)[:, 2].mean() > 200
    for start, tone in ((.2, 440), (1.2, 880)):
        pcm = command([ffmpeg, '-v', 'error', '-ss', str(start), '-i', str(final), '-t', '0.4',
            '-vn', '-ac', '1', '-ar', '48000', '-f', 'f32le', 'pipe:1'])
        samples = np.frombuffer(pcm, dtype='<f4')
        peak = np.argmax(np.abs(np.fft.rfft(samples))) * 48000 / len(samples)
        assert abs(peak-tone) < 5


def test_old_720_cache_is_not_reused_for_native_policy(tmp_path):
    source = tmp_path/'high.mp4'
    clip(source)
    old = export_ordered_clips(tmp_path, project_id='native-test', ordered_clip_paths=[source])
    assert old.resolution == '1280x720'
    native = export(tmp_path, [source])
    assert not native.reused and native.resolution == '1920x1088'
    assert native.content_hash != old.content_hash
    assert export(tmp_path, [source]).reused


def test_native_tracks_preserve_all97_frames_and_short_audio(tmp_path):
    path = tmp_path/'fractional.mp4'
    clip(path, width=1280, height=720, seconds=97/24, audio_seconds=2)
    accepted = contract(path)
    assert accepted['measured_media']['duration_ms'] == 4042
    result = export(tmp_path, [path])
    assert result.export_policy['sources'][0]['source_measurement']['motion_frame_count'] == 97
    final = _probe(tmp_path/result.artifact_id, tools()[1])
    assert next(s for s in final['streams'] if s['codec_type'] == 'video')['nb_frames'] == '97'
    assert abs(result.duration_seconds-97/24) < .05


def test_native_picture_hold_carries_complete_accepted_audio_tail(tmp_path):
    from copy import deepcopy
    from fractions import Fraction

    ffmpeg, ffprobe = tools()
    picture, audio, source = tmp_path/'picture.mp4', tmp_path/'audio.wav', tmp_path/'accepted.mp4'
    command([ffmpeg, '-v', 'error', '-y', '-f', 'lavfi', '-i', 'color=c=blue:s=1280x720:r=24:d=1',
        '-an', '-c:v', 'libx264', str(picture)])
    command([ffmpeg, '-v', 'error', '-y', '-f', 'lavfi', '-i',
        'sine=frequency=880:sample_rate=48000:duration=1.04', '-c:a', 'pcm_s16le', str(audio)])
    command([ffmpeg, '-v', 'error', '-y', '-i', str(picture), '-i', str(audio),
        '-c:v', 'copy', '-c:a', 'aac', str(source)])
    next_clip = tmp_path/'next.mp4'
    clip(next_clip, width=1280, height=720, tone=440, stripes=False)
    accepted = contract(source)
    before = deepcopy(accepted)
    result = export_ordered_clips(tmp_path, project_id='tail', ordered_clip_paths=[source, next_clip],
        export_policy=MS_NATIVE_SOURCE_POLICY, source_contracts=[accepted, contract(next_clip)])
    assert accepted == before and accepted['delivery']['end_ms'] == 1040
    policy = result.export_policy['sources'][0]
    assert policy['source_measurement']['motion_frame_count'] == 24
    assert policy['source_measurement']['audio_duration_ms'] == 1040
    assert policy['hold_transform']['added_frames'] == 1
    assert policy['output_frame_count'] == 25
    final = _probe(tmp_path/result.artifact_id, ffprobe)
    audio_out = next(s for s in final['streams'] if s['codec_type'] == 'audio')
    assert int(audio_out['duration_ts'])*Fraction(audio_out['time_base'])*1000 >= 1040
    assert 2040 <= round(result.duration_seconds*1000) <= 2082
    pcm = command([ffmpeg, '-v', 'error', '-ss', '1.01', '-i', str(tmp_path/result.artifact_id),
        '-t', '0.02', '-vn', '-ac', '1', '-ar', '48000', '-f', 'f32le', 'pipe:1'])
    assert np.sqrt(np.mean(np.frombuffer(pcm, dtype='<f4')**2)) > .02


def test_native_preflight_selects_motion_not_leading_cover_and_checks_acceptance(tmp_path):
    from copy import deepcopy

    from pipeline.ensemble.export_policy import native_source_plan

    path = tmp_path/'source.mp4'
    clip(path, width=1280, height=720)
    probe = _probe(path, tools()[1])
    for stream in probe['streams']:
        stream['index'] += 1
    probe['streams'].insert(0, {'index': 0, 'codec_type': 'video', 'width': 320, 'height': 180,
                               'disposition': {'attached_pic': 1}})
    accepted = contract(path)
    plan = native_source_plan([probe], [accepted])
    assert plan['sources'][0]['motion_stream_index'] == 1
    assert plan['width'] == 1280
    high_probe, high_contract = deepcopy(probe), deepcopy(accepted)
    high_probe['streams'][1].update(width=1920, height=1088)
    high_contract['measured_media'].update(width=1920, height=1088)
    small_probe, small_contract = deepcopy(probe), deepcopy(accepted)
    small_probe['streams'][1].update(width=1376, height=768)
    small_contract['measured_media'].update(width=1376, height=768)
    mixed = native_source_plan([high_probe, small_probe], [high_contract, small_contract])
    assert mixed['sources'][1]['transform']['scaled_height'] == 1070
    assert mixed['sources'][1]['transform']['pad_top'] == 8  # Exact yuv420 chroma placement, not9.
    wrong = deepcopy(accepted)
    wrong['measured_media']['width'] = 1920
    with pytest.raises(ExportRuntimeError, match='exact accepted'):
        native_source_plan([probe], [wrong])
    wrong = deepcopy(accepted)
    wrong['delivery']['end_ms'] -= 42
    with pytest.raises(ExportRuntimeError, match='exact accepted'):
        native_source_plan([probe], [wrong])


@pytest.mark.asyncio
async def test_cloud_export_retains_old_bytes_and_rehydrates_native_master(tmp_path):
    from tests.test_ms_cloud_artifacts import StorageDouble
    from pipeline.production.board import digest
    from pipeline.production.output import ProductionOutput

    db = StorageDouble()
    service = ProductionOutput(db, namespace='native-export-test')
    identity = {'project_id': 'test-project', 'user_id': db.user}
    run_id = str(uuid4())
    revision = {'story_revision': 'story-1', 'board_revision': 'board-1'}
    production_snapshot = {'run': {'run_id': run_id, 'project_id': identity['project_id']}, 'clips': []}
    moment_snapshot, video_snapshot = {'moments': []}, {'decisions': []}

    async def rpc(name, _args):
        if name == 'morpheuswire_observed_generated_progress':
            # Synthetic accepted authority for this FFmpeg/storage unit test;
            # actual observer admission is exercised by PostgreSQL smoke.
            count = len(production_snapshot['clips']) if _args['p_stage'] == 'clips' else 0
            return {'total': count, 'accepted': count}
        return {'morpheuswire_production_output_snapshot': production_snapshot,
            'morpheuswire_director_moment_snapshot': moment_snapshot,
            'morpheuswire_director_video_decision_snapshot': video_snapshot}[name]

    db.rpc = rpc
    sources = []
    rows = []
    for index in range(2):
        path = tmp_path/f'source{index}.mp4'
        await asyncio.to_thread(clip, path, width=1920 if index == 0 else 1280,
            height=1088 if index == 0 else 720, stripes=index == 0)
        measured = contract(path)
        artifact = (await service.cloud.put(**identity, content=path.read_bytes(),
            role='clip', media_type='video/mp4')).reference()
        sources.append(path)
        rows.append({'id': 'clip-'+str(index+1), 'scene_id': 'scene-1', 'sequence': index+1,
            'generated_media_id': str(uuid4()), 'artifact': artifact,
            'delivery': measured['delivery'], 'measured_media': measured['measured_media']})
        production_snapshot['clips'].append({'clip_id': rows[-1]['id'],
            'generated_media_id': rows[-1]['generated_media_id']})
    projection = {'format': 'ms.production_output/v1', 'project_id': identity['project_id'],
        'run_id': run_id, 'revision_stamp': revision,
        'fingerprint': digest({'production': production_snapshot, 'director_moments': moment_snapshot,
            'video_decisions': video_snapshot}), 'stale': False, 'clips_complete': True, 'clips': rows}
    old_export = await asyncio.to_thread(export_ordered_clips, tmp_path, project_id=identity['project_id'],
        ordered_clip_paths=sources, variant='ms_final', output_dir=tmp_path/'first')
    old_raw = (tmp_path/'first'/Path(old_export.artifact_id).name).read_bytes()
    assert old_export.resolution == '1280x720'
    old = (await service.cloud.put(**identity, content=old_raw, role='export',
        media_type='video/mp4')).reference()
    for path in sources:
        path.unlink()
    result = await service.export(**identity, projection=projection, kind='film', destination=tmp_path/'first')
    _, manifest_raw = await service.cloud.read(**identity, artifact_id=result['manifest']['artifact_id'])
    manifest = json.loads(manifest_raw)
    assert manifest['resolution'] == '1920x1088'
    assert result['artifact']['sha256'] != old['sha256']
    assert manifest['export_policy']['format'] == MS_NATIVE_SOURCE_POLICY
    assert [s['accepted_source']['artifact'] for s in manifest['export_policy']['sources']] == [
        row['artifact'] for row in projection['clips']]
    shutil.rmtree(tmp_path/'first')
    assert (await service.cloud.read(**identity, artifact_id=old['artifact_id']))[1] == old_raw
    recovered = await service.export(**identity, projection=projection, kind='film', destination=tmp_path/'fresh')
    _, recovered_raw = await service.cloud.read(**identity, artifact_id=recovered['artifact']['artifact_id'])
    assert recovered_raw == recovered['path'].read_bytes()
    assert next(s for s in _probe(recovered['path'], tools()[1])['streams']
                if s['codec_type'] == 'video')['height'] == 1088
