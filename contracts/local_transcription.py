"""Optional local-only Whisper check. Never downloads a model or calls a service."""
import os
from pathlib import Path


def transcribe(path):
    model_path=os.environ.get('MORPHEUS_WHISPER_MODEL_PATH')
    if not model_path or not Path(model_path).is_dir():
        raise RuntimeError('local Whisper model is not configured')
    from faster_whisper import WhisperModel
    model=WhisperModel(model_path,device='cpu',compute_type='int8',local_files_only=True)
    segments,_=model.transcribe(str(path),beam_size=5)
    return ' '.join(segment.text for segment in segments)
