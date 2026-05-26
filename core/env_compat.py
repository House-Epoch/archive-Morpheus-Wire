"""SCREENWIRE_* → MORPHEUSWIRE_* environment-variable compatibility layer.

Phase C.1 of docs/CLEANUP_PLAN.md. The canonical env-var prefix going
forward is ``MORPHEUSWIRE_*``; the legacy ``SCREENWIRE_*`` names continue
to be honored during a 1–2 deploy transition window so Railway can roll
new env-var keys without a flag-day cutover.

How the transition works
========================

1. **This PR (Phase C.1)** ships only the compat layer. Existing
   callsites continue to use ``os.getenv("SCREENWIRE_X")`` and read
   the legacy values; new code can use ``os.getenv("MORPHEUSWIRE_X")``
   or :func:`get_env` and get the same value back without Railway
   having to be reconfigured first.
2. **Ops step (manual)**: add ``MORPHEUSWIRE_*`` entries on Railway,
   each pointing at the same value as its ``SCREENWIRE_*`` sibling.
3. **Subsequent PRs (C.1.x)**: migrate Python callsites from
   ``SCREENWIRE_*`` to ``MORPHEUSWIRE_*`` file-by-file.
4. **Final PR**: drop legacy keys from Railway, delete this module.

Two-way population
==================

:func:`apply_env_compat_layer` copies values BOTH directions on import:

* If the canonical (``MORPHEUSWIRE_*``) name is set but the legacy
  (``SCREENWIRE_*``) name is not, the legacy name is populated from
  the canonical. This makes Railway-side migrations safe: ops can set
  the new key first and the old code reading the old key keeps working.
* If the legacy name is set but the canonical name is not, the
  canonical is populated from the legacy. This means new code can use
  the canonical name today, before Railway is updated.

The function is **not** flag-gated — it always rescans. Idempotency
is implicit (no work when sides already agree). Calling it again
after a block of env mutations re-syncs any pairs that drifted.
:func:`resync_env_compat_layer` is an alias provided to make that
intent explicit at call sites.

Subprocess boundary exception (``SCREENWIRE_CURRENT_*``)
========================================================

The correlation/context vars (``SCREENWIRE_CURRENT_PROJECT_ID``,
``_RUN_ID``, ``_USER_ID``, ``_TEAM_ID``, ``_PHASE``, ``_CORRELATION_ID``)
are written by the parent worker and read by the spawned phase
subprocess. During the transition, if the parent writes only the new
name to the child's env, a child still on the old code reads nothing —
attribution silently breaks.

For these vars, use :func:`dual_write_env` (or :func:`dual_write_env_dict`
when constructing a subprocess env dict). Both names are set, so children
on either version read the right value.
"""

from __future__ import annotations

import os
from typing import Mapping, MutableMapping


