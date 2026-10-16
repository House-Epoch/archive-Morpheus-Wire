"""Deterministic Higgsfield reference-ratio negotiation."""
from __future__ import annotations

REFERENCE_RATIO_ORDER = {
    "cast": ("9:16", "3:4", "2:3"),
    "prop": ("1:1",),
    "location": ("16:9",),
}


def select_reference_ratio(asset_kind: str, supported: list[str] | tuple[str, ...]) -> dict[str, object]:
    order = REFERENCE_RATIO_ORDER.get(asset_kind)
    if not order:
        raise ValueError(f"Unsupported reference asset kind: {asset_kind}")
    available = set(supported)
    for index, ratio in enumerate(order):
        if ratio in available:
            return {"asset_kind": asset_kind, "requested_order": list(order), "selected": ratio, "fallback_index": index}
    raise ValueError(f"Higgsfield model supports none of the required {asset_kind} ratios: {list(order)}")
