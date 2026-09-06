"""Real FFmpeg sample/frame proof; no provider, cloud writes or quality attestation."""
import hashlib
import io
import json
import subprocess
from copy import deepcopy
from fractions import Fraction
from uuid import uuid4

import pytest
from PIL import Image

from pipeline.directing import av_sample_pixels
from pipeline.directing.av_media import LIMITS
from pipeline.directing.av_profiles import AVAuditError
from pipeline.directing.av_sample_pixels import reproduce_video_sample_pixels
from pipeline.directing.video_samples import _decode


def _clip(path, *, rate=24, motion_seconds=5, audio_seconds=5, pattern='testsrc2', audio=True):
    separator = ':' if '=' in pattern else '='
    command = ['ffmpeg', '-v', 'error', '-nostdin', '-f', 'lavfi', '-i',
        f'{pattern}{separator}size=160x90:rate={rate}:duration={motion_seconds}']
    if audio:
        command += ['-f', 'lavfi', '-i', f'sine=frequency=440:sample_rate=48000:duration={audio_seconds}']
    command += ['-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-c:a', 'aac', str(path)]
    subprocess.run(command, capture_output=True, check=True, timeout=30)
    return path.read_bytes()


def _sample(raw, timestamp):
    _, images = _decode(raw, (timestamp,), LIMITS)
    return images[0]


def _record(raw, timestamp=4800):
    identity = str(uuid4())
    return {'timestamp_ms': timestamp, 'artifact': {'artifact_id': identity,
        'sha256': hashlib.sha256(raw).hexdigest(), 'media_type': 'image/png',
        'durable_uri': 'supabase://project-assets/test/'+identity+'.png'}}


@pytest.fixture(scope='module')
def source(tmp_path_factory):
    return _clip(tmp_path_factory.mktemp('sample-proof')/'source.mp4')


@pytest.fixture(scope='module')
def original(source):
    return _sample(source, 4800)


def _prove(source, original, *, timestamp=4800):
    record = _record(original, timestamp)
    return reproduce_video_sample_pixels(source, [record], {record['artifact']['artifact_id']: original})


def test_non_grid_sample_binds_exact_source_pixels_actual_pts_and_decoder(source, original):
    record = _record(original)
    supplied = [record]
    before = deepcopy(supplied)
    proof = reproduce_video_sample_pixels(source, supplied, {record['artifact']['artifact_id']: original})
    sample = proof['samples'][0]
    assert supplied == before
    assert sample['requested_timestamp_ms'] == 4800 and sample['frame_index'] == 116
    assert Fraction(sample['pts_seconds']) == Fraction(29, 6)
    assert Fraction(sample['pts_ms']) == Fraction(14500, 3)
    assert sample['pts'] * Fraction(sample['time_base']) == Fraction(29, 6)
    assert sample['motion_stream_index'] == proof['full_media_evidence']['motion_stream']['index']
    assert sample['sample_reference'] == record['artifact']
    assert sample['sample_sha256'] == hashlib.sha256(original).hexdigest()
    with Image.open(io.BytesIO(original)) as image:
        assert sample['pixel_sha256'] == hashlib.sha256(image.convert('RGB').tobytes()).hexdigest()
    assert (sample['width'], sample['height'], sample['pixel_format']) == (160, 90, 'rgb24')
    assert proof['source_sha256'] == hashlib.sha256(source).hexdigest()
    assert proof['full_media_evidence']['all_packets_decoded']
    assert proof['full_media_evidence']['motion_frame_count'] == 120
    assert proof['decoder']['ffmpeg']['version'].startswith('ffmpeg version ')
    assert proof['decoder']['ffprobe']['version'].startswith('ffprobe version ')
    assert not proof['automatic_acceptance'] and not proof['provider_frame_coverage_verified']
    assert not proof['provider_preprocessing_equivalence_verified']
    assert 'source.mp4' not in json.dumps(proof)


def test_reencoded_png_preserves_pixels_without_claiming_same_encoder_bytes(source, original):
    with Image.open(io.BytesIO(original)) as image:
        output = io.BytesIO()
        image.save(output, format='PNG', compress_level=0)
    alternate = output.getvalue()
    assert alternate != original
    proof = _prove(source, alternate)
    assert proof['samples'][0]['sample_sha256'] == hashlib.sha256(alternate).hexdigest()
    assert proof['samples'][0]['decoded_pixels_equal'] is True


