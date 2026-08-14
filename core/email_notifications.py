"""Product email notifications, delivered through Resend.

Auth emails (signup confirmation, password recovery) are rendered by the
Supabase edge function in ``supabase/functions/send-email/index.ts``; this
module is the Python-side sender for product email beyond auth — the
phase-completion nudge and the purchase receipt.

Contract mirrors ``core.alerts``:
- No-op when ``RESEND_API_KEY`` is unset, so callers never guard on
  availability.
- Fail-open: delivery errors are logged and swallowed, never raised.
- Dedup TTL: a repeated send for the same (kind, recipient, reference)
  inside the window is suppressed, so a re-run phase or a webhook/poll
  fulfillment race does not double-mail the same person.
"""

from __future__ import annotations

import logging
import os
import time
from typing import Any
from urllib.parse import quote

import httpx

logger = logging.getLogger("core.email_notifications")

RESEND_ENDPOINT = "https://api.resend.com/emails"

_DEFAULT_FROM = "Morpheus Wire <io@morpheuswire.io>"
_DEFAULT_APP_URL = "https://app.morpheuswire.io"
_DEFAULT_SUPPORT_EMAIL = "info@morpheuswire.io"

_MAX_DEDUP_ENTRIES = 500
_recent_sends: dict[str, float] = {}


def _env(name: str, default: str = "") -> str:
    return (os.getenv(name) or default).strip()


def _dedup_ttl_seconds() -> float:
    try:
        return float(_env("MORPHEUSWIRE_NOTIFY_DEDUP_TTL_SECONDS", "3600"))
    except ValueError:
        return 3600.0


def email_notifications_configured() -> bool:
    return bool(_env("RESEND_API_KEY"))


def _from_address() -> str:
    return _env("MORPHEUSWIRE_NOTIFY_FROM_EMAIL") or _DEFAULT_FROM


def _app_url() -> str:
    return (_env("MORPHEUSWIRE_APP_URL") or _DEFAULT_APP_URL).rstrip("/")


def _support_email() -> str:
    return _env("SUPPORT_EMAIL") or _DEFAULT_SUPPORT_EMAIL


async def _claim_cross_process(kind: str, reference: str) -> bool:
    """Durable dedup arbiter for replicas and restarts.

    The in-process TTL cache below cannot see a sibling gateway replica
    handling the webhook while this one handles the poll, nor a restart
    inside the window. The idempotency_cache claim closes both; when that
    table is unreachable the claim fails open and the TTL cache remains
    the only guard.
    """
    try:
        from core.idempotency import claim_notification_key

        return await claim_notification_key(kind, reference)
    except Exception as exc:
        logger.debug("notify_claim_failed error=%s", str(exc)[:200])
        return True


async def _release_cross_process(kind: str, reference: str) -> None:
    """Give a durable claim back after a failed delivery.

    Without this a lost send would hold the idempotency row for its whole
    retention window, blocking every later retry — this process's and any
    other's.
    """
    try:
        from core.idempotency import release_notification_key

        await release_notification_key(kind, reference)
    except Exception as exc:
        logger.debug("notify_claim_release_failed error=%s", str(exc)[:200])


def _seen_recently(key: str) -> bool:
    """Read-only dedup check.

    Recording is deliberately separate (_record_send, on delivery success
    only) so a lost durable claim or a failed delivery does not consume
    the window and suppress the retry that would actually send.
    """
    last_seen = _recent_sends.get(key)
    return last_seen is not None and (time.monotonic() - last_seen) < _dedup_ttl_seconds()


def _record_send(key: str) -> None:
    now = time.monotonic()
    ttl = _dedup_ttl_seconds()
    if len(_recent_sends) >= _MAX_DEDUP_ENTRIES:
        stale = [k for k, t in _recent_sends.items() if (now - t) >= ttl]
        for k in stale:
            _recent_sends.pop(k, None)
        # A TTL sweep alone cannot shrink a cache whose entries are all
        # still fresh; evict oldest-first so the cap is a real bound.
        overflow = len(_recent_sends) - _MAX_DEDUP_ENTRIES + 1
        if overflow > 0:
            oldest = sorted(_recent_sends.items(), key=lambda item: item[1])[:overflow]
            for k, _ in oldest:
                _recent_sends.pop(k, None)
    _recent_sends[key] = now


def _escape_html(value: str) -> str:
    return (
        value.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
        .replace("'", "&#39;")
    )


