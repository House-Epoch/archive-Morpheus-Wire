from __future__ import annotations

import pytest

from pipeline.workflow_policy import (
    apply_gate_approval,
    approval_key,
    current_gate_for_approval_gate,
    target_phase_threshold_for_gate_revoke,
)


def test_approval_key_normalizes_gate_aliases() -> None:
    assert approval_key(" skeleton ") == "skeletonApprovedAt"
    assert approval_key("entity_review") == "preAssetsApprovedAt"
    assert approval_key("references") == "referencesApprovedAt"


def test_approval_key_rejects_unknown_gate() -> None:
    with pytest.raises(ValueError, match="Unknown approval gate"):
        approval_key("bad")


def test_current_gate_mapping_and_revoke_thresholds() -> None:
    assert current_gate_for_approval_gate("entity") == "pre_assets"
    assert current_gate_for_approval_gate("reference") == "references"
    assert target_phase_threshold_for_gate_revoke("skeleton") == 2
    assert target_phase_threshold_for_gate_revoke("references") == 5
    assert target_phase_threshold_for_gate_revoke("video") is None


def test_apply_gate_approval_preserves_existing_approvals() -> None:
    state = {"approvals": {"skeletonApprovedAt": "old"}}

    approvals = apply_gate_approval(state, "timeline", now_iso="now")

    assert approvals == {
        "skeletonApprovedAt": "old",
        "timelineApprovedAt": "now",
    }
    assert state["approvals"] == approvals
