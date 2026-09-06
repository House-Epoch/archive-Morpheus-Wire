"""Real FFmpeg regressions for paid MP4 decoding, with no provider requests."""
import shutil
import subprocess

import pytest

from pipeline.directing.media import DirectorMediaLimits
from pipeline.directing.prompts import DirectorInputError
from pipeline.directing.video_samples import VideoEvidenceLimits, _decode
from tests.test_ms_director_media import pixels


def test_attached_cover_picture_is_not_a_second_motion_track(tmp_path):
    if not shutil.which('ffmpeg') or not shutil.which('ffprobe'):
        pytest.skip('Actual FFmpeg decode tools required')
    cover = tmp_path/'cover.png'
    cover.write_bytes(pixels('blue', (64, 48)))
    base = ['ffmpeg', '-v', 'error', '-nostdin', '-f', 'lavfi', '-i', 'testsrc2=size=64x48:rate=24',
        '-i', str(cover), '-map', '0:v', '-map', '1:v', '-t', '1', '-c:v:0', 'libx264', '-c:v:1', 'mjpeg']
    path = tmp_path/'with-cover.mp4'
    subprocess.run([*base, '-disposition:v:1', 'attached_pic', str(path)], check=True, capture_output=True)
    limits = VideoEvidenceLimits(DirectorMediaLimits(4, 1_000_000, 4_000_000, 100_000))
    measured, frames = _decode(path.read_bytes(), (0, 500), limits)
    assert measured['duration_ms'] == 1000 and measured['width'] == 64 and len(frames) == 2
    assert frames[0] != frames[1]  # actual motion frames, not the attached still
    two_tracks = tmp_path/'two-tracks.mp4'
    subprocess.run(['ffmpeg', '-v', 'error', '-nostdin', '-i', str(path), '-map', '0:0', '-map', '0:0',
        '-c', 'copy', str(two_tracks)], check=True, capture_output=True)
    with pytest.raises(DirectorInputError, match='single-stream'):
        _decode(two_tracks.read_bytes(), (), limits)
