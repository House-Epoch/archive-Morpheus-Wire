"""Pure contracts for the opt-in scene-independent Director path.

These checks do not select a provider, mutate a graph, reserve money, or provide
concurrency control. Callers must bind inputs to the saved run/graph revision and
perform fenced acceptance in PostgreSQL. Historical contracts are not converted.
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass

FORMAT = 'ms.sequential_direction/v1'
STORY_PROFILE = 'storyatom.semantic_only/v1'
CACHE_LAYOUT = 'ms.director_context_layout/v2'
SEMANTIC_WAVES = ('1', '2', '2.2', '2.5', '2.7', '3', '3.2', '3.4', '3.5')


class SequentialContractError(ValueError):
    """A declared input cannot support the requested sequential operation."""


def _identity(value: object, name: str, prefix: str | None = None) -> str:
    if (not isinstance(value, str) or not value or value != value.strip()
            or (prefix is not None and (not value.startswith(prefix) or len(value) == len(prefix)))):
        raise SequentialContractError(f'{name} requires an exact nonempty identity')
    return value


def _identities(values: object, name: str, prefix: str | None = None) -> tuple[str, ...]:
    if not isinstance(values, (list, tuple)):
        raise SequentialContractError(f'{name} must be an explicit list')
    result = tuple(_identity(value, name, prefix) for value in values)
    if len(result) != len(set(result)):
        raise SequentialContractError(f'{name} contains duplicate identities')
    return result


@dataclass(frozen=True)
class SequentialPolicy:
    """A saved creative frame limit, separate from financial authorization."""

    frame_budget: int
    story_revision: str
    format: str = FORMAT
    story_profile: str = STORY_PROFILE
    aspect_ratio: str = '16:9'
    preferred_video_resolution: str = '480p'
    delivery_video_resolution: str = '1080p'
    finishing_policy: str = 'upscale_selected_if_qualified'
    context_layout: str = CACHE_LAYOUT

    def __post_init__(self):
        if type(self.frame_budget) is not int or self.frame_budget < 1:
            raise SequentialContractError('frame_budget must be a positive integer')
        _identity(self.story_revision, 'story_revision')
        expected = {'format': FORMAT, 'story_profile': STORY_PROFILE,
                    'aspect_ratio': '16:9', 'preferred_video_resolution': '480p',
                    'delivery_video_resolution': '1080p',
                    'finishing_policy': 'upscale_selected_if_qualified',
                    'context_layout': CACHE_LAYOUT}
        if any(getattr(self, key) != value for key, value in expected.items()):
            raise SequentialContractError('Unsupported sequential policy; do not reinterpret saved runs')

    def document(self) -> dict:
        return asdict(self)

    @classmethod
    def from_document(cls, value: object) -> 'SequentialPolicy':
        if not isinstance(value, dict) or set(value) != set(cls.__dataclass_fields__):
            raise SequentialContractError('Saved sequential policy must be complete and versioned')
        try:
            return cls(**value)
        except TypeError as exc:
            raise SequentialContractError('Malformed sequential policy') from exc


def authoring_waves(*, freedom: str, expand_prompt: bool) -> tuple[str, ...]:
    """New profile only. No scene construction, scene fan-out, or continuation."""
    if freedom not in {'strict', 'balanced', 'creative'} or type(expand_prompt) is not bool:
        raise SequentialContractError('Explicit supported freedom and expansion policy required')
    if freedom == 'strict' and expand_prompt:
        raise SequentialContractError('Strict source extraction cannot enable story expansion')
    waves = tuple(wave for wave in SEMANTIC_WAVES if wave != '3.2' or freedom != 'strict')
    return (('0.5',) if expand_prompt else ()) + waves


def remaining_frame_slots(policy: SequentialPolicy, accepted_frame_ids: Sequence[str]) -> int:
    """Count selected story positions, not takes, references, clips, or upscales."""
    selected = _identities(accepted_frame_ids, 'accepted_frame_ids')
    if len(selected) > policy.frame_budget:
        raise SequentialContractError('Selected story frames exceed the saved creative budget')
    return policy.frame_budget - len(selected)


def admit_frame_position(policy: SequentialPolicy, accepted_frame_ids: Sequence[str], frame_id: str) -> int:
    """Pure preflight. Reaccepting the same frame is idempotent, not another slot.

    The database must repeat this check under the run lock at final acceptance.
    This function alone is not an atomic reservation or an authorization.
    """
    frame_id = _identity(frame_id, 'frame_id')
    remaining = remaining_frame_slots(policy, accepted_frame_ids)
    if frame_id in accepted_frame_ids:
        return remaining
    if remaining == 0:
        raise SequentialContractError('No story-frame position remains; do not silently expand the budget')
    return remaining - 1


def validate_story_completion(*, policy: SequentialPolicy, accepted_frame_ids: Sequence[str],
                              required_chr_ids: Sequence[str], required_dialogue_ids: Sequence[str],
                              coverage: Mapping[str, Mapping]) -> None:
    """Check explicit coverage; no fixed one-frame-per-event requirement."""
    remaining_frame_slots(policy, accepted_frame_ids)
    events = set(_identities(required_chr_ids, 'required_chr_ids', 'chr_'))
    dialogue = set(_identities(required_dialogue_ids, 'required_dialogue_ids'))
    if not events:
        raise SequentialContractError('Completion requires an explicit nonempty story-event roster')
    if not isinstance(coverage, Mapping) or set(coverage) != set(accepted_frame_ids):
        raise SequentialContractError('Coverage must name exactly the selected accepted frame positions')
    seen_events, seen_dialogue = set(), set()
    for row in coverage.values():
        if not isinstance(row, Mapping) or set(row) != {'chr_ids', 'dialogue_ids'}:
            raise SequentialContractError('Each frame requires explicit event and dialogue coverage')
        seen_events.update(_identities(row['chr_ids'], 'covered chr_ids', 'chr_'))
        seen_dialogue.update(_identities(row['dialogue_ids'], 'covered dialogue_ids'))
    if seen_events != events or seen_dialogue != dialogue:
        raise SequentialContractError('Story coverage is incomplete or names undeclared requirements')


def required_visible_states(appearances: Sequence[Mapping], *, duration_ms: int,
                            state_nodes: Mapping[str, Mapping],
                            cast_ages: Mapping[str, Sequence[str]]) -> tuple[str, ...]:
    """Validate declared clip-wide appearances against a resolved graph view.

    Include entrants even when start_ms > 0. Voice-only speakers stay separate.
    The semantic resolver must select the exact instant around state_trigger_
    changes before this boundary; this function never infers a state or age.
    State nodes are the original owner-authored fields, not display-name guesses.
    """
    if type(duration_ms) is not int or duration_ms < 1:
        raise SequentialContractError('duration_ms must be a positive integer')
    if not isinstance(appearances, (list, tuple)):
        raise SequentialContractError('appearances must be an explicit list')
    if not isinstance(state_nodes, Mapping) or not isinstance(cast_ages, Mapping):
        raise SequentialContractError('Resolved state and cast-age registries required')
    required = []
    resolved_intervals = {}
    for appearance in appearances:
        if not isinstance(appearance, Mapping) or set(appearance) != {
                'cast_id', 'age_id', 'base_state_id', 'condition_state_ids',
                'chr_id', 'lane_id', 'start_ms', 'end_ms', 'visible'}:
            raise SequentialContractError('Complete explicit appearance binding required')
        cast = _identity(appearance['cast_id'], 'cast_id', 'cast_')
        age = _identity(appearance['age_id'], 'age_id', 'age_')
        event = _identity(appearance['chr_id'], 'chr_id', 'chr_')
        lane = _identity(appearance['lane_id'], 'lane_id', 'lane_')
        ages = _identities(cast_ages.get(cast), 'cast ages', 'age_')
        if age not in ages:
            raise SequentialContractError('Appearance age does not belong to its declared cast')
        start, end = appearance['start_ms'], appearance['end_ms']
        if type(start) is not int or type(end) is not int or not 0 <= start < end <= duration_ms:
            raise SequentialContractError('Appearance interval is outside the intended clip')
        if type(appearance['visible']) is not bool:
            raise SequentialContractError('Appearance visibility must be explicit')
        if not appearance['visible']:
            if appearance['base_state_id'] is not None or appearance['condition_state_ids'] != []:
                raise SequentialContractError('Voice-only binding must not imply a visible appearance')
            continue
        base = _identity(appearance['base_state_id'], 'base_state_id', 'state_')
        overlays = _identities(appearance['condition_state_ids'], 'condition_state_ids', 'state_')
        if base in overlays:
            raise SequentialContractError('Wardrobe base cannot also be its condition overlay')
        identity = (cast, event, lane)
        realization = (age, base, frozenset(overlays))
        for previous_start, previous_end, previous_realization in resolved_intervals.get(identity, ()):
            if max(start, previous_start) < min(end, previous_end) and realization != previous_realization:
                raise SequentialContractError('Conflicting appearance states overlap for the same cast, event, and lane')
        resolved_intervals.setdefault(identity, []).append((start, end, realization))
        for state_id, kind in ((base, 'wardrobe'), *((item, 'condition') for item in overlays)):
            node = state_nodes.get(state_id)
            if not isinstance(node, Mapping) or node.get('cid') != state_id:
                raise SequentialContractError('Required state is absent from the resolved graph')
            if (node.get('cast_id') != cast or node.get('age_id') != age
                    or node.get('kind') != kind or node.get('lane') != lane
                    or event not in _identities(node.get('applies'), 'state applies', 'chr_')):
                raise SequentialContractError('State differs from cast, age, kind, event, or lane')
            if state_id not in required:
                required.append(state_id)
    return tuple(required)


def validate_state_reference_coverage(required_states: Sequence[str],
                                      supplied_state_ids: Sequence[str]) -> None:
    """A generic cast portrait cannot satisfy a state-specific requirement.

    Supplied IDs must come from verified selected artifact bindings. Merely
    listing a path or a catalog entry does not establish provider attachment.
    """
    required = set(_identities(required_states, 'required states', 'state_'))
    supplied = set(_identities(supplied_state_ids, 'supplied states', 'state_'))
    if not required <= supplied:
        raise SequentialContractError('Missing attached state references: ' + ', '.join(sorted(required-supplied)))
