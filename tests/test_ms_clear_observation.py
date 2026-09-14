from pipeline.directing.clear_observation import build_clear_clip_observation, build_clear_frame_observation
from pipeline.directing.observed_state import FORMAT as STATE_FORMAT


def test_build_clear_frame_observation_bare():
    obs = build_clear_frame_observation(
        observation_id='observation_1', artifact_id='art_1', frame_id='frame_1',
        context_manifest_id='ctx_1', require_state=False)
    assert obs['recommendation'] == 'accept'
    assert obs['artifact_id'] == 'art_1'
    assert obs['differences'] == []
    assert 'observed_state' not in obs


def test_build_clear_frame_observation_with_state():
    obs = build_clear_frame_observation(
        observation_id='observation_1', artifact_id='art_1', frame_id='frame_1',
        context_manifest_id='ctx_1', require_state=True)
    assert obs['observed_state']['format'] == STATE_FORMAT
    assert obs['observed_state']['kind'] == 'frame'
    assert obs['observed_state']['ending_evidence_artifact_ids'] == []


def test_build_clear_clip_observation_is_truthful_sampled_telemetry():
    obs = build_clear_clip_observation(
        observation_id='observation_2', artifact_id='clip_art_1', clip_id='clip_1',
        context_manifest_id='ctx_1', require_state=True)
    assert obs['modality'] == 'sampled_video'
    assert obs['recommendation'] == 'accept' and obs['differences'] == []
    assert obs['uncertainties']
    assert obs['observed_state']['kind'] == 'clip_ending'
    assert obs['observed_state']['ending_evidence_artifact_ids'] == ['clip_art_1']
