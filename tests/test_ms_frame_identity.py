"""Frame-lane identity is coverage frame_id, never Story Atom event CIDs."""
import json
from pathlib import Path

from pipeline.directing.frame_identity import (
    adapt_frame_generation_payload,
    adapt_frame_retry_targets,
    load_frame_intents_from_project,
    normalize_frame_only_targets,
    sanitize_frame_lane_targets,
)
from pipeline.directing.prompts import DirectorInputError
from web.routes.workers import frame_generation_retry_targets
import pytest

HARBOR = json.loads(
    Path("tests/fixtures/ms_coverage/harbor_glass_frame_retry.json").read_text(encoding="utf-8")
)


COVERAGE = [{
    'frame_id': 'scene_0001_003',
    'evt_ids': [
        'evt_beat_scene_0001_0002_0001',
        'evt_beat_scene_0001_0002_0002',
        'evt_beat_scene_0002_0001_0001',
    ],
}]


def test_harbor_shaped_event_list_collapses_to_one_authored_slot():
    assert normalize_frame_only_targets(
        [
            'evt_beat_scene_0001_0002_0001',
            'evt_beat_scene_0001_0002_0002',
            'evt_beat_scene_0002_0001_0001',
        ],
        COVERAGE,
    ) == ['scene_0001_003']


def test_unmapped_events_are_unscoped_instead_of_poisoning_only():
    assert sanitize_frame_lane_targets(
        ['evt_beat_unknown', 'evt_beat_also_unknown'],
        COVERAGE,
    ) is None


def test_authoritative_adapter_rejects_unmapped_events_before_paid_dispatch():
    with pytest.raises(DirectorInputError, match='no authored frame slot'):
        sanitize_frame_lane_targets(
            ['evt_beat_unknown'], COVERAGE, fail_closed=True
        )


def test_frame_generation_retry_drops_event_cids_without_coverage():
    assert frame_generation_retry_targets(
        'frame_generation',
        ['evt_beat_scene_0001_0002_0001', 'evt_beat_scene_0001_0002_0002'],
    ) is None
    assert frame_generation_retry_targets(
        'reference_build',
        ['pkg_cast_mei'],
    ) == ('pkg_cast_mei',)


def test_harbor_live_json_maps_events_onto_authored_slots():
    mapped = sanitize_frame_lane_targets(
        HARBOR['retryTargets'], HARBOR['frame_intents'], fail_closed=True,
    )
    assert mapped == HARBOR['expected_mapped']
    assert len(HARBOR['retryTargets']) == 28
    assert len(mapped) == 16
    assert all(item.startswith('scene_') for item in mapped)
    assert frame_generation_retry_targets(
        'frame_generation',
        HARBOR['retryTargets'],
        HARBOR['frame_intents'],
    ) == tuple(HARBOR['expected_mapped'])


def test_harbor_payload_adapter_never_persists_event_cids(tmp_path):
    intent_dir = tmp_path / 'ms' / 'production' / 'intent' / 'artifact'
    intent_dir.mkdir(parents=True)
    (intent_dir / 'coverage.json').write_text(
        json.dumps({'frame_intents': HARBOR['frame_intents']}),
        encoding='utf-8',
    )
    payload = adapt_frame_generation_payload(
        {
            'retryTargets': list(HARBOR['retryTargets']),
            'failedItemIds': list(HARBOR['retryTargets']),
            'failedItems': [{'id': HARBOR['retryTargets'][0], 'error': 'director rejected'}],
        },
        load_frame_intents_from_project(tmp_path),
    )
    assert payload['retryTargets'] == HARBOR['expected_mapped']
    assert payload['failedItemIds'] == HARBOR['expected_mapped']
    assert payload['failedItems'][0]['id'] == 'scene_0001_001'
    assert payload['failedItems'][0]['event_cid'] == HARBOR['retryTargets'][0]
    assert not any(str(item).startswith('evt_') for item in payload['retryTargets'])


def test_ambiguous_event_mapping_fails_closed():
    with pytest.raises(DirectorInputError, match='multiple authored frame slots'):
        normalize_frame_only_targets(
            ['evt_shared'],
            [
                {'frame_id': 'frame_a', 'evt_ids': ('evt_shared',)},
                {'frame_id': 'frame_b', 'evt_ids': ('evt_shared',)},
            ],
        )


def test_adapter_checks_every_duplicate_preserving_unresolved_events():
    result = adapt_frame_retry_targets(
        ['evt_known', 'evt_known', 'evt_unknown'],
        [{'frame_id': 'frame_1', 'evt_ids': ['evt_known']}],
    )
    assert result == {
        'selected': ['evt_known', 'evt_unknown'],
        'mapped': ['frame_1'],
        'unresolved': ['evt_unknown'],
    }
