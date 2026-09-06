"""Exact full-clip/audio preparation in disposable scratch, then cloud evidence."""
from __future__ import annotations

import asyncio
import hashlib
import io
import json
import math
import subprocess
import wave
from itertools import pairwise
from pathlib import Path
from tempfile import TemporaryDirectory

from pipeline.directing.av_profiles import AVAuditError
from pipeline.directing.media import DirectorMediaLimits, _dimensions
from pipeline.directing.video_samples import VideoEvidenceLimits, _decode
from pipeline.production.board import canonical

LIMITS = VideoEvidenceLimits(DirectorMediaLimits(10, 7_000_000, 70_000_000, 8_300_000),
    max_video_bytes=100_000_000, max_duration_ms=15_064, max_samples=362, decoder_timeout_seconds=60)


def inspect_full_media(raw: bytes) -> tuple[dict, bytes]:
    measured, _ = _decode(raw, (), LIMITS, include_frame_rate=True,
        full_stream_decode=True, include_track_timing=True)
    if measured.get('frame_rate') != '24/1' or not measured.get('has_audio_stream'):
        raise AVAuditError('Operator audit requires a complete 24fps clip with an audio track')
    with TemporaryDirectory(prefix='morpheus-full-av-') as directory:
        path = Path(directory)/'clip.mp4'
        path.write_bytes(raw)

        def run(args):
            try:
                result = subprocess.run(args, capture_output=True, stdin=subprocess.DEVNULL,
                                        timeout=60, check=False)
            except (OSError, subprocess.TimeoutExpired) as exc:
                raise AVAuditError('Full audiovisual decoder unavailable or timed out') from exc
            if result.returncode:
                raise AVAuditError('Full audiovisual derivation failed; original cloud media retained')
            return result.stdout

        probe = json.loads(run(['ffprobe', '-v', 'error', '-protocol_whitelist', 'file,pipe',
            '-show_entries', 'stream=index,codec_type,sample_rate,channels,start_time,duration,time_base:stream_disposition=attached_pic',
            '-of', 'json', str(path)]))
        audio = [row for row in probe['streams'] if row['codec_type'] == 'audio']
        motion = [row for row in probe['streams'] if row['codec_type'] == 'video'
            and row.get('disposition', {}).get('attached_pic') != 1]
        if len(audio) != 1 or len(motion) != 1 or audio[0]['channels'] not in (1, 2):
            raise AVAuditError('One motion and one mono/stereo audio stream required')
        frames = json.loads(run(['ffprobe', '-v', 'error', '-protocol_whitelist', 'file,pipe',
            '-select_streams', str(motion[0]['index']), '-show_frames', '-show_entries',
            'frame=best_effort_timestamp_time,pkt_duration_time,duration_time', '-of', 'json', str(path)]))['frames']
        try:
            points = [float(row['best_effort_timestamp_time']) for row in frames]
            durations = [float(row.get('duration_time', row.get('pkt_duration_time'))) for row in frames]
        except (KeyError, TypeError, ValueError, OverflowError) as exc:
            raise AVAuditError('Exact finite source frame timestamps and durations required') from exc
        if (not 1 <= len(points) <= 362 or points[0] != 0 or any(not 0 <= point <= 16 for point in points)
                or any(not math.isfinite(value) or abs(value-1/24) > 0.00001 for value in durations)
                or any(abs(b-a-1/24) > 0.00001 for a, b in pairwise(points))):
            raise AVAuditError('Measured source frame timestamps do not support the exact 24fps audit')
        # Container duration can include a longer audio track. Contiguous
        # frame timestamps alone do not prove video covers that whole source.
        # Permit only the millisecond rounding of the measured container end.
        motion_end_ms = 1000*(points[-1]+durations[-1])
        if abs(motion_end_ms-measured['duration_ms']) > 1:
            raise AVAuditError('Motion frames do not cover the complete source duration')
        try:
            audio_origin = float(audio[0]['start_time'])
            if not math.isfinite(audio_origin) or not 0 <= audio_origin < measured['duration_ms']/1000:
                raise ValueError
        except (KeyError, TypeError, ValueError) as exc:
            raise AVAuditError('Audio requires an exact finite source timeline origin') from exc
        output = Path(directory)/'audio.wav'
        run(['ffmpeg', '-v', 'error', '-xerror', '-nostdin', '-protocol_whitelist', 'file,pipe',
            '-i', str(path), '-map', '0:'+str(audio[0]['index']), '-vn', '-c:a', 'pcm_s16le', str(output)])
        wav = output.read_bytes()
        with wave.open(io.BytesIO(wav), 'rb') as stream:
            pcm = {'sample_rate': stream.getframerate(), 'channels': stream.getnchannels(),
                   'sample_count': stream.getnframes(), 'sample_width_bytes': stream.getsampwidth()}
        if (pcm['sample_rate'] != int(audio[0]['sample_rate']) or pcm['channels'] != audio[0]['channels']
                or pcm['sample_count'] <= 0 or len(wav) > 10_000_000):
            raise AVAuditError('Complete derived PCM exceeds its finite audio contract')
        proof = {'format': 'ms.full_av_evidence/v1', 'source_sha256': hashlib.sha256(raw).hexdigest(),
            'measured_media': measured, 'motion_stream': motion[0], 'audio_stream': audio[0],
            'motion_frames': frames, 'motion_frame_count': len(frames), 'motion_end_ms': motion_end_ms,
            'requested_video_fps': 24,
            'all_packets_decoded': True, 'audio_pcm': pcm,
            'audio_transform': 'Decode complete sole audio stream to signed 16-bit PCM; no trim, resample, remix or gain change.',
            'pcm_timeline_origin_seconds': audio[0].get('start_time'),
            'semantic_audio_inspected': False, 'provider_frame_coverage_verified': False,
            'automatic_acceptance': False,
            'limitations': ['Complete decoded source is input evidence, not an assertion of provider attention.',
                'PCM quantizes decoded samples to 16-bit; original compressed audio remains in the exact MP4.']}
    return proof, wav


