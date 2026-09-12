"""Select existing subprocess types from immutable authored version evidence.

Absence means legacy, including on replay. This module never upgrades objects.
"""
from pipeline.directing.prompts import DirectorInputError

DIRECTOR_V2 = 'storyatom.director_semantics/v2'
VERSIONED_TYPES = frozenset({'CoveragePlan', 'FrameIntent', 'FrameDirection',
    'ClipIntent', 'ClipDesign', 'VideoDirection', 'AgentEnvelope', 'VideoToolDecision'})


def version(value: dict) -> str | None:
    selected = value.get('director_contract_version')
    if selected not in (None, DIRECTOR_V2):
        raise DirectorInputError('Unknown frozen Director contract version')
    if 'director_contract_version' in value and selected is None:
        raise DirectorInputError('Explicit Director contract version cannot be null')
    return selected


def type_for(name: str, value: dict) -> str:
    selected = version(value)
    return name + 'V2' if selected and name in VERSIONED_TYPES else name


def require_same_version(authority: dict, *objects: dict) -> str | None:
    selected = version(authority)
    if any(version(obj) != selected for obj in objects):
        raise DirectorInputError('Director contract differs from its frozen production authority')
    return selected


def version_fields(value: dict) -> dict:
    selected = version(value)
    return {'director_contract_version': selected} if selected else {}


def lane_format(value: dict) -> str:
    return 'morpheus.clip_lane/v2' if version(value) else 'morpheus.clip_lane/v1'