def test_one_changed_pixel_with_valid_new_png_hash_is_rejected(source, original):
    with Image.open(io.BytesIO(original)) as image:
        edited = image.convert('RGB')
        red, green, blue = edited.getpixel((3, 4))
        edited.putpixel((3, 4), ((red+1) % 256, green, blue))
        output = io.BytesIO()
        edited.save(output, format='PNG')
    with pytest.raises(AVAuditError, match='pixels do not match'):
        _prove(source, output.getvalue())


def test_unchanged_png_cannot_be_assigned_a_different_timestamp(source, original):
    with pytest.raises(AVAuditError, match='pixels do not match'):
        _prove(source, original, timestamp=1000)


def test_different_source_clip_cannot_reuse_sample_proof(tmp_path, original):
    other = _clip(tmp_path/'other.mp4', pattern='color=blue')
    with pytest.raises(AVAuditError, match='pixels do not match'):
        _prove(other, original)


@pytest.mark.parametrize('change', ['sha', 'missing', 'unused', 'negative', 'boolean', 'duplicate', 'unordered'])
def test_exact_original_mapping_is_required_before_decoding(source, original, change, monkeypatch):
    row = _record(original)
    records, images = [row], {row['artifact']['artifact_id']: original}
    if change == 'sha':
        row['artifact']['sha256'] = '0'*64
    elif change == 'missing':
        images.clear()
    elif change == 'unused':
        images['unrelated'] = original
    elif change == 'negative':
        row['timestamp_ms'] = -1
    elif change == 'boolean':
        row['timestamp_ms'] = True
    elif change == 'duplicate':
        records.append(deepcopy(row))
    else:
        records.append({**deepcopy(row), 'timestamp_ms': 0})

    def forbidden(_raw):
        raise AssertionError('Invalid mapping reached source decoder')

    monkeypatch.setattr(av_sample_pixels, 'inspect_full_media', forbidden)
    with pytest.raises(AVAuditError):
        reproduce_video_sample_pixels(source, records, images)


def test_transparency_is_not_discarded_when_comparing_rgb(source, original):
    with Image.open(io.BytesIO(original)) as image:
        image = image.convert('RGBA')
        image.putalpha(0)
        output = io.BytesIO()
        image.save(output, format='PNG')
    with pytest.raises(AVAuditError, match='Transparent'):
        _prove(source, output.getvalue())


@pytest.mark.parametrize('kind', ['non24', 'audio_tail', 'no_audio', 'corrupt'])
def test_unsupported_complete_source_never_becomes_sample_equivalence(tmp_path, original, kind):
    if kind == 'corrupt':
        raw = b'not an MP4'
    else:
        raw = _clip(tmp_path/'invalid.mp4', rate=30 if kind == 'non24' else 24,
            motion_seconds=1, audio_seconds=1.04 if kind == 'audio_tail' else 1,
            audio=kind != 'no_audio')
    with pytest.raises(AVAuditError):
        _prove(raw, original, timestamp=0)


def test_shared_content_addressed_sample_keeps_each_timestamp_binding(tmp_path):
    source = _clip(tmp_path/'still.mp4', pattern='color=red', motion_seconds=1, audio_seconds=1)
    original = _sample(source, 0)
    first = _record(original, 0)
    second = {**deepcopy(first), 'timestamp_ms': 500}
    proof = reproduce_video_sample_pixels(source, [first, second], {first['artifact']['artifact_id']: original})
    assert [sample['frame_index'] for sample in proof['samples']] == [0, 12]
    assert proof['samples'][0]['pixel_sha256'] == proof['samples'][1]['pixel_sha256']


def test_actual_pts_are_verified_independently_of_legacy_seek(source, original, monkeypatch):
    actual = av_sample_pixels._run

    def wrong_pts(args):
        result = actual(args)
        if '-show_frames' in args:
            payload = json.loads(result)
            payload['frames'][116]['best_effort_timestamp'] += 1
            return json.dumps(payload).encode()
        return result

    monkeypatch.setattr(av_sample_pixels, '_run', wrong_pts)
    with pytest.raises(AVAuditError, match='frame PTS'):
        _prove(source, original)