# ---------------------------------------------------------------------------
# Alias map: legacy SCREENWIRE_* → canonical MORPHEUSWIRE_*
# ---------------------------------------------------------------------------
# Source of truth: docs/CLEANUP_AUDIT_2026-05-26.md §6.
# Every entry is a 1:1 rename (drop SCREENWIRE_, prepend MORPHEUSWIRE_).
# Keep this list sorted alphabetically by legacy name for grep-friendliness.
LEGACY_TO_CANONICAL: Mapping[str, str] = {
    "SCREENWIRE_ALLOWED_ORIGINS": "MORPHEUSWIRE_ALLOWED_ORIGINS",
    "SCREENWIRE_ALLOW_QUEUE_CLAIMS": "MORPHEUSWIRE_ALLOW_QUEUE_CLAIMS",
    "SCREENWIRE_APP_ROOT": "MORPHEUSWIRE_APP_ROOT",
    "SCREENWIRE_BUILD_REVISION": "MORPHEUSWIRE_BUILD_REVISION",
    "SCREENWIRE_CLAIM_PIPELINE_JOB_RPC": "MORPHEUSWIRE_CLAIM_PIPELINE_JOB_RPC",
    "SCREENWIRE_CORRELATION_ID": "MORPHEUSWIRE_CORRELATION_ID",
    "SCREENWIRE_CURRENT_CORRELATION_ID": "MORPHEUSWIRE_CURRENT_CORRELATION_ID",
    "SCREENWIRE_CURRENT_PHASE": "MORPHEUSWIRE_CURRENT_PHASE",
    "SCREENWIRE_CURRENT_PROJECT_ID": "MORPHEUSWIRE_CURRENT_PROJECT_ID",
    "SCREENWIRE_CURRENT_RUN_ID": "MORPHEUSWIRE_CURRENT_RUN_ID",
    "SCREENWIRE_CURRENT_TEAM_ID": "MORPHEUSWIRE_CURRENT_TEAM_ID",
    "SCREENWIRE_CURRENT_USER_ID": "MORPHEUSWIRE_CURRENT_USER_ID",
    "SCREENWIRE_DEFAULT_PROJECT_ID": "MORPHEUSWIRE_DEFAULT_PROJECT_ID",
    "SCREENWIRE_ENABLE_MANIFEST_QUEUE": "MORPHEUSWIRE_ENABLE_MANIFEST_QUEUE",
    "SCREENWIRE_ENABLE_PROMPT_IMAGE": "MORPHEUSWIRE_ENABLE_PROMPT_IMAGE",
    "SCREENWIRE_EXECUTION_MODE": "MORPHEUSWIRE_EXECUTION_MODE",
    "SCREENWIRE_FRAME_REF_PROTOCOL_PREAMBLE": "MORPHEUSWIRE_FRAME_REF_PROTOCOL_PREAMBLE",
    "SCREENWIRE_GRAPH_OPS_TABLE": "MORPHEUSWIRE_GRAPH_OPS_TABLE",
    "SCREENWIRE_GRAPH_SNAPSHOTS_TABLE": "MORPHEUSWIRE_GRAPH_SNAPSHOTS_TABLE",
    "SCREENWIRE_GRAPH_SOURCE": "MORPHEUSWIRE_GRAPH_SOURCE",
    "SCREENWIRE_GRAPH_SYNC_TTL_SECONDS": "MORPHEUSWIRE_GRAPH_SYNC_TTL_SECONDS",
    "SCREENWIRE_LIVE": "MORPHEUSWIRE_LIVE",
    "SCREENWIRE_LOCAL_ALLOW_QUEUE_CLAIMS": "MORPHEUSWIRE_LOCAL_ALLOW_QUEUE_CLAIMS",
    "SCREENWIRE_LOCAL_DATA_DIR": "MORPHEUSWIRE_LOCAL_DATA_DIR",
    "SCREENWIRE_LOCAL_DEV": "MORPHEUSWIRE_LOCAL_DEV",
    "SCREENWIRE_LOCAL_SKIP_STUDIO": "MORPHEUSWIRE_LOCAL_SKIP_STUDIO",
    "SCREENWIRE_LOG_DEDUP_MAX_BURST": "MORPHEUSWIRE_LOG_DEDUP_MAX_BURST",
    "SCREENWIRE_LOG_DEDUP_WINDOW": "MORPHEUSWIRE_LOG_DEDUP_WINDOW",
    "SCREENWIRE_LOG_DIR": "MORPHEUSWIRE_LOG_DIR",
    "SCREENWIRE_LOG_JSON": "MORPHEUSWIRE_LOG_JSON",
    "SCREENWIRE_LOG_LEVEL": "MORPHEUSWIRE_LOG_LEVEL",
    "SCREENWIRE_LOG_RETENTION_DAYS": "MORPHEUSWIRE_LOG_RETENTION_DAYS",
    "SCREENWIRE_MAINTENANCE_INTERVAL_SECONDS": "MORPHEUSWIRE_MAINTENANCE_INTERVAL_SECONDS",
    "SCREENWIRE_MODEL_PRICING_TABLE": "MORPHEUSWIRE_MODEL_PRICING_TABLE",
    "SCREENWIRE_OWNER_USER_ID": "MORPHEUSWIRE_OWNER_USER_ID",
    "SCREENWIRE_PHASE": "MORPHEUSWIRE_PHASE",
    "SCREENWIRE_PIPELINE_EVENTS_TABLE": "MORPHEUSWIRE_PIPELINE_EVENTS_TABLE",
    "SCREENWIRE_PIPELINE_JOBS_TABLE": "MORPHEUSWIRE_PIPELINE_JOBS_TABLE",
    "SCREENWIRE_PIPELINE_REPORTS_TABLE": "MORPHEUSWIRE_PIPELINE_REPORTS_TABLE",
    "SCREENWIRE_PIPELINE_SMOKE_GATEWAY_URL": "MORPHEUSWIRE_PIPELINE_SMOKE_GATEWAY_URL",
    "SCREENWIRE_PIPELINE_SMOKE_PROJECT_DIR": "MORPHEUSWIRE_PIPELINE_SMOKE_PROJECT_DIR",
    "SCREENWIRE_PIPELINE_SMOKE_SIDECAR_URL": "MORPHEUSWIRE_PIPELINE_SMOKE_SIDECAR_URL",
    "SCREENWIRE_PROJECTS_ROOT": "MORPHEUSWIRE_PROJECTS_ROOT",
    "SCREENWIRE_PROJECTS_TABLE": "MORPHEUSWIRE_PROJECTS_TABLE",
    "SCREENWIRE_PROJECT_ASSETS_TABLE": "MORPHEUSWIRE_PROJECT_ASSETS_TABLE",
    "SCREENWIRE_PROJECT_EXPORTS_TABLE": "MORPHEUSWIRE_PROJECT_EXPORTS_TABLE",
    "SCREENWIRE_PROJECT_MEMBERSHIPS_TABLE": "MORPHEUSWIRE_PROJECT_MEMBERSHIPS_TABLE",
    "SCREENWIRE_PROMPT_IMAGE_TRIGGER_CHARS": "MORPHEUSWIRE_PROMPT_IMAGE_TRIGGER_CHARS",
    "SCREENWIRE_QUEUE_VISIBLE_WORKER_SLOTS": "MORPHEUSWIRE_QUEUE_VISIBLE_WORKER_SLOTS",
    "SCREENWIRE_RESOLVE_TEAM_QUOTA_RPC": "MORPHEUSWIRE_RESOLVE_TEAM_QUOTA_RPC",
    "SCREENWIRE_RUNTIME_IDLE_TTL_SECONDS": "MORPHEUSWIRE_RUNTIME_IDLE_TTL_SECONDS",
    "SCREENWIRE_RUNTIME_MAX_BACKENDS": "MORPHEUSWIRE_RUNTIME_MAX_BACKENDS",
    "SCREENWIRE_RUN_ID": "MORPHEUSWIRE_RUN_ID",
    "SCREENWIRE_SCAFFOLD_REFRESH_TTL_SECONDS": "MORPHEUSWIRE_SCAFFOLD_REFRESH_TTL_SECONDS",
    "SCREENWIRE_SERVICE_ROLE": "MORPHEUSWIRE_SERVICE_ROLE",
    "SCREENWIRE_SESSION_ID_HEADER": "MORPHEUSWIRE_SESSION_ID_HEADER",
    "SCREENWIRE_SKIP_SERVER_BOOT": "MORPHEUSWIRE_SKIP_SERVER_BOOT",
    "SCREENWIRE_TEAMS_TABLE": "MORPHEUSWIRE_TEAMS_TABLE",
    "SCREENWIRE_TEAM_MEMBERS_TABLE": "MORPHEUSWIRE_TEAM_MEMBERS_TABLE",
    "SCREENWIRE_TEAM_USAGE_MTD_RPC": "MORPHEUSWIRE_TEAM_USAGE_MTD_RPC",
    "SCREENWIRE_TEMPLATE_ROOT": "MORPHEUSWIRE_TEMPLATE_ROOT",
    "SCREENWIRE_TMP_RETENTION_DAYS": "MORPHEUSWIRE_TMP_RETENTION_DAYS",
    "SCREENWIRE_TOKEN_USAGE_TABLE": "MORPHEUSWIRE_TOKEN_USAGE_TABLE",
    "SCREENWIRE_USAGE_ALERTS_TABLE": "MORPHEUSWIRE_USAGE_ALERTS_TABLE",
    "SCREENWIRE_USAGE_JOBS_TABLE": "MORPHEUSWIRE_USAGE_JOBS_TABLE",
    "SCREENWIRE_USAGE_QUOTAS_TABLE": "MORPHEUSWIRE_USAGE_QUOTAS_TABLE",
    "SCREENWIRE_VIDEO_API_INPUT_AUDIT": "MORPHEUSWIRE_VIDEO_API_INPUT_AUDIT",
    "SCREENWIRE_VIDEO_API_INPUT_AUDIT_DIR": "MORPHEUSWIRE_VIDEO_API_INPUT_AUDIT_DIR",
    "SCREENWIRE_VIDEO_API_INPUT_AUDIT_MAX_STRING_CHARS": "MORPHEUSWIRE_VIDEO_API_INPUT_AUDIT_MAX_STRING_CHARS",
    "SCREENWIRE_VIDEO_CONCURRENCY": "MORPHEUSWIRE_VIDEO_CONCURRENCY",
    "SCREENWIRE_VIDEO_DIALOGUE_CHUNK_COMPLETION_GREEN_THRESHOLD": "MORPHEUSWIRE_VIDEO_DIALOGUE_CHUNK_COMPLETION_GREEN_THRESHOLD",
    "SCREENWIRE_VIDEO_DIALOGUE_COMPLETION_GREEN_THRESHOLD": "MORPHEUSWIRE_VIDEO_DIALOGUE_COMPLETION_GREEN_THRESHOLD",
    "SCREENWIRE_VIDEO_DIALOGUE_EXTENSION_CHUNK_WORDS": "MORPHEUSWIRE_VIDEO_DIALOGUE_EXTENSION_CHUNK_WORDS",
    "SCREENWIRE_VIDEO_DIALOGUE_EXTENSION_MAX_SEGMENTS": "MORPHEUSWIRE_VIDEO_DIALOGUE_EXTENSION_MAX_SEGMENTS",
    "SCREENWIRE_VIDEO_DIALOGUE_SINGLE_TURN_MAX_SECONDS": "MORPHEUSWIRE_VIDEO_DIALOGUE_SINGLE_TURN_MAX_SECONDS",
    "SCREENWIRE_VIDEO_DIALOGUE_TRANSCRIPTION_BATCH_SIZE": "MORPHEUSWIRE_VIDEO_DIALOGUE_TRANSCRIPTION_BATCH_SIZE",
    "SCREENWIRE_VIDEO_DIALOGUE_TRANSCRIPTION_ENABLED": "MORPHEUSWIRE_VIDEO_DIALOGUE_TRANSCRIPTION_ENABLED",
    "SCREENWIRE_VIDEO_DIALOGUE_TRANSCRIPTION_LANGUAGE": "MORPHEUSWIRE_VIDEO_DIALOGUE_TRANSCRIPTION_LANGUAGE",
    "SCREENWIRE_VIDEO_DIALOGUE_TRANSCRIPTION_MODEL": "MORPHEUSWIRE_VIDEO_DIALOGUE_TRANSCRIPTION_MODEL",
    "SCREENWIRE_VIDEO_DIALOGUE_TRANSCRIPTION_PROVIDER": "MORPHEUSWIRE_VIDEO_DIALOGUE_TRANSCRIPTION_PROVIDER",
    "SCREENWIRE_VIDEO_DIALOGUE_TRANSCRIPTION_TIMESTAMP": "MORPHEUSWIRE_VIDEO_DIALOGUE_TRANSCRIPTION_TIMESTAMP",
    "SCREENWIRE_VIDEO_GENERATION_STEP_AUDIT": "MORPHEUSWIRE_VIDEO_GENERATION_STEP_AUDIT",
    "SCREENWIRE_VIDEO_GENERATION_STEP_AUDIT_DIR": "MORPHEUSWIRE_VIDEO_GENERATION_STEP_AUDIT_DIR",
    "SCREENWIRE_VIDEO_REFINE_CONCURRENCY": "MORPHEUSWIRE_VIDEO_REFINE_CONCURRENCY",
    "SCREENWIRE_VIDEO_RETRIES": "MORPHEUSWIRE_VIDEO_RETRIES",
    "SCREENWIRE_WEB_DIST_DIR": "MORPHEUSWIRE_WEB_DIST_DIR",
    "SCREENWIRE_WORKER_CHECKPOINT_HISTORY": "MORPHEUSWIRE_WORKER_CHECKPOINT_HISTORY",
    "SCREENWIRE_WORKER_ERROR_MARK_RETRIES": "MORPHEUSWIRE_WORKER_ERROR_MARK_RETRIES",
    "SCREENWIRE_WORKER_FAILURE_BACKOFF_SECONDS": "MORPHEUSWIRE_WORKER_FAILURE_BACKOFF_SECONDS",
    "SCREENWIRE_WORKER_HEALTH_ENABLED": "MORPHEUSWIRE_WORKER_HEALTH_ENABLED",
    "SCREENWIRE_WORKER_HEALTH_HOST": "MORPHEUSWIRE_WORKER_HEALTH_HOST",
    "SCREENWIRE_WORKER_HEALTH_PORT": "MORPHEUSWIRE_WORKER_HEALTH_PORT",
    "SCREENWIRE_WORKER_HEALTH_STALE_SECONDS": "MORPHEUSWIRE_WORKER_HEALTH_STALE_SECONDS",
    "SCREENWIRE_WORKER_MAX_CONCURRENT_JOBS": "MORPHEUSWIRE_WORKER_MAX_CONCURRENT_JOBS",
    "SCREENWIRE_WORKER_MAX_DISTINCT_SIGNATURES": "MORPHEUSWIRE_WORKER_MAX_DISTINCT_SIGNATURES",
    "SCREENWIRE_WORKER_MAX_SAME_FAILURES": "MORPHEUSWIRE_WORKER_MAX_SAME_FAILURES",
    "SCREENWIRE_WORKER_MAX_TOTAL_FAILURES": "MORPHEUSWIRE_WORKER_MAX_TOTAL_FAILURES",
    "SCREENWIRE_WORKER_NAME": "MORPHEUSWIRE_WORKER_NAME",
    "SCREENWIRE_WORKER_ORIGIN": "MORPHEUSWIRE_WORKER_ORIGIN",
    "SCREENWIRE_WORKER_POLL_SECONDS": "MORPHEUSWIRE_WORKER_POLL_SECONDS",
    "SCREENWIRE_WORKER_REPEATED_FAILURE_ALERT_MIN_COUNT": "MORPHEUSWIRE_WORKER_REPEATED_FAILURE_ALERT_MIN_COUNT",
    "SCREENWIRE_WORKER_STALE_RUNNING_REPAIR_INTERVAL_SECONDS": "MORPHEUSWIRE_WORKER_STALE_RUNNING_REPAIR_INTERVAL_SECONDS",
    "SCREENWIRE_WORKER_STALE_RUNNING_REPAIR_LIMIT": "MORPHEUSWIRE_WORKER_STALE_RUNNING_REPAIR_LIMIT",
    "SCREENWIRE_WORKER_STALE_RUNNING_REQUEUE_SECONDS": "MORPHEUSWIRE_WORKER_STALE_RUNNING_REQUEUE_SECONDS",
    "SCREENWIRE_WORKER_STUCK_PROGRESS_PHASES": "MORPHEUSWIRE_WORKER_STUCK_PROGRESS_PHASES",
    "SCREENWIRE_WORKER_STUCK_PROGRESS_REQUEUE_SECONDS": "MORPHEUSWIRE_WORKER_STUCK_PROGRESS_REQUEUE_SECONDS",
    "SCREENWIRE_WORKER_SUPABASE_TRANSIENT_BASE_DELAY_SECONDS": "MORPHEUSWIRE_WORKER_SUPABASE_TRANSIENT_BASE_DELAY_SECONDS",
    "SCREENWIRE_WORKER_SUPABASE_TRANSIENT_MAX_DELAY_SECONDS": "MORPHEUSWIRE_WORKER_SUPABASE_TRANSIENT_MAX_DELAY_SECONDS",
    "SCREENWIRE_WORKER_SUPABASE_TRANSIENT_RETRIES": "MORPHEUSWIRE_WORKER_SUPABASE_TRANSIENT_RETRIES",
    "SCREENWIRE_WORKER_SYNC_INTERVAL_SECONDS": "MORPHEUSWIRE_WORKER_SYNC_INTERVAL_SECONDS",
    "SCREENWIRE_WORKSPACE_SNAPSHOT_TTL_SECONDS": "MORPHEUSWIRE_WORKSPACE_SNAPSHOT_TTL_SECONDS",
    "SCREENWIRE_WRITE_LEASE_JITTER_MAX_SECONDS": "MORPHEUSWIRE_WRITE_LEASE_JITTER_MAX_SECONDS",
    "SCREENWIRE_WRITE_LEASE_TTL_SECONDS": "MORPHEUSWIRE_WRITE_LEASE_TTL_SECONDS",
}

