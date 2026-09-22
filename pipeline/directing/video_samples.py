"""Cloud derivation of explicitly limited temporal evidence from exact clips.

Samples cannot establish intervening action or audible dialogue. The complete
source, exact timestamps and that limitation remain paired in the director's
input. Disk is temporary decode scratch and is discarded before returning.
"""
from __future__ import annotations

import asyncio
import json
import subprocess
from collections.abc import Sequence
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path
from tempfile import TemporaryDirectory

from pipeline.directing.media import DirectorMediaLimits, _dimensions
from pipeline.directing.prompts import DirectorInputError
from pipeline.production.artifacts import CloudArtifacts

# (duration numerator, duration denominator, offset in milliseconds), in
# opening/midpoint/near-end order. Capacity and actual sampling share this plan.
# Future sample pixels are unknown, so reserve one slot per point even when
# identical decoded images might later share a content-addressed artifact.
VIDEO_OBSERVER_SAMPLE_PLAN = ((0, 1, 0), (1, 2, 0), (1, 1, -200))


def video_observer_sample_timestamps(target_duration_ms: int) -> tuple[int, ...]:
    """Keep the existing requested-timeline samples, including short-clip deduplication."""
    if type(target_duration_ms) is not int or target_duration_ms < 1:
        raise DirectorInputError('Video observation requires a positive integer target duration')
    return tuple(sorted({max(0, target_duration_ms * numerator // denominator + offset)
                         for numerator, denominator, offset in VIDEO_OBSERVER_SAMPLE_PLAN}))


@dataclass(frozen=True)
class VideoEvidenceLimits:
    images: DirectorMediaLimits
    max_video_bytes: int = 100_000_000
    max_duration_ms: int = 60_000
    max_samples: int = 16
    decoder_timeout_seconds: int = 45

    def validate(self) -> None:
        self.images.validate()
        if any(type(value) is not int or value < 1 for value in (
                self.max_video_bytes, self.max_duration_ms, self.max_samples, self.decoder_timeout_seconds)):
            raise DirectorInputError('Explicit positive video evidence limits required')


def _decode(raw: bytes, timestamps: tuple[int, ...], limits: VideoEvidenceLimits, *, include_frame_rate=False, full_stream_decode=False, include_track_timing=False, plan_from_measured_duration=False) -> tuple[dict, list[bytes]]:
    with TemporaryDirectory(prefix='morpheus-video-evidence-') as scratch:
        source = Path(scratch)/'source.mp4'
        source.write_bytes(raw)

        def run(command: list[str]) -> bytes:
            try:
                result = subprocess.run(command, stdin=subprocess.DEVNULL, capture_output=True,
                                        timeout=limits.decoder_timeout_seconds, check=False)
            except (OSError, subprocess.TimeoutExpired) as exc:
                raise DirectorInputError('Video evidence decoder unavailable or timed out') from exc
            if result.returncode:
                raise DirectorInputError('Video evidence decoding failed; source media is retained')
            return result.stdout

        probe = json.loads(run(['ffprobe', '-v', 'error', '-protocol_whitelist', 'file,pipe',
            '-show_entries', 'format=duration,format_name:stream=index,codec_type,width,height,avg_frame_rate,duration_ts,time_base,nb_frames:stream_disposition=attached_pic',
            '-of', 'json', str(source)]))
        try:
            duration_ms = round(float(probe['format']['duration'])*1000)
        except (KeyError, ValueError, OverflowError) as exc:
            raise DirectorInputError('Source video has no finite measured duration') from exc
        streams = probe.get('streams', [])
        # MP4 may carry a cover thumbnail as an attached picture stream. It is
        # not a second motion track; retain the exact source bytes and select
        # the sole non-attached video by its absolute stream index.
        videos = [stream for stream in streams if stream.get('codec_type') == 'video'
            and stream.get('disposition', {}).get('attached_pic') != 1]
        if ('mp4' not in probe['format'].get('format_name', '').split(',') or len(videos) != 1
                or not 0 < duration_ms <= limits.max_duration_ms
                or videos[0].get('width', 0)*videos[0].get('height', 0) > limits.images.max_pixels):
            raise DirectorInputError('Source is not a supported bounded single-stream MP4')
        if plan_from_measured_duration:
            # The authored target can be longer than the returned file. The
            # near-end sample is target-200ms, which is then outside the
            # measured duration. Replan from the measured duration; a caller
            # timestamp at or past that duration still fails below.
            # Empty timestamps stay a measure-only probe for acceptance.
            timestamps = video_observer_sample_timestamps(duration_ms)
        if any(timestamp >= duration_ms for timestamp in timestamps):
            raise DirectorInputError('Requested sample lies outside measured source duration')
        if full_stream_decode:
            # Decode every packet in the sole motion track and every audio
            # track. ffprobe alone can report a valid header for corrupt media.
            run(['ffmpeg', '-v', 'error', '-xerror', '-nostdin', '-protocol_whitelist', 'file,pipe',
                '-i', str(source), '-map', '0:'+str(videos[0]['index']), '-map', '0:a?',
                '-f', 'null', '-'])
        samples = []
        for timestamp in timestamps:
            png = run(['ffmpeg', '-v', 'error', '-nostdin', '-protocol_whitelist', 'file,pipe',
                '-i', str(source), '-ss', f'{timestamp/1000:.3f}', '-frames:v', '1',
                '-map', '0:'+str(videos[0]['index']), '-f', 'image2pipe', '-c:v', 'png', 'pipe:1'])
            if not png or len(png) > limits.images.max_image_bytes:
                raise DirectorInputError('Decoded sample exceeds its image bound or is absent')
            _dimensions(png, 'image/png', limits.images.max_pixels)
            samples.append(png)
        try:
            rate = Fraction(videos[0].get('avg_frame_rate', '0/1'))
            frame_rate = f'{rate.numerator}/{rate.denominator}' if rate > 0 else None
        except (ValueError, ZeroDivisionError):
            frame_rate = None
        track_timing = {}
        if include_track_timing:
            def milliseconds(stream):
                try:
                    return round(int(stream['duration_ts']) * Fraction(stream['time_base']) * 1000)
                except (KeyError, TypeError, ValueError, ZeroDivisionError):
                    return None
            audios = [stream for stream in streams if stream.get('codec_type') == 'audio']
            try:
                frame_count = int(videos[0]['nb_frames'])
            except (KeyError, TypeError, ValueError):
                frame_count = None
            track_timing = {'motion_duration_ms': milliseconds(videos[0]),
                'audio_duration_ms': milliseconds(audios[0]) if len(audios) == 1 else None,
                'audio_stream_count': len(audios), 'motion_frame_count': frame_count}
        measured = {'duration_ms': duration_ms, 'width': videos[0]['width'], 'height': videos[0]['height'],
                **({'frame_rate': frame_rate} if include_frame_rate else {}),
                **track_timing,
                **({'full_stream_decode_passed': True} if full_stream_decode else {}),
                'has_audio_stream': any(stream.get('codec_type') == 'audio' for stream in streams)}
        if plan_from_measured_duration:
            measured['resolved_timestamps_ms'] = list(timestamps)
        return measured, samples


async def derive_video_samples(*, cloud: CloudArtifacts, project_id: str, user_id: str,
                               reference: dict, clip_id: str, timestamps_ms: Sequence[int],
                               limits: VideoEvidenceLimits, plan_from_measured_duration: bool = False) -> dict:
    limits.validate()
    if type(plan_from_measured_duration) is not bool:
        raise DirectorInputError('Measured sample plan selection must be explicit')
    timestamps = tuple(timestamps_ms)
    if plan_from_measured_duration:
        if timestamps:
            raise DirectorInputError('Measured sample plan does not accept caller timestamps')
    elif (not clip_id or not timestamps or len(timestamps) > limits.max_samples
            or any(type(timestamp) is not int or timestamp < 0 for timestamp in timestamps)
            or tuple(sorted(set(timestamps))) != timestamps):
        raise DirectorInputError('Video samples require explicit ordered unique nonnegative timestamps')
    if not clip_id:
        raise DirectorInputError('Video samples require explicit ordered unique nonnegative timestamps')
    artifact, raw = await cloud.read(project_id=project_id, user_id=user_id,
        artifact_id=reference.get('artifact_id'), maximum_bytes=limits.max_video_bytes)
    if artifact.reference() != reference or artifact.role != 'clip' or artifact.media_type != 'video/mp4':
        raise DirectorInputError('Video samples require the exact pinned cloud clip')
    probe, samples = await asyncio.to_thread(
        _decode, raw, timestamps, limits, plan_from_measured_duration=plan_from_measured_duration)
    if plan_from_measured_duration:
        timestamps = tuple(probe.pop('resolved_timestamps_ms'))
    if len(timestamps) > limits.max_samples:
        raise DirectorInputError('Video samples require explicit ordered unique nonnegative timestamps')
    if sum(map(len, samples)) > limits.images.max_total_bytes:
        raise DirectorInputError('Video samples exceed the configured total image byte bound')
    derived = []
    for timestamp, content in zip(timestamps, samples, strict=True):
        sample = await cloud.put(project_id=project_id, user_id=user_id, content=content,
                                 media_type='image/png', role='video_sample')
        derived.append({'timestamp_ms': timestamp, 'artifact': sample.reference()})
    record = {'format': 'morpheus.video_samples/v1', 'source': reference, 'clip_id': clip_id,
        'representation': 'temporal_samples', 'sample_semantics': 'first_decoded_frame_at_or_after_timestamp',
        'measured_media': probe, 'samples': derived, 'audio_inspected': False,
        'limitations': ['Discrete samples do not establish intervening performance or exact audible dialogue.']}
    manifest = await cloud.put(project_id=project_id, user_id=user_id,
        content=json.dumps(record, sort_keys=True, ensure_ascii=False, separators=(',', ':')).encode(),
        media_type='application/json', role='manifest')
    return {'manifest': manifest.reference(), 'evidence': record}