async def prepare_av_inputs(*, cloud, project_id: str, user_id: str, source_reference: dict,
                            context_reference: dict, image_references: list[dict]) -> dict:
    if len(image_references) > 10 or len({row['artifact_id'] for row in image_references}) != len(image_references):
        raise AVAuditError('All exact references must fit the 10 image audit bound without packing or dropping')
    source, raw = await cloud.read(project_id=project_id, user_id=user_id,
        artifact_id=source_reference['artifact_id'], maximum_bytes=100_000_000)
    if source.reference() != source_reference or source.role != 'clip' or source.media_type != 'video/mp4':
        raise AVAuditError('Exact owned complete MP4 clip required')
    context, context_raw = await cloud.read(project_id=project_id, user_id=user_id,
        artifact_id=context_reference['artifact_id'], maximum_bytes=4_000_000)
    if context.reference() != context_reference or context.role != 'manifest' or context.media_type != 'application/json':
        raise AVAuditError('Exact immutable authored audit context required')
    json.loads(context_raw)
    for reference in image_references:
        image, pixels = await cloud.read(project_id=project_id, user_id=user_id,
            artifact_id=reference['artifact_id'], maximum_bytes=7_000_000)
        if image.reference() != reference or image.media_type not in {'image/png', 'image/jpeg'}:
            raise AVAuditError('Exact original PNG/JPEG reference required')
        await asyncio.to_thread(_dimensions, pixels, image.media_type, 8_300_000)
    proof, wav = await asyncio.to_thread(inspect_full_media, raw)
    audio = await cloud.put(project_id=project_id, user_id=user_id, content=wav,
        media_type='audio/wav', role='observation')
    proof.update(source_reference=source_reference, audio_reference=audio.reference(),
        context_reference=context_reference, image_references=image_references)
    evidence = await cloud.put(project_id=project_id, user_id=user_id, content=canonical(proof),
        media_type='application/json', role='manifest')
    return {'evidence_reference': evidence.reference(), 'source_reference': source_reference,
        'audio_reference': audio.reference(), 'context_reference': context_reference,
        'image_references': image_references}
