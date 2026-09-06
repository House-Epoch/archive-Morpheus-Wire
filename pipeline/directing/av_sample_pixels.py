"""Prove archived sample pixels belong to exact full-video frames, without I/O authority."""
from __future__ import annotations

import hashlib
import io
import json
import re
import subprocess
from copy import deepcopy
from fractions import Fraction
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image, UnidentifiedImageError

from pipeline.directing.av_media import LIMITS, inspect_full_media
from pipeline.directing.av_profiles import AVAuditError
from pipeline.directing.prompts import DirectorInputError
from pipeline.directing.video_samples import _decode

# This distinct prototype covers the installed opening/midpoint/near-end plan.
# More archived samples need an explicit resource/profile review, never trimming.
MAX_SAMPLES = 3
REFERENCE_KEYS = {'artifact_id', 'sha256', 'media_type', 'durable_uri'}


def _sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _run(args: list[str]) -> bytes:
    try:
        result = subprocess.run(args, stdin=subprocess.DEVNULL, capture_output=True,
                                timeout=LIMITS.decoder_timeout_seconds, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise AVAuditError('Sample pixel decoder unavailable or timed out') from exc
    if result.returncode:
        raise AVAuditError('Sample pixel decoder failed; original evidence must be retained')
    return result.stdout


def _rgb(raw: bytes) -> tuple[int, int, bytes]:
    if (not isinstance(raw, bytes) or not 0 < len(raw) <= LIMITS.images.max_image_bytes
            or raw[:8] != b'\x89PNG\r\n\x1a\n' or len(raw) < 26 or raw[24] != 8):
        raise AVAuditError('Sample proof requires bounded original eight-bit PNG pixels')
    try:
        with Image.open(io.BytesIO(raw)) as image:
            if (image.format != 'PNG' or image.n_frames != 1 or image.mode not in {'RGB', 'RGBA', 'L', 'LA'}
                    or not 0 < image.width * image.height <= LIMITS.images.max_pixels):
                raise AVAuditError('Sample PNG has unsupported pixel geometry or representation')
            image.verify()
        with Image.open(io.BytesIO(raw)) as image:
            image.load()
            if 'A' in image.getbands() and image.getchannel('A').getextrema() != (255, 255):
                raise AVAuditError('Transparent sample pixels cannot be replaced by opaque MP4 evidence')
            return image.width, image.height, image.convert('RGB').tobytes()
    except (OSError, UnidentifiedImageError, Image.DecompressionBombError) as exc:
        raise AVAuditError('Original sample PNG cannot be decoded completely') from exc


def reproduce_video_sample_pixels(raw_mp4: bytes, sample_records: list[dict],
                                  sample_bytes: dict[str, bytes]) -> dict:
    """Pure local derivation; caller authenticates and copies all original cloud refs.

    No historical evidence is edited. Pixel equality is local decoded RGB
    equality, never a claim about provider preprocessing or attention.
    """
    if not isinstance(raw_mp4, bytes) or not 0 < len(raw_mp4) <= LIMITS.max_video_bytes:
        raise AVAuditError('Exact bounded original MP4 bytes required')
    if not isinstance(sample_records, list) or not 1 <= len(sample_records) <= MAX_SAMPLES:
        raise AVAuditError('An explicit bounded sample list is required')
    timestamps, refs = [], []
    for record in sample_records:
        if not isinstance(record, dict) or set(record) != {'timestamp_ms', 'artifact'}:
            raise AVAuditError('Exact original timestamp and artifact mapping required')
        timestamp, ref = record['timestamp_ms'], record['artifact']
        if (type(timestamp) is not int or not 0 <= timestamp < LIMITS.max_duration_ms
                or not isinstance(ref, dict) or set(ref) != REFERENCE_KEYS
                or any(not isinstance(ref[key], str) or not ref[key] for key in REFERENCE_KEYS)
                or ref['media_type'] != 'image/png' or not re.fullmatch('[0-9a-f]{64}', ref['sha256'])):
            raise AVAuditError('Original sample timestamp or exact PNG reference is invalid')
        timestamps.append(timestamp)
        refs.append(ref)
    if sorted(set(timestamps)) != timestamps:
        raise AVAuditError('Original sample timestamps must be ordered and unique')
    if not isinstance(sample_bytes, dict) or set(sample_bytes) != {ref['artifact_id'] for ref in refs}:
        raise AVAuditError('Every original sample must have exact bytes; unused bytes are forbidden')
    originals = []
    for ref in refs:
        raw = sample_bytes[ref['artifact_id']]
        if not isinstance(raw, bytes) or _sha(raw) != ref['sha256']:
            raise AVAuditError('Original sample bytes differ from their archived SHA')
        originals.append(_rgb(raw))
    if sum(len(raw) for raw in sample_bytes.values()) > LIMITS.images.max_total_bytes:
        raise AVAuditError('Original sample bytes exceed the finite proof resource bound')
    try:
        full, _ = inspect_full_media(raw_mp4)
        measured, reproduced = _decode(raw_mp4, tuple(timestamps), LIMITS)
    except DirectorInputError as exc:
        raise AVAuditError('Exact complete source or original sampling cannot be decoded') from exc
    if measured != {key: full['measured_media'][key] for key in measured}:
        raise AVAuditError('Source measurement changed between complete and sample decoding')
    decoder = {}
    for executable in ('ffmpeg', 'ffprobe'):
        version = _run([executable, '-version'])
        try:
            label = version.decode('utf-8', errors='strict').splitlines()[0]
        except (UnicodeError, IndexError) as exc:
            raise AVAuditError('Exact sample decoder version is unavailable') from exc
        if not label.startswith(executable + ' version '):
            raise AVAuditError('Exact sample decoder version is unavailable')
        decoder[executable] = {'version': label,
                               'version_output_sha256': _sha(version)}
    bindings = []
    with TemporaryDirectory(prefix='morpheus-av-sample-proof-') as directory:
        source = Path(directory) / 'source.mp4'
        source.write_bytes(raw_mp4)
        stream = full['motion_stream']
        try:
            time_base = Fraction(stream['time_base'])
            frames = json.loads(_run(['ffprobe', '-v', 'error', '-protocol_whitelist', 'file,pipe',
                '-select_streams', str(stream['index']), '-show_frames', '-show_entries',
                'frame=best_effort_timestamp', '-of', 'json', str(source)]))['frames']
            ticks = [int(row['best_effort_timestamp']) for row in frames]
            points = [tick * time_base for tick in ticks]
            if (time_base <= 0 or len(points) != full['motion_frame_count']
                    or points != [Fraction(index, 24) for index in range(len(points))]):
                raise ValueError('Source is not exact zero-origin 24fps')
        except (KeyError, TypeError, ValueError, ZeroDivisionError) as exc:
            raise AVAuditError('Exact source frame PTS and time base required') from exc
        for timestamp, ref, original, sample in zip(timestamps, refs, originals, reproduced, strict=True):
            requested = Fraction(timestamp, 1000)
            index = next((i for i, point in enumerate(points) if point >= requested), None)
            if index is None:
                raise AVAuditError('Requested sample has no decoded frame at or after its timestamp')
            sampled = _rgb(sample)
            width, height, pixels = original
            if original != sampled or (width, height) != (measured['width'], measured['height']):
                raise AVAuditError('Archived sample pixels do not match the exact source sampling')
            # Independently select by decoded frame number. This ties the old
            # output-seek PNG to actual PTS rather than assuming a rounding rule.
            frame = _run(['ffmpeg', '-v', 'error', '-xerror', '-nostdin', '-protocol_whitelist', 'file,pipe',
                '-i', str(source), '-map', '0:' + str(stream['index']), '-vf', f'select=eq(n\\,{index})',
                '-frames:v', '1', '-fps_mode', 'passthrough', '-pix_fmt', 'rgb24',
                '-f', 'rawvideo', 'pipe:1'])
            if frame != pixels:
                raise AVAuditError('Legacy sample pixels differ from the exact selected source frame PTS')
            bindings.append({'sample_reference': deepcopy(ref), 'sample_sha256': ref['sha256'],
                'requested_timestamp_ms': timestamp, 'frame_index': index, 'motion_stream_index': stream['index'],
                'pts': ticks[index], 'time_base': str(time_base), 'pts_seconds': str(points[index]),
                'pts_ms': str(points[index] * 1000), 'width': width, 'height': height,
                'pixel_format': 'rgb24', 'pixel_sha256': _sha(pixels), 'decoded_pixels_equal': True})
    return {'format': 'ms.av_sample_pixel_proof/v1', 'source_sha256': _sha(raw_mp4),
        'sample_semantics': 'first_decoded_frame_at_or_after_timestamp', 'samples': bindings,
        'decoder': decoder, 'full_media_evidence': full, 'automatic_acceptance': False,
        'provider_frame_coverage_verified': False, 'provider_preprocessing_equivalence_verified': False}
