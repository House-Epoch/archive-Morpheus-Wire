from __future__ import annotations

from datetime import datetime, timezone
from typing import Any


# Self-serve signup is open: anyone who confirms an email gets a working
# studio account and pays for what they render. Access grants still exist
# and still win when present (they carry trials, staff roles and custom
# permission sets) — they are simply no longer required to get in.
#
# This is the tier an account lands on when no grant applies. It is a
# paying customer tier: no admin surfaces, no free allocation beyond the
# standard signup bonus.
DEFAULT_SELF_SERVE_ROLE = "basic"

ROLE_PRIORITY = {
    "locked": 0,
    "trial": 1,
    "beta_user": 2,
    "member": 3,
    "basic": 4,
    "premium": 5,
    "promoter": 6,
    "admin": 7,
    "super_admin": 8,
}

ROLE_PERMISSIONS = {
    "locked": [],
    "trial": ["view_directory", "view_beta_news"],
    "beta_user": ["view_directory", "view_beta_news"],
    "member": ["view_directory", "view_beta_news"],
    "basic": ["view_directory", "view_beta_news"],
    "premium": ["view_directory", "view_beta_news"],
    "promoter": [
        "view_beta_news",
        "advertising_trials",
    ],
    "admin": [
        "view_directory",
        "view_beta_news",
        "manage_members",
        "front_house",
        "manage_projects",
        "review_requests",
        "advertising_trials",
    ],
    "super_admin": [
        "view_directory",
        "view_beta_news",
        "manage_members",
        "front_house",
        "manage_projects",
        "review_requests",
        "advertising_trials",
        "full_pipeline_observability",
    ],
}


def parse_datetime(value: str | None) -> datetime | None:
    if not value:
        return None
    normalized = value.replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(normalized)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def is_grant_active(grant: dict[str, Any]) -> bool:
    if grant.get("revoked_at"):
        return False
    expires_at = parse_datetime(grant.get("expires_at"))
    return expires_at is None or expires_at > datetime.now(timezone.utc)


def resolve_viewer_capabilities(role: str, permissions: list[str]) -> dict[str, Any]:
    resolved_permissions = permissions if role != "locked" else []
    can_access_directory = "view_directory" in resolved_permissions
    can_access_beta_news = "view_beta_news" in resolved_permissions
    can_manage_members = role == "super_admin" or "manage_members" in resolved_permissions
    can_manage_projects = role == "super_admin" or "manage_projects" in resolved_permissions
    can_review_requests = role == "super_admin" or "review_requests" in resolved_permissions
    can_grant_trial_access = role == "super_admin" or "advertising_trials" in resolved_permissions
    can_whitelist_member_tiers = role == "super_admin" or "front_house" in resolved_permissions
    can_use_full_pipeline_observability = (
        role == "super_admin" or "full_pipeline_observability" in resolved_permissions
    )
    can_see_admin_panel = role in {"super_admin", "admin", "promoter"} and (
        can_manage_members
        or can_manage_projects
        or can_review_requests
        or can_grant_trial_access
    )
    return {
        "permissions": resolved_permissions,
        "canAccessDirectory": can_access_directory,
        "canAccessBetaNews": can_access_beta_news,
        "canManageMembers": can_manage_members,
        "canManageProjects": can_manage_projects,
        "canReviewRequests": can_review_requests,
        "canGrantTrialAccess": can_grant_trial_access,
        "canWhitelistMemberTiers": can_whitelist_member_tiers,
        "canUseFullPipelineObservability": can_use_full_pipeline_observability,
        "canSeeAdminPanel": can_see_admin_panel,
        "canEditPermissions": role == "super_admin",
    }


def build_self_serve_viewer(email: str) -> dict[str, Any]:
    """Viewer for a confirmed account that holds no access grant.

    Signup is open, so "no grant" is the ordinary case, not a rejection.
    The account is allowed in at DEFAULT_SELF_SERVE_ROLE and spends from
    its own wallet.
    """
    role = DEFAULT_SELF_SERVE_ROLE
    return {
        "email": email,
        "role": role,
        "effectiveRole": role,
        "grantExpiresAt": None,
        "trialExpired": False,
        "trialExpiredAt": None,
        "lockedReason": None,
        "allowed": True,
        "isAdmin": False,
        "isSuperAdmin": False,
        **resolve_viewer_capabilities(role, ROLE_PERMISSIONS[role]),
    }


def build_locked_viewer(
    email: str = "",
    locked_reason: str = "awaiting_whitelist",
    trial_expired_at: str | None = None,
) -> dict[str, Any]:
    return {
        "email": email,
        "role": "locked",
        "effectiveRole": "locked",
        "grantExpiresAt": None,
        "trialExpired": locked_reason == "trial_expired",
        "trialExpiredAt": trial_expired_at,
        "isAdmin": False,
        "isSuperAdmin": False,
        "allowed": False,
        "lockedReason": locked_reason,
        **resolve_viewer_capabilities("locked", []),
    }
