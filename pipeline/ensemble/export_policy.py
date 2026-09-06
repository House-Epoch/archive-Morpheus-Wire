"""Measured, acceptance-bound geometry for the MS native-resolution delivery."""
from __future__ import annotations

from fractions import Fraction

MS_NATIVE_SOURCE_POLICY = 'ms.native_source_export/v1'


def native_source_plan(probes: list[dict], contracts: list[dict]) -> dict:
    from pipeline.ensemble.export_runtime import ExportRuntimeError

    def reject():
        raise ExportRuntimeError('Native export requires exact accepted source geometry, timing and audio')

    if not probes or len(probes) != len(contracts):
        reject()
    sources = []
    for probe, contract in zip(probes, contracts, strict=True):
        streams = probe.get('streams', [])
        motion = [s for s in streams if s.get('codec_type') == 'video'
                  and s.get('disposition', {}).get('attached_pic') != 1]
        audio = [s for s in streams if s.get('codec_type') == 'audio']
        if len(motion) != 1 or len(audio) != 1:
            reject()
        video = motion[0]
        measured = contract.get('measured_media', {})
        delivery = contract.get('delivery', {})
        try:
            width, height = int(video['width']), int(video['height'])
            frames = int(video['nb_frames'])
            rate = Fraction(video['avg_frame_rate'])
            duration = round(float(probe['format']['duration']) * 1000)
            sar = video.get('sample_aspect_ratio', '1:1')
            motion_ms = round(int(video['duration_ts']) * Fraction(video['time_base']) * 1000)
            audio_ms = round(int(audio[0]['duration_ts']) * Fraction(audio[0]['time_base']) * 1000)
        except (KeyError, TypeError, ValueError, ZeroDivisionError, OverflowError):
            reject()
        if (width <= 0 or height <= 0 or width % 2 or height % 2
                or width * height > 16_777_216 or rate != 24 or frames <= 0
                or sar not in {'1:1', 'N/A'}
                or measured.get('width') != width or measured.get('height') != height
                or measured.get('frame_rate') != '24/1' or measured.get('motion_frame_count') != frames
                or measured.get('duration_ms') != duration or measured.get('motion_duration_ms') != motion_ms
                or measured.get('audio_duration_ms') != audio_ms
                or measured.get('has_audio_stream') is not True
                or measured.get('audio_stream_count') != 1
                or delivery.get('start_ms') != 0 or delivery.get('end_ms') != duration
                or abs(motion_ms - round(frames * 1000 / 24)) > 1):
            reject()
        sources.append({'width': width, 'height': height, 'motion_stream_index': video['index'],
            'audio_stream_index': audio[0]['index'], 'frame_count': frames,
            'duration_ms': duration, 'motion_duration_ms': motion_ms,
            'accepted_source': contract})
    width = max(s['width'] for s in sources)
    height = max(s['height'] for s in sources)
    if width * height > 16_777_216:
        raise ExportRuntimeError('Native export canvas exceeds the installed pixel bound')
    for source in sources:
        # The bounding canvas is never smaller than a source. Fit uniformly,
        # round down only to encoder-safe even pixels, then center without crop.
        factor = min(Fraction(width, source['width']), Fraction(height, source['height']))
        scaled_width = int(source['width'] * factor) // 2 * 2
        scaled_height = int(source['height'] * factor) // 2 * 2
        source['transform'] = {'source_width': source['width'], 'source_height': source['height'],
            'scaled_width': scaled_width, 'scaled_height': scaled_height,
            # yuv420 requires even chroma offsets. Record the exact FFmpeg
            # placement instead of claiming a center offset it would round.
            'pad_left': (width-scaled_width)//4*2, 'pad_top': (height-scaled_height)//4*2,
            'crop': None}
    return {'format': MS_NATIVE_SOURCE_POLICY, 'width': width, 'height': height,
        'frame_rate': '24/1', 'sources': sources,
        'video': {'codec': 'h264', 'encoder': 'libx264', 'crf': 18, 'preset': 'veryfast', 'pixel_format': 'yuv420p'},
        'audio': {'codec': 'aac', 'sample_rate': 48000, 'channels': 2,
                  'padding': 'preserve_picture', 'loudness': {'integrated_lufs': -16, 'true_peak_db': -1.5, 'range_lu': 11}},
        'quality': 'native_resolution_delivery_not_lossless'}
