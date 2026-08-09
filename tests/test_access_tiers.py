from __future__ import annotations

from access.tiers import (
    DEFAULT_SELF_SERVE_ROLE,
    build_locked_viewer,
    build_self_serve_viewer,
    is_grant_active,
    parse_datetime,
    resolve_viewer_capabilities,
)


def test_resolve_viewer_capabilities_preserves_gateway_payload_keys() -> None:
    capabilities = resolve_viewer_capabilities(
        "admin",
        ["view_directory", "view_beta_news", "manage_members", "review_requests"],
    )

    assert capabilities == {
        "permissions": ["view_directory", "view_beta_news", "manage_members", "review_requests"],
        "canAccessDirectory": True,
        "canAccessBetaNews": True,
        "canManageMembers": True,
        "canManageProjects": False,
        "canReviewRequests": True,
        "canGrantTrialAccess": False,
        "canWhitelistMemberTiers": False,
        "canUseFullPipelineObservability": False,
        "canSeeAdminPanel": True,
        "canEditPermissions": False,
    }


def test_build_locked_viewer_preserves_gateway_shape() -> None:
    viewer = build_locked_viewer(
        email="user@example.com",
        locked_reason="trial_expired",
        trial_expired_at="2026-01-01T00:00:00Z",
    )

    assert viewer["email"] == "user@example.com"
    assert viewer["role"] == "locked"
    assert viewer["effectiveRole"] == "locked"
    assert viewer["trialExpired"] is True
    assert viewer["trialExpiredAt"] == "2026-01-01T00:00:00Z"
    assert viewer["lockedReason"] == "trial_expired"
    assert viewer["allowed"] is False
    assert viewer["permissions"] == []


def test_self_serve_viewer_is_allowed_in_without_a_grant() -> None:
    viewer = build_self_serve_viewer("user@example.com")

    assert viewer["email"] == "user@example.com"
    assert viewer["role"] == DEFAULT_SELF_SERVE_ROLE
    assert viewer["allowed"] is True
    assert viewer["lockedReason"] is None
    assert viewer["trialExpired"] is False
    assert viewer["grantExpiresAt"] is None


def test_self_serve_viewer_has_no_staff_powers() -> None:
    viewer = build_self_serve_viewer("user@example.com")

    assert viewer["isAdmin"] is False
    assert viewer["isSuperAdmin"] is False
    assert viewer["canSeeAdminPanel"] is False
    assert viewer["canManageMembers"] is False
    assert viewer["canManageProjects"] is False
    assert viewer["canEditPermissions"] is False


def test_self_serve_viewer_matches_the_locked_viewer_payload_shape() -> None:
    # Both feed the same /auth/bootstrap contract; a missing key would
    # read as `undefined` in the SPA rather than a clean false.
    assert build_self_serve_viewer("user@example.com").keys() == build_locked_viewer("user@example.com").keys()


def test_is_grant_active_matches_gateway_rules() -> None:
    assert is_grant_active({"expires_at": None})
    assert is_grant_active({"expires_at": "2999-01-01T00:00:00Z"})
    assert is_grant_active({"expires_at": "2999-01-01T00:00:00"})
    assert not is_grant_active({"revoked_at": "2026-01-01T00:00:00Z"})
    assert not is_grant_active({"expires_at": "2000-01-01T00:00:00Z"})


def test_parse_datetime_normalizes_naive_values_to_utc() -> None:
    parsed = parse_datetime("2999-01-01T00:00:00")

    assert parsed is not None
    assert parsed.tzinfo is not None
    assert parsed.isoformat() == "2999-01-01T00:00:00+00:00"