def _render_email(
    *,
    subject: str,
    intro: str,
    facts: list[tuple[str, str]],
    cta_label: str,
    cta_url: str,
) -> tuple[str, str]:
    """Render (html, text) in the same dark, image-free shell as the auth
    emails so both email families read as one product."""
    support = _support_email()
    safe_subject = _escape_html(subject)
    safe_intro = _escape_html(intro)
    safe_cta_url = _escape_html(cta_url)
    safe_support = _escape_html(support)

    fact_rows = "".join(
        '<tr>'
        f'<td style="padding:6px 14px 6px 0;font-size:11px;letter-spacing:0.14em;'
        f'text-transform:uppercase;color:#8db9d0;white-space:nowrap;">{_escape_html(label)}</td>'
        f'<td style="padding:6px 0;font-size:14px;line-height:1.6;color:#ffffff;">{_escape_html(value)}</td>'
        "</tr>"
        for label, value in facts
    )
    facts_block = (
        '<div style="margin:0 0 22px;padding:16px 18px;border-radius:16px;background:#09131d;border:1px solid #193042;">'
        f'<table role="presentation" cellspacing="0" cellpadding="0">{fact_rows}</table></div>'
        if fact_rows
        else ""
    )

    html = f"""<!doctype html>
<html lang="en">
  <body style="margin:0;padding:0;background:#07111b;color:#f4f8fb;font-family:Inter,Arial,sans-serif;">
    <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="background:#07111b;padding:32px 16px;">
      <tr>
        <td align="center">
          <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="max-width:640px;background:#0d1824;border:1px solid #193042;border-radius:20px;overflow:hidden;">
            <tr>
              <td style="padding:32px 32px 20px;background:linear-gradient(135deg,#0d1824 0%,#13293c 100%);border-bottom:1px solid #193042;">
                <div style="display:inline-block;padding:10px 14px;border:1px solid rgba(255,255,255,0.12);border-radius:999px;font-size:11px;letter-spacing:0.18em;text-transform:uppercase;color:#d8eef7;">
                  Morpheus Wire
                </div>
                <h1 style="margin:20px 0 10px;font-size:30px;line-height:1.05;color:#ffffff;">{safe_subject}</h1>
                <p style="margin:0;font-size:15px;line-height:1.6;color:#c7d7e5;">{safe_intro}</p>
              </td>
            </tr>
            <tr>
              <td style="padding:28px 32px 24px;">
                {facts_block}
                <table role="presentation" cellspacing="0" cellpadding="0" style="margin:0 0 22px;">
                  <tr>
                    <td align="center" bgcolor="#65d3ff" style="border-radius:999px;">
                      <a href="{safe_cta_url}" style="display:inline-block;padding:14px 22px;font-size:14px;font-weight:700;color:#031018;text-decoration:none;">{_escape_html(cta_label)}</a>
                    </td>
                  </tr>
                </table>
                <p style="margin:0 0 14px;font-size:13px;line-height:1.7;word-break:break-all;color:#8db9d0;">Or open this URL: <span style="color:#ffffff;">{safe_cta_url}</span></p>
                <p style="margin:0;font-size:13px;line-height:1.7;color:#8db9d0;">Need help? Contact <a href="mailto:{safe_support}" style="color:#d8eef7;">{safe_support}</a>.</p>
              </td>
            </tr>
          </table>
        </td>
      </tr>
    </table>
  </body>
</html>"""

    text_lines = ["MORPHEUS WIRE", "", subject, intro, ""]
    text_lines.extend(f"{label}: {value}" for label, value in facts)
    if facts:
        text_lines.append("")
    text_lines.extend([f"{cta_label}: {cta_url}", f"Need help? {support}"])
    return html, "\n".join(text_lines)


async def _deliver(*, to: str, subject: str, html: str, text: str) -> bool:
    api_key = _env("RESEND_API_KEY")
    if not api_key:
        return False
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(10.0, connect=5.0)) as client:
            response = await client.post(
                RESEND_ENDPOINT,
                json={
                    "from": _from_address(),
                    "to": [to],
                    "subject": subject,
                    "html": html,
                    "text": text,
                },
                headers={
                    "Authorization": f"Bearer {api_key}",
                    "Content-Type": "application/json",
                },
            )
        if response.status_code >= 400:
            logger.warning(
                "notify_email_non_2xx status=%d body=%s",
                response.status_code,
                response.text[:200],
            )
            return False
        # Recipient address is deliberately not logged (PII).
        logger.info("notify_email_sent subject=%s", subject)
        return True
    except Exception as exc:
        logger.warning("notify_email_failed error=%s", str(exc)[:200])
        return False


