"""Cross-service correlation tracing.

A shared correlation id threads every request from the gateway through the
pipeline_events row, the dispatched job payload and the worker logs, so an
operator can jump from a truncated UI row to the full trace in Railway stdout
with one grep. Pure stdlib: importable at any point during boot without
creating cycles. Lived in pipeline/graph/api.py until 2026-09-03, when the
graph package it shared a file with was retired.
"""

from __future__ import annotations

import contextvars
import logging
import os
import uuid
from datetime import datetime, timezone
from typing import Any

# ============================================================================
# Cross-Service Correlation Tracing (Pillar 1.3)
# ============================================================================
#
# A shared correlation_id (UUID4) threads through every request from the web
# gateway -> pipeline_events row -> dispatched job payload -> worker logs.
# Operators use the ID to jump from a truncated 4000-char SQL row in the UI to
# the full stack trace in Railway stdout:
#
#     grep <correlation_id> <railway_stdout_log>
#
# This module is imported by the gateway, the sidecar and the worker
# so both services speak the same tracing vocabulary. It intentionally has no
# dependency on core.logging or persistence.runtime: it is pure stdlib so
# it can be imported at any point during boot without creating cycles. See
# docs/01-architecture/Observability.md for the operator drill.

# ContextVar-backed trace state. Empty string means "not set" (ContextVar
# treats LookupError as not-configured; we use "" instead so every call site
# can treat it as falsy without a try/except).
correlation_id_var: contextvars.ContextVar[str] = contextvars.ContextVar(
    "morpheus_correlation_id", default=""
)
service_origin_var: contextvars.ContextVar[str] = contextvars.ContextVar(
    "morpheus_service_origin", default=""
)


def new_correlation_id() -> str:
    """Return a fresh UUID4 hex string for a new request/job.

    Hex (no dashes) so it greps cleanly and fits comfortably in log prefixes.
    """
    return uuid.uuid4().hex


def current_correlation_id() -> str:
    """Return the currently-bound correlation_id, or empty string if unset."""
    try:
        return correlation_id_var.get() or ""
    except LookupError:
        return ""


def current_service_origin() -> str:
    """Return the currently-bound service_origin (``"web"``/``"worker"``)."""
    try:
        return service_origin_var.get() or ""
    except LookupError:
        return ""


# Pillar 3.1 — Server-owned trace IDs.
#
# Prior to 2026-04-24 a non-empty client-supplied ``X-Correlation-ID``
# header was used verbatim as the authoritative trace identifier. That
# turned the header into a trust boundary: a malicious or buggy client
# could collide IDs with a privileged session, poison logs, or smuggle
# arbitrary strings into the JSONB ``details`` column. The new policy:
#
#   * The gateway ALWAYS mints the authoritative ``correlation_id``
#     (UUID4 hex). Client headers are recorded as a CLAIM, never used.
#   * The legacy "trust the header" behaviour is gated behind the env
#     var ``MORPHEUSWIRE_TRUST_CLIENT_CORRELATION_ID=1`` so test fixtures
#     that need to assert end-to-end propagation can flip it on.
#   * The client claim still travels through ``trace_fields()`` as
#     ``client_cid_claim`` so on-call can correlate "what the browser
#     thought the ID was" with the server-owned authoritative value.
#
# See docs/01-architecture/Observability.md "Server-owned trace IDs".

TRUST_CLIENT_CORRELATION_ID: bool = (
    os.getenv("MORPHEUSWIRE_TRUST_CLIENT_CORRELATION_ID", "").strip().lower()
    in {"1", "true", "yes", "on"}
)

# ContextVar holding the most recent client-supplied correlation_id claim
# (whatever the inbound header carried). Logged for debugging only — never
# promoted to the authoritative ``correlation_id`` unless the trust flag
# is explicitly enabled.
client_cid_claim_var: contextvars.ContextVar[str] = contextvars.ContextVar(
    "morpheus_client_cid_claim", default=""
)


