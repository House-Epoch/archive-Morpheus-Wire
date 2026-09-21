"""Morpheus-owned generated-media facts, alongside the strict legacy observation.

Only acceptance makes these facts predecessor state. No Story Atom write occurs.
"""
from copy import deepcopy
from jsonschema import Draft202012Validator
from pipeline.directing.prompts import DirectorInputError
from pipeline.storyatom.contracts import contract_call

FORMAT = 'morpheus.observed_visual_state/v1'
_TEXT = {'type': 'string', 'minLength': 1, 'pattern': r'\S'}
_TEXTS = {'type': 'array', 'items': _TEXT, 'uniqueItems': True}
_CLAIM = {'type': 'object', 'additionalProperties': False,
    'required': ['value', 'certainty', 'evidence_artifact_ids'], 'properties': {
        'value': {'anyOf': [_TEXT, {'type': 'null'}]},
        'certainty': {'enum': ['observed', 'uncertain']},
        'evidence_artifact_ids': {**_TEXTS, 'minItems': 1}}}
_PROPERTIES = {'type': 'object', 'additionalProperties': _CLAIM}
_SUBJECTS = {'type': 'object', 'additionalProperties': _PROPERTIES}
SCHEMA = {'type': 'object', 'additionalProperties': False,
    'required': ['format', 'kind', 'characters', 'props', 'camera', 'lighting', 'continuity',
                 'uncertainties', 'do_not_assume', 'ending_evidence_artifact_ids'],
    'properties': {'format': {'const': FORMAT}, 'kind': {'enum': ['frame', 'clip_ending']},
        'characters': _SUBJECTS, 'props': _SUBJECTS, 'camera': _PROPERTIES,
        'lighting': _PROPERTIES, 'continuity': _PROPERTIES,
        'uncertainties': _TEXTS, 'do_not_assume': _TEXTS,
        'ending_evidence_artifact_ids': _TEXTS}}


def story_atom_observation(value: dict) -> dict:
    projected = deepcopy(value)
    projected.pop('observed_state', None)
    return projected


EVIDENCE_CONTRACT = 'closed-artifacts/v1'


def schema_for_evidence(allowed_evidence_ids: set[str] | frozenset[str]) -> dict:
    """Close observed-state claims over exact supplied evidence identities."""
    schema = deepcopy(SCHEMA)
    ids = sorted(allowed_evidence_ids)
    def close(node):
        if not isinstance(node, dict):
            return
        for key, value in node.items():
            if key in {'evidence_artifact_ids', 'ending_evidence_artifact_ids'} and isinstance(value, dict):
                # _TEXTS is shared with uncertainty/prohibition arrays in the
                # base schema. Replace this property, never mutate its alias.
                node[key] = {**value, 'items': {**_TEXT, 'enum': ids}}
            elif isinstance(value, dict):
                close(value)
            elif isinstance(value, list):
                for item in value:
                    close(item)
    close(schema)
    return schema


def output_schema(legacy: dict, allowed_evidence_ids: set[str] | frozenset[str] | None = None) -> dict:
    """Absent policy preserves historical observer schema bytes for recovery."""
    schema = deepcopy(legacy)
    definition = schema['$defs']['ArtifactObservation']
    definition['properties']['observed_state'] = (
        deepcopy(SCHEMA) if allowed_evidence_ids is None else schema_for_evidence(allowed_evidence_ids))
    definition['required'].append('observed_state')
    if allowed_evidence_ids is not None:
        schema['$defs']['ObservationEvidence']['properties']['artifact_id'] = {
            **schema['$defs']['ObservationEvidence']['properties']['artifact_id'],
            'enum': sorted(allowed_evidence_ids)}
    return schema


def coerce_artifact_observation(value: dict) -> dict:
    """Normalize ready observer envelopes to bare ArtifactObservation in place.

    Continuity prepare (media.py) reads settled attempt bytes directly. Legacy
    attempts may still store director-style envelopes; acceptance provenance
    keeps that artifact id, but every consumer needs the inner observation.
    """
    if not isinstance(value, dict):
        raise DirectorInputError('Observation must be a JSON object')
    if value.get('agent_role') == 'observer' and isinstance(value.get('result'), dict):
        if value.get('status') != 'ready':
            raise DirectorInputError('Only a ready observer envelope can be used as an observation')
        inner = value['result']
        if not isinstance(inner, dict):
            raise DirectorInputError('Observer envelope result must be a JSON object')
        value.clear()
        value.update(inner)
    return value


async def validate_observation(value: dict, *, require_state: bool = False) -> None:
    coerce_artifact_observation(value)
    await contract_call({'operation': 'validate', 'type': 'ArtifactObservation',
                         'value': story_atom_observation(value)})
    state = value.get('observed_state')
    if state is None:
        if require_state or 'observed_state' in value:
            raise DirectorInputError('New observation requires explicit generated visual state')
        return
    errors = list(Draft202012Validator(SCHEMA).iter_errors(state))
    if errors:
        raise DirectorInputError('Invalid Morpheus observed visual state: ' + errors[0].json_path)
    if state['kind'] != ('frame' if value['modality'] == 'still' else 'clip_ending'):
        raise DirectorInputError('Observed state modality differs from inspected media')
    evidence = {row['artifact_id'] for row in value['evidence']}
    if not set(state['ending_evidence_artifact_ids']) <= evidence:
        raise DirectorInputError('Ending state cites unavailable evidence')
    if state['kind'] == 'frame' and state['ending_evidence_artifact_ids']:
        raise DirectorInputError('Still observation cannot claim clip ending evidence')
    claims = [claim for group in ('characters', 'props') for subject in state[group].values() for claim in subject.values()]
    claims += [claim for group in ('camera', 'lighting', 'continuity') for claim in state[group].values()]
    for claim in claims:
        if not set(claim['evidence_artifact_ids']) <= evidence:
            raise DirectorInputError('Observed fact cites unavailable evidence')
        if claim['certainty'] == 'observed' and claim['value'] is None:
            raise DirectorInputError('Unknown observation cannot become an observed fact')
        if claim['certainty'] == 'uncertain' and not state['uncertainties']:
            raise DirectorInputError('Uncertain claim requires retained uncertainty')
        if state['kind'] == 'clip_ending' and not set(claim['evidence_artifact_ids']) <= set(state['ending_evidence_artifact_ids']):
            raise DirectorInputError('Clip ending claims require ending evidence')