async def send_phase_complete_email(
    *,
    to: str,
    project_id: str,
    project_name: str,
    target_phase: int,
    completion_message: str,
) -> bool:
    """Nudge the project owner back into the studio after a phase lands.

    Returns True only when a message was handed to the provider.
    """
    recipient = (to or "").strip()
    if not recipient or not email_notifications_configured():
        return False
    dedup_key = f"phase:{recipient}:{project_id}:{target_phase}"
    claim_reference = f"{recipient}:{project_id}:{target_phase}"
    if _seen_recently(dedup_key):
        return False
    if not await _claim_cross_process("phase_complete", claim_reference):
        return False

    project_label = (project_name or "").strip() or project_id
    subject = (completion_message or "").strip() or f"Phase {target_phase} completed"
    continue_url = f"{_app_url()}/?project={quote(project_id, safe='')}"
    intro = (
        f"Your project “{project_label}” just finished a pipeline phase "
        "and is ready for your next step. Jump back into the studio to review "
        "the results and continue."
    )
    html, text = _render_email(
        subject=subject,
        intro=intro,
        facts=[("Project", project_label), ("Milestone", subject)],
        cta_label="Continue your project",
        cta_url=continue_url,
    )
    delivered = await _deliver(
        to=recipient, subject=f"{subject} — {project_label}", html=html, text=text
    )
    if delivered:
        _record_send(dedup_key)
    else:
        await _release_cross_process("phase_complete", claim_reference)
    return delivered


async def send_purchase_receipt_email(*, to: str, order: dict[str, Any]) -> bool:
    """Send a purchase receipt for a fulfilled payment order.

    Receipts are transactional and carry no opt-out. The order dict is the
    persisted payment-order row as returned by fulfill_order.
    """
    recipient = (to or "").strip()
    if not recipient or not email_notifications_configured():
        return False
    order_id = str(order.get("id") or "").strip()
    if not order_id:
        return False
    dedup_key = f"order:{recipient}:{order_id}"
    claim_reference = f"{recipient}:{order_id}"
    if _seen_recently(dedup_key):
        return False
    if not await _claim_cross_process("purchase_receipt", claim_reference):
        return False

    order_type = str(order.get("order_type") or "")
    metadata = order.get("metadata") or {}
    description = str(metadata.get("description") or "").strip() or (
        "Credit pack purchase" if order_type == "pack" else "Subscription"
    )
    amount_usd = float(order.get("amount_usd") or 0)
    credits_granted = float(order.get("credits_granted") or order.get("credits") or 0)

    facts = [
        ("Purchase", description),
        ("Amount", f"${amount_usd:,.2f} USD"),
    ]
    if credits_granted > 0:
        facts.append(("Credits added", f"{credits_granted:,.0f}"))
    facts.append(("Order", order_id))

    html, text = _render_email(
        subject="Thanks for your purchase",
        intro=(
            f"Your payment for {description} went through and everything is "
            "ready to use. This email is your receipt."
        ),
        facts=facts,
        cta_label="Open the studio",
        cta_url=f"{_app_url()}/",
    )
    delivered = await _deliver(
        to=recipient,
        subject=f"Receipt: {description}",
        html=html,
        text=text,
    )
    if delivered:
        _record_send(dedup_key)
    else:
        await _release_cross_process("purchase_receipt", claim_reference)
    return delivered


async def resolve_user_email(user_id: str) -> str | None:
    """Resolve a Supabase auth user id to its email via the admin API.

    Fail-open: any config gap, transport error, or non-2xx returns None.
    """
    uid = (user_id or "").strip()
    supabase_url = _env("SUPABASE_URL").rstrip("/")
    service_key = _env("SUPABASE_SERVICE_ROLE_KEY")
    if not uid or not supabase_url or not service_key:
        return None
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(10.0, connect=5.0)) as client:
            response = await client.get(
                f"{supabase_url}/auth/v1/admin/users/{quote(uid, safe='')}",
                headers={
                    "apikey": service_key,
                    "Authorization": f"Bearer {service_key}",
                },
            )
        if response.status_code >= 400:
            logger.warning(
                "notify_email_user_lookup_non_2xx status=%d", response.status_code
            )
            return None
        payload = response.json()
        email = str(payload.get("email") or "").strip() if isinstance(payload, dict) else ""
        return email or None
    except Exception as exc:
        logger.warning("notify_email_user_lookup_failed error=%s", str(exc)[:200])
        return None


__all__ = [
    "email_notifications_configured",
    "send_phase_complete_email",
    "send_purchase_receipt_email",
    "resolve_user_email",
]