# Reverse direction so callers passing the canonical name can find the legacy.
CANONICAL_TO_LEGACY: Mapping[str, str] = {
    canonical: legacy for legacy, canonical in LEGACY_TO_CANONICAL.items()
}

# Names that are exported into subprocess env dicts (parent worker → child
# pipeline phase). These cross a Python-process boundary, so the parent
# must DUAL-WRITE both names — a child still running the pre-migration
# code reads only ``SCREENWIRE_CURRENT_*`` and would otherwise see no
# value. See module docstring §"Subprocess boundary exception".
SUBPROCESS_BOUNDARY_LEGACY_NAMES: frozenset[str] = frozenset({
    "SCREENWIRE_CURRENT_CORRELATION_ID",
    "SCREENWIRE_CURRENT_PHASE",
    "SCREENWIRE_CURRENT_PROJECT_ID",
    "SCREENWIRE_CURRENT_RUN_ID",
    "SCREENWIRE_CURRENT_TEAM_ID",
    "SCREENWIRE_CURRENT_USER_ID",
})

def apply_env_compat_layer(environ: MutableMapping[str, str] | None = None) -> int:
    """Populate canonical and legacy env-var names from each other.

    Two-way: for each (legacy, canonical) pair, whichever side is set
    populates the other if it's missing. When both sides are set the
    function does not auto-resolve a value mismatch — the caller likely
    set them deliberately and silent overwrite would be worse than the
    drift itself.

    Idempotency is **implicit**, not flag-based. The function always
    rescans the alias table; when both sides of every pair already
    agree (or are both unset) it returns 0 without writing. This is
    deliberate so post-startup mutations to mapped keys get mirrored
    on the next call — the previous one-shot flag let drift sit
    forever (see PR #114 review feedback). Cost is O(len(map)) dict
    lookups, ~microseconds.

    For env mutations made after startup that you want both names to
    track immediately, use :func:`dual_write_env` /
    :func:`dual_write_env_dict`. For periodic re-sync (e.g. after a
    block of unrelated mutations), call this function again — it's
    cheap and safe.

    Returns the number of vars populated on this call (0 if no work
    was needed).
    """
    env = environ if environ is not None else os.environ
    populated = 0
    for legacy, canonical in LEGACY_TO_CANONICAL.items():
        legacy_value = env.get(legacy)
        canonical_value = env.get(canonical)
        if canonical_value is None and legacy_value is not None:
            env[canonical] = legacy_value
            populated += 1
        elif legacy_value is None and canonical_value is not None:
            env[legacy] = canonical_value
            populated += 1
    return populated


