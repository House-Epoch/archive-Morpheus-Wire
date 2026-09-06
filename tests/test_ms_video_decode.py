"""Real FFmpeg regressions for paid MP4 decoding, with no provider requests."""
import asyncio
import shutil
import subprocess

import pytest

from pipeline.directing.media import DirectorMediaLimits
from pipeline.directing.prompts import DirectorInputError
from pipeline.directing.video_samples import VideoEvidenceLimits, _decode
from pipeline.production.media_execution import PaidMediaExecution
from tests.test_ms_cloud_artifacts import StorageDouble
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
    assert 'frame_rate' not in measured  # existing immutable sample shape
    extended, _ = _decode(path.read_bytes(), (), limits, include_frame_rate=True)
    assert extended == {**measured, 'frame_rate': '24/1'}
    assert frames[0] != frames[1]  # actual motion frames, not the attached still
    two_tracks = tmp_path/'two-tracks.mp4'
    subprocess.run(['ffmpeg', '-v', 'error', '-nostdin', '-i', str(path), '-map', '0:0', '-map', '0:0',
        '-c', 'copy', str(two_tracks)], check=True, capture_output=True)
    with pytest.raises(DirectorInputError, match='single-stream'):
        _decode(two_tracks.read_bytes(), (), limits)


@pytest.mark.asyncio
async def test_quality_full_decode_rejects_truncated_video_with_valid_probe_header(tmp_path):
    if not shutil.which('ffmpeg') or not shutil.which('ffprobe'):
        pytest.skip('Actual FFmpeg decode tools required')
    path=tmp_path/'motion-audio.mp4'
    await asyncio.to_thread(subprocess.run,['ffmpeg','-v','error','-nostdin','-f','lavfi','-i','testsrc2=size=1280x720:rate=24',
        '-f','lavfi','-i','sine=frequency=440:sample_rate=48000','-t','4','-c:v','libx264','-preset','ultrafast',
        '-c:a','aac','-movflags','+faststart',str(path)],check=True,capture_output=True)
    raw=path.read_bytes()
    broken=raw[:len(raw)*2//3]
    limits=VideoEvidenceLimits(DirectorMediaLimits(4,4_000_000,16_000_000,4_000_000))
    header,_=_decode(broken,(),limits,include_frame_rate=True)
    assert header=={'duration_ms':4000,'width':1280,'height':720,'frame_rate':'24/1','has_audio_stream':True}
    with pytest.raises(DirectorInputError,match='decoding failed'):
        _decode(broken,(),limits,include_frame_rate=True,full_stream_decode=True)
    good,_=_decode(raw,(),limits,include_frame_rate=True,full_stream_decode=True)
    assert good=={**header,'full_stream_decode_passed':True}
    service=PaidMediaExecution(StorageDouble(),transport=None,category='video',limits=limits)
    observed=await service.inspect_output(broken,include_frame_rate=True)
    assert observed['measured_media']=={**header,'full_stream_decode_passed':False}