def bind_correlation_id(
    correlation_id: str | None,
    service_origin: str,
    *,
    trusted: bool = False,
) -> tuple[contextvars.Token, contextvars.Token]:
    """Bind correlation_id + service_origin for the current async task.

    Returns a pair of tokens that callers MAY pass to
    :func:`reset_correlation_id` to restore the previous values. Middleware
    and job-claim sites use the returned tokens in a try/finally so context
    never leaks between requests/jobs.

    Pillar 3.1 trust-policy change: the supplied ``correlation_id`` is now
    treated as an UNTRUSTED CLAIM unless the module-level
    :data:`TRUST_CLIENT_CORRELATION_ID` flag is enabled. The authoritative
    ID returned through :func:`current_correlation_id` is ALWAYS a fresh
    server-minted UUID4. The original claim is preserved in
    :data:`client_cid_claim_var` and surfaces in :func:`trace_fields` as
    ``client_cid_claim`` so it remains greppable for support cases.

    Backwards compatibility:
      * Trusted server-side callers (worker job claim re-binding from a
        Supabase-DB-stored payload) can opt back in by setting the env
        var ``MORPHEUSWIRE_TRUST_CLIENT_CORRELATION_ID=1`` OR by passing
        a value AFTER setting that flag in process startup.
      * Public function signature is unchanged.
    """
    raw = correlation_id.strip() if isinstance(correlation_id, str) else ""
    # Always mint a fresh server-owned ID; only override when trust is
    # explicitly enabled AND a non-empty value was provided. The ``trusted``
    # kwarg is the server-internal escape hatch the worker uses when
    # re-binding from a job payload that was previously written to
    # morpheuswire_pipeline_jobs by the gateway — that value is server-owned
    # by construction (it never crossed an untrusted boundary), so honoring
    # it here preserves the cross-service trace chain.
    if (TRUST_CLIENT_CORRELATION_ID or trusted) and raw:
        cid = raw
        client_logged = "" if raw == "" else raw
    else:
        cid = new_correlation_id()
        client_logged = raw  # may be empty (no header was present)
        if raw:
            # Stamp a structured warning the first time we see a claim
            # that conflicts with the now-authoritative server cid. This
            # is the "client tried to set the trace id" signal that
            # security review will want to grep for.
            try:
                logging.getLogger("graph.api").info(
                    "client_provided_cid claim=%s authoritative=%s trusted=%s",
                    raw[:64], cid, TRUST_CLIENT_CORRELATION_ID,
                )
            except Exception as _exc:
                logging.getLogger("graph.api").debug("CID security log failed: %s", _exc, exc_info=True)

    # Always update the claim ContextVar — even when empty — so a fresh
    # request never inherits the previous request's claim through stale
    # state. The reset path below restores prior values via the tokens.
    try:
        client_cid_claim_var.set(client_logged)
    except Exception as _exc:
        logging.getLogger("graph.api").debug("CID claim ContextVar set failed: %s", _exc, exc_info=True)

    origin = (service_origin or "").strip()
    return (
        correlation_id_var.set(cid),
        service_origin_var.set(origin),
    )


def reset_correlation_id(
    tokens: tuple[contextvars.Token, contextvars.Token] | None,
) -> None:
    """Reset both ContextVars from the tokens returned by ``bind_correlation_id``."""
    if not tokens:
        return
    cid_token, origin_token = tokens
    try:
        correlation_id_var.reset(cid_token)
    except (ValueError, LookupError):
        pass
    try:
        service_origin_var.reset(origin_token)
    except (ValueError, LookupError):
        pass
    try:
        client_cid_claim_var.set("")
    except Exception as _exc:
        logging.getLogger("graph.api").debug("CID claim ContextVar reset failed: %s", _exc, exc_info=True)


