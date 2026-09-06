"""Full-source and paid-recovery failures found during independent review."""
import json
import subprocess
from types import SimpleNamespace

import httpx
import pytest

from pipeline.directing import av_media
from pipeline.directing.av_profiles import AUDIO, AV, AVAuditError, profile
from pipeline.directing.av_transport import ReplicateAVTransport
from pipeline.production.av_observation import PaidAVObservation
from tests.test_ms_av_observation import _observation, clip, terminal  # noqa: F401


def test_short_motion_with_long_audio_is_not_full_timeline_evidence(tmp_path):
    path = tmp_path/'one-frame.mp4'
    subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i',
                    'color=red:size=320x180:rate=24:duration=0.041666667',
                    '-f', 'lavfi', '-i', 'sine=sample_rate=48000:duration=4',
                    '-c:v', 'libx264', '-c:a', 'aac', str(path)], check=True)
    with pytest.raises(AVAuditError, match='complete source duration'):
        av_media.inspect_full_media(path.read_bytes())


@pytest.mark.parametrize('failure', [OSError('missing decoder'), subprocess.TimeoutExpired('ffprobe', 60)])
def test_av_specific_decoder_errors_are_domain_errors(monkeypatch, failure):
    monkeypatch.setattr(av_media, '_decode', lambda *_args, **_kwargs:
                        ({'frame_rate': '24/1', 'has_audio_stream': True}, []))

    def fail(*_args, **_kwargs):
        raise failure

    monkeypatch.setattr(av_media.subprocess, 'run', fail)
    with pytest.raises(AVAuditError, match='unavailable or timed out') as caught:
        av_media.inspect_full_media(b'synthetic exact bytes')
    assert caught.value.__cause__ is failure


@pytest.mark.parametrize('row', [{}, {'best_effort_timestamp_time': None},
                               {'best_effort_timestamp_time': 'not numeric'},
                               {'best_effort_timestamp_time': 0, 'pkt_duration_time': 'nan'}])
def test_malformed_frame_timing_is_not_full_source_evidence(monkeypatch, row):
    monkeypatch.setattr(av_media, '_decode', lambda *_args, **_kwargs:
                        ({'frame_rate': '24/1', 'has_audio_stream': True}, []))
    streams = {'streams': [{'index': 0, 'codec_type': 'video'},
                           {'index': 1, 'codec_type': 'audio', 'channels': 1}]}

    def result(args, **_kwargs):
        body = {'frames': [row]} if '-show_frames' in args else streams
        return SimpleNamespace(returncode=0, stdout=json.dumps(body).encode())

    monkeypatch.setattr(av_media.subprocess, 'run', result)
    with pytest.raises(AVAuditError, match='timestamps'):
        av_media.inspect_full_media(b'synthetic exact bytes')


@pytest.mark.asyncio
async def test_model_metadata_bound_stops_stream_before_reading_the_rest():
    class Oversize(httpx.AsyncByteStream):
        count = 0
        closed = False

        async def __aiter__(self):
            for _ in range(10):
                self.count += 1
                yield b'x'*1_000_000

        async def aclose(self):
            self.closed = True

    stream, methods = Oversize(), []

    def provider(request):
        methods.append(request.method)
        return httpx.Response(200, stream=stream)

    transport = ReplicateAVTransport(api_key='synthetic', _transport=httpx.MockTransport(provider))
    try:
        with pytest.raises(AVAuditError, match='unsubmitted'):
            await transport.verify_profile({'profile': profile(AV)})
        assert methods == ['GET'] and stream.count == 5 and stream.closed
    finally:
        await transport.aclose()


@pytest.mark.asyncio
@pytest.mark.parametrize('identity', [AV, AUDIO])
@pytest.mark.parametrize('case', ['huge_integer', 'overflowing_exponent', 'nested_overflow'])
async def test_oversized_json_timestamp_settles_with_warning_and_replays_without_post(clip, identity, case):  # noqa: F811
    methods = []
    end = 10**400 if case == 'huge_integer' else float('inf') if case == 'overflowing_exponent' else 1
    output = {'segments': [{'start': 0, 'end': end, 'text': 'untrusted transcript'}]}
    if case == 'nested_overflow':
        output['provider_metadata'] = {'untrusted': [float('inf')]}

    def provider(request):
        methods.append(request.method)
        raw = json.dumps(terminal(identity, output=output)).replace('Infinity', '1e309').encode()
        return httpx.Response(201, content=raw)

    db, service, request, args = await _observation(clip, identity, provider)
    if identity == AV:
        findings = {'source_sha256': request['source_reference']['sha256'],
                    'visual_findings': [{'start_ms': 0, 'end_ms': end, 'observation': 'untrusted'}],
                    'dialogue': [], 'speaker_matches': [], 'uncertainties': ['advisory'],
                    'automatic_acceptance': False}
        if case == 'nested_overflow':
            findings['provider_metadata'] = {'untrusted': [float('inf')]}
        output = [json.dumps(findings)]
    try:
        result = await service.execute(**args)
        assert result['status'] == 'report_with_warnings' and len(db.settlements) == 1
        if case != 'huge_integer':
            _, raw = await service.cloud.read(project_id=args['project_id'], user_id=args['user_id'],
                                              artifact_id=result['output_reference']['artifact_id'])
            assert json.loads(raw)['findings'] is None
        assert await PaidAVObservation(db, transport=service.transport).execute(**args) == result
        assert methods == ['POST'] and result['automatic_acceptance'] is False
    finally:
        await service.transport.aclose()
