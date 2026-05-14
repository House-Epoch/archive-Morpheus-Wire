from __future__ import annotations

from web.sidecar_approval_gates import (
    approval_key,
    current_gate_for_approval_gate,
    normalize_gate,
    target_phase_threshold_for_gate_revoke,
)


def test_approval_key_maps_gate_aliases() -> None:
    assert normalize_gate(" References ") == "references"
    assert approval_key("skeleton") == "skeletonApprovedAt"
    assert approval_key("entity_review") == "preAssetsApprovedAt"
    assert approval_key("reference") == "referencesApprovedAt"
    assert approval_key("missing") is None


def test_current_gate_for_approval_gate_maps_aliases() -> None:
    assert current_gate_for_approval_gate("entity") == "pre_assets"
    assert current_gate_for_approval_gate("references") == "references"
    assert current_gate_for_approval_gate("video") == "video"
    assert current_gate_for_approval_gate("missing") is None


def test_target_phase_threshold_for_gate_revoke_maps_downstream_work() -> None:
    assert target_phase_threshold_for_gate_revoke("skeleton") == 2
    assert target_phase_threshold_for_gate_revoke("pre_asset") == 4
    assert target_phase_threshold_for_gate_revoke("references") == 5
    assert target_phase_threshold_for_gate_revoke("timeline") == 6
    assert target_phase_threshold_for_gate_revoke("video") is None
