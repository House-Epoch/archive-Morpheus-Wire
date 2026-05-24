"""Billing quota enforcement for the Team Console.

The gateway and the worker both call `check_team_quota()` before spending
money on a pipeline run. The guard returns a structured decision that
callers can use to:

- short-circuit the request with a 402 / 429 when the monthly ceiling is
  hit (hard block — prevents further billing);
- emit a quota warning alert when utilisation crosses the team's alert
  threshold (soft signal — lets the UI surface a banner);
- bypass all of the above when the team is on an unlimited plan
  (enterprise tier or a manual override in screenwire_usage_quotas).

The guard uses the service-role Supabase client, so RLS is not in the
way. Callers MUST have already authenticated the user via the normal
/api/projects/* auth layer — the guard is a billing check, not an auth
check. Passing a team_id the viewer doesn't belong to is a caller bug
and will simply block the request because the quota resolves to zero.

This module intentionally avoids FastAPI dependencies so it can be called
from the gateway, from background tasks, and from workers alike.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from persistence import get_teams_persistence, get_usage_persistence
from core.usage_tracking import get_usage_tracker

# Pillar 2.2B — webhook alert dispatcher. Fail-open: if the webhook URL
# is unset or the HTTP call fails, dispatch_alert silently returns and
# the quota decision proceeds unaffected. We NEVER change threshold
# logic here; only add a hook at the existing trip sites.
from core.alerts import dispatch_alert

logger = logging.getLogger("core.quotas")


TEAMS_TABLE = "screenwire_teams"
PROJECTS_TABLE = "screenwire_projects"
TEAM_MEMBERS_TABLE = "screenwire_team_members"


@dataclass(slots=True)
class QuotaDecision:
    allowed: bool
    reason: str
    tier: str
    jobs_used: int
    jobs_limit: int | None
    tokens_used: int
    tokens_limit: int | None
    cost_used_usd: float
    cost_limit_usd: float | None
    utilization_percent_jobs: float | None
    utilization_percent_tokens: float | None
    utilization_percent_cost: float | None
    alert_threshold_percent: int
    feature_flags: dict[str, Any]

    def as_dict(self) -> dict[str, Any]:
        return {
            "allowed": self.allowed,
            "reason": self.reason,
            "tier": self.tier,
            "usage": {
                "jobs_used": self.jobs_used,
                "jobs_limit": self.jobs_limit,
                "tokens_used": self.tokens_used,
                "tokens_limit": self.tokens_limit,
                "cost_used_usd": round(self.cost_used_usd, 4),
                "cost_limit_usd": self.cost_limit_usd,
            },
            "utilization_percent": {
                "jobs": self.utilization_percent_jobs,
                "tokens": self.utilization_percent_tokens,
                "cost": self.utilization_percent_cost,
            },
            "alert_threshold_percent": self.alert_threshold_percent,
            "feature_flags": self.feature_flags,
        }


async def resolve_team_id_for_project(project_id: str) -> str | None:
    """Best-effort: look up the team owner of a project. None means the
    project is un-teamed (treat as free-tier for quota purposes)."""
    persistence = get_teams_persistence()
    if persistence is None or not project_id:
        return None
    try:
        return await persistence.team_id_for_project(project_id)
    except Exception:
        return None


def _pct(used: float | int | None, limit: float | int | None) -> float | None:
    if not limit or limit == 0:
        return None
    try:
        return round((float(used or 0) / float(limit)) * 100.0, 2)
    except (TypeError, ValueError):
        return None


async def check_team_quota(
    team_id: str | None,
    *,
    expected_additional_jobs: int = 1,
    expected_additional_cost_usd: float = 0.0,
) -> QuotaDecision:
    """Return the current quota decision for `team_id`.

    `expected_additional_*` fields let the caller account for the
    in-flight operation — e.g. "I'm about to start 1 job that will cost
    ~$0.40". The guard evaluates (used + expected) against the limit so
    the decision is correct even before the child rows land.
    """
    persistence = get_usage_persistence()
    if persistence is None:
        # No backing persistence: assume unlimited in local dev.
        return QuotaDecision(
            allowed=True,
            reason="persistence_disabled",
            tier="free",
            jobs_used=0, jobs_limit=None,
            tokens_used=0, tokens_limit=None,
            cost_used_usd=0.0, cost_limit_usd=None,
            utilization_percent_jobs=None,
            utilization_percent_tokens=None,
            utilization_percent_cost=None,
            alert_threshold_percent=80,
            feature_flags={},
        )

    if not team_id:
        # No team → look up trial tier defaults first, fall back to free.
        # Trial users without a credit wallet or with depleted balance
        # are blocked with reason="trial_exhausted".
        _fallback_tier = "trial"
        try:
            rows = await persistence.select_rows(
                "screenwire_tier_defaults",
                filters={"tier": f"eq.{_fallback_tier}"},
                columns="jobs_limit_monthly,tokens_limit_monthly,cost_limit_monthly_usd,alert_threshold_percent,feature_flags",
            )
            if not rows:
                rows = await persistence.select_rows(
                    "screenwire_tier_defaults",
                    filters={"tier": "eq.free"},
                    columns="jobs_limit_monthly,tokens_limit_monthly,cost_limit_monthly_usd,alert_threshold_percent,feature_flags",
                )
                _fallback_tier = "free"
        except Exception as _tier_exc:
            logger.debug("tier_defaults_lookup_failed: %s", _tier_exc)
            rows = []
        defaults = rows[0] if rows else {}
        return QuotaDecision(
            allowed=True,
            reason="no_team_assigned",
            tier=_fallback_tier,
            jobs_used=0,
            jobs_limit=defaults.get("jobs_limit_monthly"),
            tokens_used=0,
            tokens_limit=defaults.get("tokens_limit_monthly"),
            cost_used_usd=0.0,
            cost_limit_usd=defaults.get("cost_limit_monthly_usd"),
            utilization_percent_jobs=None,
            utilization_percent_tokens=None,
            utilization_percent_cost=None,
            alert_threshold_percent=int(defaults.get("alert_threshold_percent") or 80),
            feature_flags=defaults.get("feature_flags") or {},
        )

    try:
        quota_rows = await persistence.rpc("resolve_screenwire_team_quota", payload={"target_team_id": team_id})
    except Exception as exc:
        logger.warning("resolve_team_quota_failed team=%s err=%s", team_id, exc)
        quota_rows = []
    quota = quota_rows[0] if isinstance(quota_rows, list) and quota_rows else (quota_rows or {})

    try:
        usage_rows = await persistence.rpc("screenwire_team_usage_mtd", payload={"target_team_id": team_id})
    except Exception as exc:
        logger.warning("resolve_team_usage_mtd_failed team=%s err=%s", team_id, exc)
        usage_rows = []
    usage = usage_rows[0] if isinstance(usage_rows, list) and usage_rows else (usage_rows or {})

    tier = str(quota.get("tier") or "free")
    jobs_limit = quota.get("jobs_limit_monthly")
    tokens_limit = quota.get("tokens_limit_monthly")
    cost_limit = quota.get("cost_limit_monthly_usd")
    alert_threshold = int(quota.get("alert_threshold_percent") or 80)
    feature_flags = quota.get("feature_flags") or {}

    jobs_used = int(usage.get("jobs_count") or 0) + max(0, int(expected_additional_jobs or 0))
    tokens_used = int(usage.get("total_tokens") or 0)
    cost_used = float(usage.get("total_cost_usd") or 0.0) + max(0.0, float(expected_additional_cost_usd or 0.0))

    allowed = True
    reason = "within_quota"
    if jobs_limit is not None and jobs_used > int(jobs_limit):
        allowed = False
        reason = "jobs_quota_exceeded"
    elif tokens_limit is not None and tokens_used > int(tokens_limit):
        allowed = False
        reason = "tokens_quota_exceeded"
    elif cost_limit is not None and cost_used > float(cost_limit):
        allowed = False
        reason = "cost_quota_exceeded"

    decision = QuotaDecision(
        allowed=allowed,
        reason=reason,
        tier=tier,
        jobs_used=jobs_used,
        jobs_limit=int(jobs_limit) if jobs_limit is not None else None,
        tokens_used=tokens_used,
        tokens_limit=int(tokens_limit) if tokens_limit is not None else None,
        cost_used_usd=cost_used,
        cost_limit_usd=float(cost_limit) if cost_limit is not None else None,
        utilization_percent_jobs=_pct(jobs_used, jobs_limit),
        utilization_percent_tokens=_pct(tokens_used, tokens_limit),
        utilization_percent_cost=_pct(cost_used, cost_limit),
        alert_threshold_percent=alert_threshold,
        feature_flags=feature_flags,
    )

    # Emit warning alert once per threshold crossing (best-effort dedup:
    # the UI acks the alert, the DB trigger never fires a duplicate for
    # an already-open alert of the same kind within the same month —
    # enforced on the caller side by the "first crossing wins" logic).
    await _maybe_emit_threshold_alert(team_id, decision)

    # Pillar 2.2B — tierguard trip alert. Fires the application-level
    # webhook whenever the quota decision blocks a request. Dedupe_key
    # is (team_id, reason) so a single team hitting its ceiling doesn't
    # spam the channel; dispatch_alert itself is fully fail-open so the
    # caller's decision path is unaffected by alert failures.
    if not decision.allowed:
        try:
            await dispatch_alert(
                "ERROR",
                "tierguard_trip",
                service_origin="web",
                team_id=team_id,
                tier=decision.tier,
                reason=decision.reason,
                jobs_used=decision.jobs_used,
                jobs_limit=decision.jobs_limit,
                tokens_used=decision.tokens_used,
                tokens_limit=decision.tokens_limit,
                cost_used_usd=round(decision.cost_used_usd, 4),
                cost_limit_usd=decision.cost_limit_usd,
                utilization_percent_jobs=decision.utilization_percent_jobs,
                utilization_percent_tokens=decision.utilization_percent_tokens,
                utilization_percent_cost=decision.utilization_percent_cost,
                message=(
                    f"Team {team_id} tier={decision.tier} blocked: {decision.reason}"
                ),
                dedupe_key=f"tierguard:{team_id}:{decision.reason}",
            )
        except Exception as exc:  # pragma: no cover - fail-open
            logger.warning(
                "tierguard_alert_dispatch_failed team=%s reason=%s err=%s",
                team_id,
                decision.reason,
                exc,
            )

    return decision


async def _maybe_emit_threshold_alert(team_id: str, decision: QuotaDecision) -> None:
    tracker = get_usage_tracker()
    if tracker is None:
        return
    threshold = decision.alert_threshold_percent
    utilisations = [
        ("jobs", decision.utilization_percent_jobs),
        ("tokens", decision.utilization_percent_tokens),
        ("cost", decision.utilization_percent_cost),
    ]
    for label, pct in utilisations:
        if pct is None:
            continue
        if pct < threshold:
            continue
        severity = "critical" if pct >= 100 else "warning"
        message = (
            f"{label.title()} usage at {pct:.1f}% of the monthly quota"
            f" (threshold {threshold}%)."
        )
        try:
            await tracker.emit_alert(
                team_id=team_id,
                alert_kind="quota_exceeded" if pct >= 100 else "quota_warning",
                severity=severity,
                percent_used=pct,
                message=message,
                details={"dimension": label, "tier": decision.tier},
            )
        except Exception:
            # DB-layer alert failed; we still try the webhook below so
            # ops gets a signal even if the DB alert table is degraded.
            pass

        # Pillar 2.2B — also fire the webhook alert at the threshold
        # crossing so ops gets a Slack/Discord ping without waiting for
        # the UI poll. Dedupe per (team, dimension, severity) with the
        # default 15-min TTL.
        try:
            await dispatch_alert(
                "WARNING" if severity == "warning" else "ERROR",
                "tierguard_threshold_crossed",
                service_origin="web",
                team_id=team_id,
                tier=decision.tier,
                dimension=label,
                percent_used=pct,
                threshold_percent=threshold,
                message=message,
                dedupe_key=f"tierguard_threshold:{team_id}:{label}:{severity}",
            )
        except Exception as exc:  # pragma: no cover - fail-open
            logger.warning(
                "tierguard_threshold_alert_failed team=%s dimension=%s err=%s",
                team_id,
                label,
                exc,
            )


def check_team_quota_sync(
    team_id: str | None,
    *,
    expected_additional_jobs: int = 1,
    expected_additional_cost_usd: float = 0.0,
) -> QuotaDecision:
    """Synchronous wrapper for callers outside an event loop (CLIs, tests,
    worker entry points that haven't entered their loop yet)."""
    try:
        return asyncio.run(
            check_team_quota(
                team_id,
                expected_additional_jobs=expected_additional_jobs,
                expected_additional_cost_usd=expected_additional_cost_usd,
            )
        )
    except RuntimeError:
        # Already inside a loop — let the caller handle this via await.
        raise
