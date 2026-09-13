"""Scheduler-owned v2 reference identities over exact cloud input candidates."""
from collections.abc import Mapping

from pipeline.directing.prompts import DirectorInputError
from pipeline.directing.sequential_contract import (
    SequentialContractError, validate_state_reference_coverage,
)

from pipeline.directing.reference_inputs import (
    CATALOG_REFERENCE_POLICY, CatalogReferenceError, CatalogReferenceInputs,
    validate_catalog_selection,
)

# Retained for exact saved experimental-request compatibility. New sequential
# requests use CATALOG_REFERENCE_POLICY and the existing reference catalog.
STATE_REFERENCE_POLICY = 'ms.state_reference_closure/v1'


def scheduler_bindings(selections) -> list[dict]:
    """One deterministic binding per eligible artifact; no identity-only ID pool.

    Analysis boards and rejected images have no provider roles and are excluded.
    The caller supplies the existing, ordered, merged source selections.
    """
    candidates = []
    for selection in selections:
        if not selection.allowed_reference_roles:
            continue
        candidates.append({'binding_id': 'ref_' + str(len(candidates) + 1),
            'artifact_id': selection.reference['artifact_id'],
            'allowed_roles': list(selection.allowed_reference_roles),
            'source_ids': list(selection.source_ids)})
    validate_candidates({'reference_candidates': candidates,
                         'reference_binding_ids': [row['binding_id'] for row in candidates]})
    return candidates


def validate_candidates(call: dict, selections=None) -> dict[str, dict]:
    candidates = call.get('reference_candidates')
    if not isinstance(candidates, list):
        raise DirectorInputError('V2 requires scheduler-owned reference candidates')
    for row in candidates:
        if not isinstance(row, dict) or set(row) != {'binding_id', 'artifact_id', 'allowed_roles', 'source_ids'}:
            raise DirectorInputError('Invalid scheduler reference candidate shape')
        if any(not isinstance(row[key], str) or not row[key] for key in ('binding_id', 'artifact_id')):
            raise DirectorInputError('Scheduler binding and artifact identity must be explicit')
        for key in ('allowed_roles', 'source_ids'):
            values = row[key]
            if (not isinstance(values, list) or not values
                    or any(not isinstance(item, str) or not item for item in values)
                    or len(values) != len(set(values))):
                raise DirectorInputError('Scheduler candidates require unique source identities and roles')
    identities = [row['binding_id'] for row in candidates]
    artifacts = [row['artifact_id'] for row in candidates]
    if (identities != call.get('reference_binding_ids') or len(set(identities)) != len(identities)
            or len(set(artifacts)) != len(artifacts)):
        raise DirectorInputError('Scheduler reference identities are ambiguous or changed')
    if selections is not None:
        selections = tuple(selections)
        selected_ids = [row.reference['artifact_id'] for row in selections]
        if len(selected_ids) != len(set(selected_ids)):
            raise DirectorInputError('Hydrated selections contain duplicate artifact identities')
        available = {row.reference['artifact_id']: row for row in selections}
        for row in candidates:
            selected = available.get(row['artifact_id'])
            if (selected is None or row['allowed_roles'] != list(selected.allowed_reference_roles)
                    or row['source_ids'] != list(selected.source_ids)):
                raise DirectorInputError('Scheduler reference differs from the exact hydrated candidate')
    return {row['binding_id']: row for row in candidates}


def validate_selected_bindings(call: dict, bindings: list[dict], *,
                               depicted_states_by_artifact: Mapping[str, tuple[str, ...]] | None = None,
                               catalog_inputs: CatalogReferenceInputs | None = None) -> None:
    """Check selected images against the explicitly saved reference policy.

    New catalog policy uses the existing approved cast/location/prop plates and
    actual attachments. It does not require a new depiction-certification pass.
    The earlier state policy retains its exact evidence argument for recovery.
    Neither runtime input may be populated from model-authored provenance.
    """
    candidates = validate_candidates(call)
    policy = call.get('reference_policy')
    if policy not in (None, STATE_REFERENCE_POLICY, CATALOG_REFERENCE_POLICY):
        raise DirectorInputError('Unsupported saved state-reference policy')
    if not isinstance(bindings, list) or any(not isinstance(row, dict) for row in bindings):
        raise DirectorInputError('Selected bindings must be a list of objects')
    if any(not isinstance(row.get('binding_id'), str) or not row['binding_id'] for row in bindings):
        raise DirectorInputError('Selected bindings require explicit binding identities')
    if policy == STATE_REFERENCE_POLICY and not isinstance(depicted_states_by_artifact, Mapping):
        raise DirectorInputError('State-reference policy requires verified depiction bindings')
    if policy == CATALOG_REFERENCE_POLICY:
        try:
            validate_catalog_selection(
                bindings, inputs=catalog_inputs,
                required_state_ids=call.get('required_state_ids'),
                required_variant_ids=call.get('required_reference_variant_ids'),
            )
        except CatalogReferenceError as exc:
            raise DirectorInputError(str(exc)) from exc
    supplied_states = set()
    for binding in bindings:
        original = candidates.get(binding.get('binding_id'))
        if original is None:
            raise DirectorInputError('Selected binding ID was not issued by the scheduler')
        if binding.get('artifact_id') != original['artifact_id']:
            raise DirectorInputError('Selected binding substituted its scheduler-authorized artifact')
        if binding.get('role') not in original['allowed_roles']:
            raise DirectorInputError('Selected binding changed its scheduler-authorized role')
        if binding.get('variant_id') is not None and binding['variant_id'] not in original['source_ids']:
            raise DirectorInputError('Selected binding substituted its scheduler-authorized source')
        if policy == STATE_REFERENCE_POLICY and binding.get('role') == 'state':
            variant = binding.get('variant_id')
            if not isinstance(variant, str) or not variant.startswith('state_'):
                raise DirectorInputError('State reference requires its explicit state variant')
            depicted = depicted_states_by_artifact.get(binding['artifact_id'])
            try:
                # This also rejects strings, empty IDs, and duplicate IDs.
                validate_state_reference_coverage([variant], depicted)
            except SequentialContractError as exc:
                raise DirectorInputError('Selected state lacks verified depiction evidence: ' + str(exc)) from exc
            if not set(depicted) <= set(original['source_ids']):
                raise DirectorInputError('Depicted states differ from the selected artifact source binding')
            # A composite may cover several states only when its verified
            # depiction manifest says so. An image's ancestors are not proof
            # that those people or conditions are visible in the result.
            supplied_states.update(depicted)
    if policy == STATE_REFERENCE_POLICY:
        try:
            validate_state_reference_coverage(call.get('required_state_ids'), sorted(supplied_states))
        except SequentialContractError as exc:
            raise DirectorInputError(str(exc)) from exc
