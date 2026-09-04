"""The one branded shell every Morpheus Wire email renders through.

Used by ``core.email_notifications`` (receipts, project progress) and, in
its TypeScript twin, by ``supabase/functions/send-email`` (auth mail). The
Supabase SMTP templates under ``supabase/templates/`` are generated from
this module by ``scripts/generate_auth_email_templates.py`` so all three
families look like one product.

Rules the shell keeps:
- tables and inline styles only (Outlook, Gmail, Apple Mail);
- a real ``<img>`` for the logo icon beside a text wordmark, never SVG or
  data URIs (Gmail strips both); the PNG is served from the Studio's public
  folder with alt text, and the name still reads when images are blocked;
- every colour has a solid fallback (``bgcolor``) beside any gradient;
- a hidden preheader so the inbox preview reads well;
- ``render_text`` produces the plain-text twin that Resend sends as the
  ``text`` part, so a client that rejects HTML still gets the content.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from html import escape

BRAND_NAME = "Morpheus Wire"
BRAND_SITE = "https://morpheuswire.io"
BRAND_PURPLE = "#6f5cff"
BRAND_CYAN = "#4dc9ff"
INK = "#111827"
INK_SOFT = "#4b5563"
INK_MUTED = "#6b7280"
LINE = "#e4e8ef"
PAGE_BG = "#f3f5f9"
CARD_BG = "#ffffff"
PANEL_BG = "#f7f8fb"


@dataclass
class EmailContent:
    subject: str
    intro: str
    cta_label: str = ""
    cta_url: str = ""
    kicker: str = ""
    preheader: str = ""
    facts: list[tuple[str, str]] = field(default_factory=list)
    code: str = ""
    code_label: str = "One-time code"
    why: str = ""
    support_email: str = "info@morpheuswire.io"
    app_url: str = "https://app.morpheuswire.io"
    to: str = ""
    raw_html_urls: bool = False
    """When True, ``cta_url`` is emitted verbatim (Go template placeholders)."""


def _esc(value: str) -> str:
    return escape(value, quote=True)


def _url(content: EmailContent, value: str) -> str:
    return value if content.raw_html_urls else _esc(value)


def render_html(content: EmailContent) -> str:
    icon_url = f"{content.app_url.rstrip('/')}/email/logo-icon.png"
    year = datetime.now(timezone.utc).year
    preheader = content.preheader or content.intro

    kicker_html = (
        f'<p style="margin:0 0 10px;font-size:11px;letter-spacing:0.16em;text-transform:uppercase;'
        f'font-weight:700;color:{BRAND_PURPLE};">{_esc(content.kicker)}</p>'
        if content.kicker
        else ""
    )

    fact_rows = "".join(
        "<tr>"
        f'<td style="padding:8px 16px 8px 0;font-size:12px;letter-spacing:0.08em;text-transform:uppercase;'
        f'color:{INK_MUTED};white-space:nowrap;vertical-align:top;">{_esc(label)}</td>'
        f'<td style="padding:8px 0;font-size:15px;line-height:1.5;color:{INK};">{_esc(value)}</td>'
        "</tr>"
        for label, value in content.facts
    )
    facts_html = (
        f'<table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="margin:0 0 24px;">'
        f'<tr><td bgcolor="{PANEL_BG}" style="padding:14px 18px;border:1px solid {LINE};border-radius:12px;background:{PANEL_BG};">'
        f'<table role="presentation" cellspacing="0" cellpadding="0">{fact_rows}</table></td></tr></table>'
        if fact_rows
        else ""
    )

    cta_html = ""
    link_html = ""
    if content.cta_label and content.cta_url:
        href = _url(content, content.cta_url)
        cta_html = (
            '<table role="presentation" cellspacing="0" cellpadding="0" style="margin:0 0 18px;">'
            f'<tr><td align="center" bgcolor="{BRAND_PURPLE}" style="border-radius:999px;background:{BRAND_PURPLE};'
            f"background-image:linear-gradient(90deg,{BRAND_PURPLE},{BRAND_CYAN});\">"
            f'<a href="{href}" style="display:inline-block;padding:14px 28px;font-size:15px;font-weight:700;'
            f'color:#ffffff;text-decoration:none;border-radius:999px;">{_esc(content.cta_label)}</a>'
            "</td></tr></table>"
        )
        link_html = (
            f'<p style="margin:0 0 24px;font-size:13px;line-height:1.7;color:{INK_MUTED};">'
            "If the button does not open, copy this link into your browser:<br>"
            f'<a href="{href}" style="color:{BRAND_PURPLE};word-break:break-all;">{href}</a></p>'
        )

    code_html = (
        f'<table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="margin:0 0 24px;">'
        f'<tr><td bgcolor="{PANEL_BG}" align="center" style="padding:18px;border:1px solid {LINE};border-radius:12px;background:{PANEL_BG};">'
        f'<p style="margin:0 0 6px;font-size:12px;letter-spacing:0.08em;text-transform:uppercase;color:{INK_MUTED};">{_esc(content.code_label)}</p>'
        f'<p style="margin:0;font-size:28px;letter-spacing:0.22em;font-weight:700;color:{INK};font-family:Menlo,Consolas,monospace;">{_url(content, content.code)}</p>'
        "</td></tr></table>"
        if content.code
        else ""
    )

    to_html = (
        f'<p style="margin:0 0 18px;font-size:13px;line-height:1.7;color:{INK_MUTED};">'
        f"Sent to {_url(content, content.to)}.</p>"
        if content.to
        else ""
    )
    why_html = (
        f'<p style="margin:0 0 10px;font-size:12px;line-height:1.7;color:{INK_MUTED};">{_url(content, content.why)}</p>'
        if content.why
        else ""
    )
    support = _esc(content.support_email)

    return f"""<!doctype html>
