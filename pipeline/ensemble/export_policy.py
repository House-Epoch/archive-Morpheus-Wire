"""Measured, acceptance-bound geometry for the MS native-resolution delivery."""
from __future__ import annotations

import math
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
            motion_seconds = int(video['duration_ts']) * Fraction(video['time_base'])
            audio_seconds = int(audio[0]['duration_ts']) * Fraction(audio[0]['time_base'])
            motion_ms, audio_ms = round(motion_seconds * 1000), round(audio_seconds * 1000)
        except (KeyError, TypeError, ValueError, ZeroDivisionError, OverflowError):
            reject()
        if (width <= 0 or height <= 0 or width % 2 or height % 2
                or width * height > 16_777_216 or rate != 24 or frames <= 0
                or sar not in {'1:1', 'N/A'}
                or measured.get('width') != width or measured.get('height') != height
                or measured.get('duration_ms') != duration
                or measured.get('has_audio_stream') is not True
                or delivery.get('start_ms') != 0 or delivery.get('end_ms') != duration
                or abs(motion_ms - round(frames * 1000 / 24)) > 1):
            reject()
        extended = {'duration_ms': duration, 'width': width, 'height': height,
            'frame_rate': '24/1', 'motion_frame_count': frames, 'motion_duration_ms': motion_ms,
            'audio_duration_ms': audio_ms, 'audio_stream_count': 1, 'has_audio_stream': True}
        # Acceptance historically persists the basic _decode shape. Additional
        # measurements belong to this export's exact source bytes; never rewrite
        # or pretend those fields existed in the immutable accepted take.
        if any(measured[key] != value for key, value in extended.items() if key in measured):
            reject()
        # The accepted duration is rounded to milliseconds. Avoid inventing an
        # extra frame for its <=0.5ms representation error, while retaining every
        # measured audio sample and holding the last picture for a real tail.
        required_end = max(motion_seconds, audio_seconds, Fraction(2*duration-1, 2000))
        output_frames = max(frames, math.ceil(required_end * 24))
        if not -1 <= output_frames * 1000 / 24 - duration <= 1000 / 24 + 1:
            raise ExportRuntimeError('Native export cannot carry the accepted audio within the duration allowance')
        sources.append({'width': width, 'height': height, 'motion_stream_index': video['index'],
            'audio_stream_index': audio[0]['index'], 'frame_count': frames,
            'output_frame_count': output_frames, 'source_measurement': extended,
            'hold_transform': {'kind': 'repeat_last_picture', 'added_frames': output_frames-frames,
                'duration_seconds': (output_frames-frames)/24, 'reason': 'carry_complete_accepted_interval'},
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
