"""Resolve selected image inputs from the existing reference catalog.

No provider call, new image family, visual-certification pass, or storage layer
is introduced here. The caller supplies the authorized frozen catalog and exact
attachments from media preparation, not a model-authored catalog or path list.
The catalog binds plates to their intended variants; generation quality remains
a separate observation. An artifact's source ancestry is not that binding.
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
import re
from typing import Any

CATALOG_REFERENCE_POLICY = 'ms.catalog_reference_inputs/v1'
_PLATE_KINDS = {
    'cast': 'cast_plate', 'extra': 'cast_plate', 'crowd': 'cast_plate',
    'location': 'location_image', 'sublocation': 'location_image',
    'prop': 'prop_image',
}
_FRAME_ROLES = frozenset({
    'previous_frame', 'opening_anchor', 'closing_anchor', 'action_beat', 'montage_cut',
})
_IMAGE_TYPES = frozenset({'image/png', 'image/jpeg', 'image/webp'})


class CatalogReferenceError(ValueError):
    """A chosen image does not match its catalog or attached artifact."""


@dataclass(frozen=True)
class CatalogReferenceInputs:
    """Ephemeral view of existing authorized snapshots, not new durable truth.

    attached_artifacts maps IDs to the full references for images actually
    hydrated for this request. frame_artifacts is the runtime's eligible set of
    existing selected frames, never a roster invented by the Director. It can
    be empty: extra prior-frame continuity inputs are optional. A video route's
    opening-anchor requirement is still enforced by its own compiler.

    Callers must bind all three inputs to the same owner/run/revision, verify
    original bytes, and enforce temporal eligibility before constructing this
    view. This pure helper does not authenticate a Python caller.
    """

    catalog: Mapping[str, Any]
    attached_artifacts: Mapping[str, Mapping[str, Any]]
    frame_artifacts: Mapping[str, Mapping[str, Any]] = field(default_factory=dict)


def _ids(value: object, label: str) -> tuple[str, ...]:
    if not isinstance(value, (list, tuple)):
        raise CatalogReferenceError(f'{label} must be an explicit list')
    if any(not isinstance(item, str) or not item or item != item.strip() for item in value):
        raise CatalogReferenceError(f'{label} contains an invalid identity')
    if len(value) != len(set(value)):
        raise CatalogReferenceError(f'{label} contains duplicate identities')
    return tuple(value)


def _artifact(reference: object, artifact_id: str) -> Mapping[str, Any]:
    if (not isinstance(reference, Mapping) or reference.get('artifact_id') != artifact_id
            or not re.fullmatch(r'[a-f0-9]{64}', str(reference.get('sha256', '')))
            or not isinstance(reference.get('media_type'), str)
            or reference['media_type'] not in _IMAGE_TYPES):
        raise CatalogReferenceError('Exact supported image artifact reference required')
    return reference


def _variants(catalog: object) -> dict[str, tuple[Mapping, Mapping]]:
    if (not isinstance(catalog, Mapping) or not isinstance(catalog.get('entries'), list)
            or catalog.get('look_revision') is None):
        raise CatalogReferenceError('Existing frozen EntityCatalog snapshot required')
    variants, entities = {}, set()
    for entry in catalog['entries']:
        if not isinstance(entry, Mapping) or not isinstance(entry.get('variants'), list):
            raise CatalogReferenceError('Malformed catalog entry')
        identity = entry.get('entity_id')
        if not isinstance(identity, str) or not identity or identity in entities:
            raise CatalogReferenceError('Catalog entity identities must be explicit and unique')
        entities.add(identity)
        for variant in entry['variants']:
            if not isinstance(variant, Mapping):
                raise CatalogReferenceError('Malformed catalog variant')
            identity = variant.get('variant_id')
            if not isinstance(identity, str) or not identity or identity in variants:
                raise CatalogReferenceError('Catalog variant identities must be explicit and unique')
            _ids(variant.get('component_ids'), 'variant component_ids')
            if not isinstance(variant.get('assets'), list):
                raise CatalogReferenceError('Catalog variant assets must be explicit')
            variants[identity] = (entry, variant)
    return variants


def validate_catalog_selection(
    bindings: Sequence[Mapping], *, inputs: CatalogReferenceInputs,
    required_state_ids: Sequence[str], required_variant_ids: Sequence[str],
) -> dict[str, str]:
    """Check actual selected plates and optional frames, without creating media.

    A state may be represented by a composite cast plate whose selected catalog
    variant explicitly contains that state. No extra per-state image or new
    reviewer is required. Unselected variants and raw source ancestry do not
    count. Frames may supply continuity or anchors but do not silently replace
    required cast plates. Returns image-family labels for trace metadata only.
    """
    if (not isinstance(inputs, CatalogReferenceInputs)
            or not isinstance(inputs.attached_artifacts, Mapping)
            or not isinstance(inputs.frame_artifacts, Mapping)):
        raise CatalogReferenceError('Runtime-authorized catalog and attachment inputs required')
    if not isinstance(bindings, (list, tuple)):
        raise CatalogReferenceError('Selected image bindings must be an explicit list')
    required_states = set(_ids(required_state_ids, 'required_state_ids'))
    if any(not state.startswith('state_') or state == 'state_' for state in required_states):
        raise CatalogReferenceError('Required cast states must name state_ identities')
    required_variants = set(_ids(required_variant_ids, 'required_reference_variant_ids'))
    variants = _variants(inputs.catalog)
    if not required_variants <= variants.keys():
        raise CatalogReferenceError('Required reference variant is absent from the frozen catalog')
    kinds, selected_variants, selected_states = {}, set(), set()
    for binding in bindings:
        if not isinstance(binding, Mapping):
            raise CatalogReferenceError('Selected image binding must be an object')
        artifact_id = binding.get('artifact_id')
        if not isinstance(artifact_id, str) or not artifact_id or artifact_id in kinds:
            raise CatalogReferenceError('Selected image artifacts must be explicit and unique')
        attached = _artifact(inputs.attached_artifacts.get(artifact_id), artifact_id)
        role = binding.get('role')
        if not isinstance(role, str):
            raise CatalogReferenceError('Selected image role must be explicit')
        if role in _FRAME_ROLES:
            frame = _artifact(inputs.frame_artifacts.get(artifact_id), artifact_id)
            if frame != attached or binding.get('variant_id') is not None:
                raise CatalogReferenceError('Frame reference differs from its eligible attached frame')
            kinds[artifact_id] = 'prior_frame'
            continue
        variant_id = binding.get('variant_id')
        if not isinstance(variant_id, str) or variant_id not in variants:
            raise CatalogReferenceError('A plate must select its exact existing catalog variant')
        entry, variant = variants[variant_id]
        kind = entry.get('kind')
        if not isinstance(kind, str) or kind not in _PLATE_KINDS:
            raise CatalogReferenceError('Use cast plates, location/prop images, or eligible frames')
        if variant.get('availability') != 'ready':
            raise CatalogReferenceError('Selected reference plate is not ready')
        matching = [asset for asset in variant['assets'] if isinstance(asset, Mapping)
                    and isinstance(asset.get('artifact'), Mapping)
                    and asset['artifact'].get('artifact_id') == artifact_id]
        if len(matching) != 1:
            raise CatalogReferenceError('Selected plate must have one exact catalog asset binding')
        asset = matching[0]
        if (asset.get('approval') != 'approved' or asset.get('role') != role
                or asset.get('look_revision') != inputs.catalog['look_revision']
                or _artifact(asset['artifact'], artifact_id) != attached):
            raise CatalogReferenceError('Plate bytes, role, approval, or look revision changed')
        kinds[artifact_id] = _PLATE_KINDS[kind]
        selected_variants.add(variant_id)
        if kind == 'cast':
            selected_states.update(item for item in (variant_id, *variant['component_ids'])
                                   if item.startswith('state_') and item != 'state_')
    if not required_variants <= selected_variants:
        raise CatalogReferenceError('Required reference plates were not selected: '
                                    + ', '.join(sorted(required_variants-selected_variants)))
    if not required_states <= selected_states:
        raise CatalogReferenceError('Required cast-state plates were not selected: '
                                    + ', '.join(sorted(required_states-selected_states)))
    return kinds
