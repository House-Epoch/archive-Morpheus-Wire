"""Deterministic clear observations for automatic_clear media (no observer model)."""
from __future__ import annotations

from pipeline.directing.observed_state import FORMAT as STATE_FORMAT


def build_clear_frame_observation(
    *,
    observation_id: str,
    artifact_id: str,
    frame_id: str,
    context_manifest_id: str,
    require_state: bool = False,
) -> dict:
    """Bare ArtifactObservation that satisfies acceptance/continuity without Grok.

    Telemetry only: recommendation accept, no differences. When director semantics
    require observed_state, emit an empty but schema-valid frame state citing the
    accepted still as ending-less evidence.
    """
    observation = {
        'observation_id': observation_id,
        'artifact_id': artifact_id,
        'intent_id': frame_id,
        'modality': 'still',
        'context_manifest_id': context_manifest_id,
        'recommendation': 'accept',
        'differences': [],
        'evidence': [{
            'artifact_id': artifact_id,
            'evidence_id': 'ev_automatic_clear',
            'description': 'Paid still accepted under automatic_clear without a separate observer model call.',
            'timestamp_ms': None,
        }],
        'facts': [],
        'uncertainties': [],
        'summary': 'Automatic clear acceptance evidence for this exact still.',
        'schema_version': '1.0.0',
    }
    if require_state:
        observation['observed_state'] = {
            'format': STATE_FORMAT,
            'kind': 'frame',
            'characters': {},
            'props': {},
            'camera': {},
            'lighting': {},
            'continuity': {},
            'uncertainties': [],
            'do_not_assume': [
                'No separate observer model inspected this still; continuity uses the accepted artifact and direction only.',
            ],
            'ending_evidence_artifact_ids': [],
        }
    return observation


def build_clear_clip_observation(
    *,
    observation_id: str,
    artifact_id: str,
    clip_id: str,
    context_manifest_id: str,
    require_state: bool = False,
) -> dict:
    """Truthful sampled-video telemetry for automatic_clear clip acceptance."""
    observation = {
        'observation_id': observation_id,
        'artifact_id': artifact_id,
        'intent_id': clip_id,
        'modality': 'sampled_video',
        'context_manifest_id': context_manifest_id,
        'recommendation': 'accept',
        'differences': [],
        'evidence': [{
            'artifact_id': artifact_id,
            'evidence_id': 'ev_automatic_clear',
            'description': 'Paid clip accepted under automatic_clear with measured sampled-video evidence.',
            'timestamp_ms': None,
        }],
        'facts': [],
        'uncertainties': [
            'No separate observer model inspected the complete performance or audio.',
        ],
        'summary': 'Automatic clear acceptance evidence for this exact measured clip.',
        'schema_version': '1.0.0',
    }
    if require_state:
        observation['observed_state'] = {
            'format': STATE_FORMAT,
            'kind': 'clip_ending',
            'characters': {},
            'props': {},
            'camera': {},
            'lighting': {},
            'continuity': {},
            'uncertainties': list(observation['uncertainties']),
            'do_not_assume': [
                'No separate observer model established an ending state for this clip.',
            ],
            'ending_evidence_artifact_ids': [artifact_id],
        }
    return observation
