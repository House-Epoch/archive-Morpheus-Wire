from __future__ import annotations

import pytest

from core.feature_flags import feature_env_name, feature_snapshot, is_feature_enabled


def test_feature_env_name_normalizes_names() -> None:
    assert feature_env_name("admin-ops panel") == "MORPHEUSWIRE_FEATURE_ADMIN_OPS_PANEL"


def test_feature_env_name_rejects_blank() -> None:
    with pytest.raises(ValueError):
        feature_env_name("")


def test_is_feature_enabled_reads_truthy_and_falsey_values(monkeypatch) -> None:
    monkeypatch.setenv("MORPHEUSWIRE_FEATURE_ADMIN_OPS_PANEL", "on")
    assert is_feature_enabled("admin_ops_panel") is True

    monkeypatch.setenv("MORPHEUSWIRE_FEATURE_ADMIN_OPS_PANEL", "disabled")
    assert is_feature_enabled("admin_ops_panel", default=True) is False

    monkeypatch.delenv("MORPHEUSWIRE_FEATURE_ADMIN_OPS_PANEL")
    assert is_feature_enabled("admin_ops_panel", default=True) is True
    assert is_feature_enabled("admin_ops_panel", default=False) is False


def test_feature_snapshot_is_sorted_and_uses_defaults(monkeypatch) -> None:
    monkeypatch.setenv("MORPHEUSWIRE_FEATURE_REDIS_CONTROL_PLANE", "yes")
    assert feature_snapshot({
        "redis_control_plane": False,
        "admin_ops_panel": True,
    }) == {
        "admin_ops_panel": True,
        "redis_control_plane": True,
    }