def trace_fields() -> dict[str, str]:
    """Return the canonical trace bundle for pipeline_events ``details``.

    Pillar 1.3 baseline keys (always present):

    * ``correlation_id`` — server-owned UUID4 hex (Pillar 3.1: the gateway
      now mints this; the client header is no longer trusted).
    * ``service_origin`` — ``"web"`` or ``"worker"``.
    * ``timestamp_utc`` — ISO-8601 wall clock at log-build time.

    Pillar 3.1 additions (best-effort, present only when populated):

    * ``traceparent`` — W3C trace-context string for the active OTel
      span. Empty string when OTel has not been configured (local dev,
      tests, boot before configure_otel ran).
    * ``client_cid_claim`` — the original ``X-Correlation-ID`` value the
      client sent, retained for support drills. Empty string when the
      client did not send one. NEVER promoted to ``correlation_id``.

    Missing values are the empty string rather than absent so JSONB
    field checks stay simple.
    """
    bundle: dict[str, str] = {
        "correlation_id": current_correlation_id(),
        "service_origin": current_service_origin(),
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
    }
    # W3C traceparent — best-effort. Inline import keeps the legacy
    # graph.api import surface free of an OTel dependency.
    try:
        from observability.otel_setup import get_traceparent  # local import
        traceparent = get_traceparent() or ""
    except Exception:
        traceparent = ""
    bundle["traceparent"] = traceparent

    try:
        bundle["client_cid_claim"] = client_cid_claim_var.get() or ""
    except LookupError:
        bundle["client_cid_claim"] = ""
    return bundle


class CorrelationLogFilter(logging.Filter):
    """Prefix every log record with ``[cid=<hex>]`` so ``grep <id>`` works.

    Installed on the root logger at web gateway and worker startup so every
    stdout line carries the active request/job correlation_id — the same ID
    that lands in the pipeline_events JSONB ``details.correlation_id``
    column. Records emitted outside a bound request (boot, idle polling)
    are passed through unchanged rather than stamped with an empty prefix.
    """

    def filter(self, record: logging.LogRecord) -> bool:  # noqa: D401
        cid = current_correlation_id()
        # Pillar 3.1 — also stamp the active OTel span identifiers when
        # available. We do this BEFORE the early-return on empty cid so
        # spans emitted outside a bound request (boot probes, idle
        # polling) still propagate trace_id/span_id to the JSON payload.
        try:
            from observability.otel_setup import current_trace_and_span_ids
            trace_id, span_id = current_trace_and_span_ids()
        except Exception:
            trace_id, span_id = "", ""
        if trace_id:
            record.trace_id = trace_id
        if span_id:
            record.span_id = span_id

        if not cid:
            return True
        # The JSON formatter (core.logging.StructuredFormatter) calls
        # record.getMessage() which applies args to msg. Stamping record.msg
        # before formatting keeps the prefix in both the JSON payload's
        # ``message`` field and the text-mode line.
        try:
            existing = str(record.msg)
        except Exception:
            return True
        if existing.startswith("[cid="):
            return True
        record.msg = f"[cid={cid}] {existing}"
        # Also surface on the record itself so downstream handlers that
        # serialize record.__dict__ (Railway stdout, file handler) see it.
        record.correlation_id = cid
        return True


def install_correlation_log_filter(logger: logging.Logger | None = None) -> None:
    """Attach :class:`CorrelationLogFilter` to ``logger`` (defaults to root).

    Idempotent: repeated calls never stack duplicate filters.
    """
    target = logger if logger is not None else logging.getLogger()
    for existing in target.filters:
        if isinstance(existing, CorrelationLogFilter):
            return
    target.addFilter(CorrelationLogFilter())
    # Also attach to each existing handler so records that go directly to a
    # handler (rather than propagating through the logger tree) still get
    # stamped. New handlers added later will pick up the logger-level filter.
    for handler in target.handlers:
        has_filter = any(isinstance(f, CorrelationLogFilter) for f in handler.filters)
        if not has_filter:
            handler.addFilter(CorrelationLogFilter())


# --------------------------------------------------------------------------
# End of cross-service correlation tracing block
# --------------------------------------------------------------------------
