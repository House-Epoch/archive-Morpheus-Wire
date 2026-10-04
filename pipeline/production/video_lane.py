"""Morpheus-owned default video assignment for finished Director storyboards."""
from __future__ import annotations

import re
from uuid import UUID, uuid5

from pipeline.directing.contract_version import lane_format, version_fields

DEFAULT_LANE = 'morpheus.default_video_lane/v1'
INTENT_MARKER = 'morpheus.video_assignment/v1'


class VideoLaneError(ValueError):
    pass


def validate_default_lane(lane: dict, *, revision_stamp: dict, director_contract_version: str | None,
                          minimum_duration_ms: int = 1000) -> None:
    """Validate only the Morpheus contract; Story Atom does not author this lane."""
    expected_format = 'morpheus.clip_lane/v2' if director_contract_version else 'morpheus.clip_lane/v1'
    if (not isinstance(lane, dict) or lane.get('format') != expected_format
            or lane.get('planner') != DEFAULT_LANE or lane.get('revision_stamp') != revision_stamp
            or lane.get('director_contract_version') != director_contract_version):
        raise VideoLaneError('Morpheus default video lane must match the exact run revision and version')
    intents = lane.get('clip_intents')
    if not isinstance(intents, list) or len(intents) != 1:
        raise VideoLaneError('Default video lane must contain exactly one standalone clip assignment')
    item = intents[0]
    required = {'format', 'clip_id', 'scene_id', 'look_snapshot_id', 'chr_ids', 'offscreen_entity_ids',
        'required_variant_ids', 'locks', 'allowed_changes', 'base_design', 'duration_authority', 'brief'}
    if (not isinstance(item, dict) or item.get('format') != INTENT_MARKER
            or not required.issubset(item) or any(not isinstance(item.get(key), list)
                for key in ('chr_ids', 'offscreen_entity_ids', 'required_variant_ids', 'locks', 'allowed_changes'))
            or not item['chr_ids']
            or any(not isinstance(identity, str) or not identity.strip() for identity in item['chr_ids'])
            or len(item['chr_ids']) != len(set(item['chr_ids']))
            or not all(isinstance(item.get(key), str) and item[key].strip()
                for key in ('clip_id', 'scene_id', 'look_snapshot_id'))
            or not isinstance(item.get('brief'), str) or not item['brief'].strip()):
        raise VideoLaneError('Default clip assignment has an invalid Morpheus shape')
    duration = item.get('duration_authority')
    timing = item.get('base_design')
    valid_duration_authority = (isinstance(duration, dict)
        and duration.get('mode') in {'director_selectable', 'fixed'}
        and (duration.get('mode') != 'fixed' or duration.get('fixed_ms') == duration.get('minimum_ms') == duration.get('maximum_ms'))
        and (duration.get('mode') != 'director_selectable' or duration.get('fixed_ms') is None))
    if (type(minimum_duration_ms) is not int or not 1000 <= minimum_duration_ms <= 30000
            or not isinstance(timing, dict) or type(timing.get('target_duration_ms')) is not int
            or not isinstance(timing.get('dialogue_timing'), list)
            or not valid_duration_authority
            or any(type(duration.get(key)) is not int for key in ('minimum_ms', 'maximum_ms', 'locked_dialogue_ms'))
            or not minimum_duration_ms <= duration['minimum_ms'] <= timing['target_duration_ms'] <= duration['maximum_ms']
            or duration['locked_dialogue_ms'] != 0):
        raise VideoLaneError('Default clip duration must be a preferred value inside Morpheus bounds')
    if not re.fullmatch(r'clip_[0-9a-f]{32}', item['clip_id']):
        raise VideoLaneError('Default clip assignment identity is invalid')


def default_video_lane(*, run_id: str, revision_stamp: dict, scene_id: str,
                       look: dict, chronology_ids: list[str], preferred_duration_ms: int = 5000,
                       brief: str | None = None, duration_selectable: bool = True,
                       maximum_duration_ms: int = 8000, minimum_duration_ms: int = 1000,
                       director_contract_version: str | None = None) -> dict:
    if (type(minimum_duration_ms) is not int or not 1000 <= minimum_duration_ms <= 30000
            or type(maximum_duration_ms) is not int or not minimum_duration_ms <= maximum_duration_ms <= 30000
            or type(preferred_duration_ms) is not int
            or not minimum_duration_ms <= preferred_duration_ms <= maximum_duration_ms):
        raise VideoLaneError('Preferred video duration must fit the authorized run duration bound')
    if not chronology_ids or any(not isinstance(identity, str) or not identity.strip()
                                  for identity in chronology_ids):
        raise VideoLaneError('Default video assignment requires exact accepted Story Atom chronology IDs')
    run_uuid = UUID(run_id)
    clip_id = 'clip_' + uuid5(run_uuid, 'morpheus.default_video_lane/v1').hex
    duration_authority = ({'mode': 'director_selectable', 'fixed_ms': None,
        'minimum_ms': minimum_duration_ms, 'maximum_ms': maximum_duration_ms, 'locked_dialogue_ms': 0}
        if duration_selectable else {'mode': 'fixed', 'fixed_ms': preferred_duration_ms,
            'minimum_ms': preferred_duration_ms, 'maximum_ms': preferred_duration_ms,
            'locked_dialogue_ms': 0})
    intent = {'format': INTENT_MARKER, 'clip_id': clip_id, 'scene_id': scene_id,
        'look_snapshot_id': look['snapshot_id'], 'chr_ids': list(dict.fromkeys(chronology_ids)),
        'offscreen_entity_ids': [], 'required_variant_ids': [], 'locks': [],
        'allowed_changes': ['operation', *(['target_duration_ms'] if duration_selectable else []), 'selected_frame_ids', 'references',
            'camera_motion', 'performance', 'transition'],
        'duration_authority': duration_authority,
        'base_design': {'operation': 'image_to_video', 'target_duration_ms': preferred_duration_ms,
            'dialogue_timing': []},
        'brief': (brief.strip() if isinstance(brief, str) and brief.strip()
            else 'Create one standalone video from the completed generated storyboard. The default preferred duration is five seconds; choose the duration that best realizes the visible action within the authorized route and run limits.')}
    intent.update(version_fields({'director_contract_version': director_contract_version}
        if director_contract_version else {}))
    lane = {'format': lane_format({'director_contract_version': director_contract_version}
        if director_contract_version else {}), 'planner': DEFAULT_LANE,
        'revision_stamp': revision_stamp, 'clip_intents': [intent]}
    lane.update(version_fields({'director_contract_version': director_contract_version}
        if director_contract_version else {}))
    validate_default_lane(lane, revision_stamp=revision_stamp,
        director_contract_version=director_contract_version, minimum_duration_ms=minimum_duration_ms)
    return lane