<html lang="en">
  <head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <meta name="color-scheme" content="light">
    <title>{_esc(content.subject)}</title>
  </head>
  <body style="margin:0;padding:0;background:{PAGE_BG};font-family:-apple-system,'Segoe UI',Helvetica,Arial,sans-serif;">
    <div style="display:none;max-height:0;overflow:hidden;opacity:0;color:transparent;">{_esc(preheader)}</div>
    <table role="presentation" width="100%" cellspacing="0" cellpadding="0" bgcolor="{PAGE_BG}" style="background:{PAGE_BG};">
      <tr>
        <td align="center" style="padding:32px 16px;">
          <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="max-width:600px;">
            <tr>
              <td bgcolor="{BRAND_PURPLE}" style="height:6px;line-height:6px;font-size:6px;border-radius:18px 18px 0 0;background:{BRAND_PURPLE};background-image:linear-gradient(90deg,{BRAND_PURPLE},{BRAND_CYAN});">&nbsp;</td>
            </tr>
            <tr>
              <td bgcolor="{CARD_BG}" style="background:{CARD_BG};border:1px solid {LINE};border-top:0;border-radius:0 0 18px 18px;">
                <table role="presentation" width="100%" cellspacing="0" cellpadding="0">
                  <tr>
                    <td style="padding:28px 36px 4px;">
                      <table role="presentation" cellspacing="0" cellpadding="0">
                        <tr>
                          <td style="padding-right:12px;vertical-align:middle;"><a href="{_esc(content.app_url)}" style="text-decoration:none;"><img src="{_esc(icon_url)}" width="44" height="44" alt="{BRAND_NAME}" style="display:block;width:44px;height:44px;border:0;outline:none;"></a></td>
                          <td style="vertical-align:middle;"><a href="{_esc(content.app_url)}" style="text-decoration:none;font-size:20px;font-weight:700;letter-spacing:-0.01em;color:{INK};">{BRAND_NAME}</a><br><span style="font-size:11px;letter-spacing:0.18em;text-transform:uppercase;color:{BRAND_PURPLE};">Dream. Connect. Build.</span></td>
                        </tr>
                      </table>
                    </td>
                  </tr>
                  <tr>
                    <td style="padding:20px 36px 8px;">
                      {kicker_html}
                      <h1 style="margin:0 0 12px;font-size:26px;line-height:1.25;font-weight:700;color:{INK};">{_esc(content.subject)}</h1>
                      <p style="margin:0 0 24px;font-size:16px;line-height:1.65;color:{INK_SOFT};">{_esc(content.intro)}</p>
                      {facts_html}
                      {code_html}
                      {cta_html}
                      {link_html}
                      {to_html}
                    </td>
                  </tr>
                  <tr>
                    <td style="padding:0 36px;"><div style="height:1px;line-height:1px;font-size:1px;background:{LINE};">&nbsp;</div></td>
                  </tr>
                  <tr>
                    <td style="padding:20px 36px 28px;">
                      <p style="margin:0 0 10px;font-size:13px;line-height:1.7;color:{INK_MUTED};">Questions? Reply to this email or write to <a href="mailto:{support}" style="color:{BRAND_PURPLE};">{support}</a>.</p>
                      {why_html}
                      <table role="presentation" cellspacing="0" cellpadding="0" style="margin-top:6px;">
                        <tr>
                          <td style="padding-right:8px;vertical-align:middle;"><img src="{_esc(icon_url)}" width="20" height="20" alt="" style="display:block;width:20px;height:20px;border:0;"></td>
                          <td style="font-size:12px;line-height:1.6;color:{INK_MUTED};vertical-align:middle;">{BRAND_NAME} · <a href="{BRAND_SITE}" style="color:{INK_MUTED};">morpheuswire.io</a> · © {year}</td>
                        </tr>
                      </table>
                    </td>
                  </tr>
                </table>
              </td>
            </tr>
          </table>
        </td>
      </tr>
    </table>
  </body>
</html>"""


def render_text(content: EmailContent) -> str:
    lines = [BRAND_NAME.upper()]
    if content.kicker:
        lines.append(content.kicker)
    lines += ["", content.subject, "", content.intro, ""]
    if content.facts:
        lines += [f"{label}: {value}" for label, value in content.facts]
        lines.append("")
    if content.code:
        lines += [f"{content.code_label}: {content.code}", ""]
    if content.cta_label and content.cta_url:
        lines += [f"{content.cta_label}: {content.cta_url}", ""]
    if content.to:
        lines.append(f"Sent to {content.to}.")
    lines.append(f"Questions? Write to {content.support_email}.")
    if content.why:
        lines.append(content.why)
    lines += ["", f"{BRAND_NAME} · {BRAND_SITE}"]
    return "\n".join(lines)


def render(content: EmailContent) -> tuple[str, str]:
    return render_html(content), render_text(content)


__all__ = ["EmailContent", "render", "render_html", "render_text", "BRAND_NAME"]