# Backwards-compatible alias — semantically identical to
# :func:`apply_env_compat_layer`, but named to make re-sync intent
# explicit at the call site (e.g. after a block of env mutations that
# bypassed dual_write).
resync_env_compat_layer = apply_env_compat_layer


def get_env(canonical: str, default: str | None = None) -> str | None:
    """Canonical-first env-var lookup with legacy fallback.

    Callers pass the new ``MORPHEUSWIRE_*`` name. The lookup tries the
    canonical first (which is what Railway should be moving to), then
    falls back to the legacy ``SCREENWIRE_*`` value if the canonical
    isn't set. Useful in code paths that run before
    :func:`apply_env_compat_layer` has been invoked (e.g. module-import
    time in helpers that themselves provide the compat layer).
    """
    value = os.environ.get(canonical)
    if value is not None:
        return value
    legacy = CANONICAL_TO_LEGACY.get(canonical)
    if legacy:
        return os.environ.get(legacy, default)
    return default


def dual_write_env(
    canonical: str,
    value: str,
    environ: MutableMapping[str, str] | None = None,
) -> None:
    """Write both the canonical and the legacy name into the env mapping.

    Use this for the subprocess-boundary vars listed in
    :data:`SUBPROCESS_BOUNDARY_LEGACY_NAMES` (or for any var where the
    reader might be running pre-migration code). Setting only the
    canonical name leaves pre-migration readers blind; setting only the
    legacy name makes the rename pointless.

    Accepts the canonical name as the primary key. If the canonical is
    not in :data:`CANONICAL_TO_LEGACY`, only the canonical name is set
    (defensive — unknown vars just get a normal assignment).
    """
    env = environ if environ is not None else os.environ
    env[canonical] = value
    legacy = CANONICAL_TO_LEGACY.get(canonical)
    if legacy:
        env[legacy] = value


def dual_write_env_dict(
    pairs: Mapping[str, str],
    environ: MutableMapping[str, str] | None = None,
) -> None:
    """Bulk variant of :func:`dual_write_env`.

    Convenience for the worker / gateway code that exports a whole
    correlation dict into a subprocess env. Keys are canonical names.
    """
    for canonical, value in pairs.items():
        dual_write_env(canonical, value, environ=environ)
