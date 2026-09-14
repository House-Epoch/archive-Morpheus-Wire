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


def schema_for_evidence(allowed_evidence_ids: set[str] | frozenset[str]) -> dict:
    """Return the observed-state schema closed over the supplied evidence set."""
    schema = deepcopy(SCHEMA)
    evidence_ids = sorted(allowed_evidence_ids)
    evidence_property = {**_TEXTS, 'items': {**_TEXT, 'enum': evidence_ids}}
    claim = schema['properties']['characters']['additionalProperties']['additionalProperties']
    # The same claim object is shared by the generated schema branches, so
    # replace each branch explicitly rather than mutating the module constant.
    for group_name in ('characters', 'props'):
        schema['properties'][group_name]['additionalProperties']['additionalProperties'] = {
            **claim, 'properties': {**claim['properties'],
                'evidence_artifact_ids': {**evidence_property, 'minItems': 1}}}
    for group_name in ('camera', 'lighting', 'continuity'):
        group = schema['properties'][group_name]
        group['additionalProperties'] = {
            **group['additionalProperties'], 'properties': {
                **group['additionalProperties']['properties'],
                'evidence_artifact_ids': {**evidence_property, 'minItems': 1}}}
    schema['properties']['ending_evidence_artifact_ids'] = evidence_property
    return schema


def output_schema(legacy: dict, allowed_evidence_ids: set[str] | frozenset[str]) -> dict:
    schema = deepcopy(legacy)
    definition = schema['$defs']['ArtifactObservation']
    definition['properties']['observed_state'] = schema_for_evidence(allowed_evidence_ids)
    definition['required'].append('observed_state')
    schema['$defs']['ObservationEvidence']['properties']['artifact_id'] = {
        'type': 'string', 'enum': sorted(allowed_evidence_ids)}
    return schema



async def validate_observation(value: dict, *, require_state: bool = False) -> None:
    await contract_call({'operation': 'validate', 'type': 'ArtifactObservation',
                         'value': story_atom_observation(value)})
    state = value.get('observed_state')
    if state is None:
        if require_state or 'observed_state' in value:
            raise DirectorInputError('New observation requires explicit generated visual state')
        return
    evidence = {row['artifact_id'] for row in value['evidence']}
    errors = list(Draft202012Validator(schema_for_evidence(evidence)).iter_errors(state))
    if errors:
        raise DirectorInputError('Invalid Morpheus observed visual state: ' + errors[0].json_path)
    if state['kind'] != ('frame' if value['modality'] == 'still' else 'clip_ending'):
        raise DirectorInputError('Observed state modality differs from inspected media')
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
