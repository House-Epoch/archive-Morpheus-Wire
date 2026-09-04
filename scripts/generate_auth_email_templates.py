#!/usr/bin/env python3
"""Generate the Supabase auth email templates from the branded shell.

``supabase/config.toml`` points each auth email at a file under
``supabase/templates/``; Supabase substitutes ``{{ .SiteURL }}``,
``{{ .TokenHash }}``, ``{{ .Token }}``, ``{{ .Email }}`` and
``{{ .NewEmail }}`` at send time. This script renders those files through
``core.email_shell`` so auth mail matches the receipts and project updates.

    python scripts/generate_auth_email_templates.py
"""
from __future__ import annotations

import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from core.email_shell import EmailContent, render_html  # noqa: E402

OUT = REPO / "supabase" / "templates"
APP_URL = "https://app.morpheuswire.io"
SUPPORT = "info@morpheuswire.io"
HANDOFF = "{{ .SiteURL }}/auth/action?token_hash={{ .TokenHash }}&type="
SCANNER_NOTE = (
    " The link opens a short handoff page first, so mail scanners cannot use "
    "it before you do."
)

TEMPLATES: dict[str, EmailContent] = {
    "confirmation": EmailContent(
        kicker="Welcome",
        subject="Confirm your account",
        intro="Thanks for joining Morpheus Wire. Confirm your email address to open the studio." + SCANNER_NOTE,
        cta_label="Confirm my email",
        cta_url=HANDOFF + "email",
        to="{{ .Email }}",
        why="If you did not create a Morpheus Wire account, you can ignore this email.",
    ),
    "recovery": EmailContent(
        kicker="Password reset",
        subject="Reset your password",
        intro="Use the button below to choose a new password for your Morpheus Wire account." + SCANNER_NOTE,
        cta_label="Choose a new password",
        cta_url=HANDOFF + "recovery&next=%2Fupdate-password",
        to="{{ .Email }}",
        why="If you did not ask for a reset, ignore this email. Your password stays the same.",
    ),
    "magic_link": EmailContent(
        kicker="Sign in",
        subject="Your sign-in link",
        intro="Here is the link you asked for to sign in to Morpheus Wire without a password." + SCANNER_NOTE,
        cta_label="Sign in to Morpheus Wire",
        cta_url=HANDOFF + "magiclink",
        to="{{ .Email }}",
        why="If you did not request this link, you can ignore this email.",
    ),
    "invite": EmailContent(
        kicker="Invitation",
        subject="You are invited to Morpheus Wire",
        intro="Someone has invited you to create projects in the Morpheus Wire studio. Accept the invitation to set up your account." + SCANNER_NOTE,
        cta_label="Accept invitation",
        cta_url=HANDOFF + "invite",
        to="{{ .Email }}",
        why="If you were not expecting an invitation, you can ignore this email.",
    ),
    "email_change": EmailContent(
        kicker="Email change",
        subject="Confirm your new email address",
        intro="You asked to change the email address on your Morpheus Wire account. Confirm the new address to finish." + SCANNER_NOTE,
        facts=[("Current", "{{ .Email }}"), ("New", "{{ .NewEmail }}")],
        cta_label="Confirm email change",
        cta_url=HANDOFF + "email_change",
        why="If you did not request this change, contact support right away.",
    ),
    "reauthentication": EmailContent(
        kicker="Security check",
        subject="Your one-time code",
        intro="Enter this code in the studio to confirm it is you before making a sensitive account change. It expires shortly.",
        code="{{ .Token }}",
        to="{{ .Email }}",
        why="If you did not request a code, you can ignore this email.",
    ),
    "password_changed_notification": EmailContent(
        kicker="Security notice",
        subject="Your password was changed",
        intro="The password on your Morpheus Wire account was just changed. No action is needed if this was you.",
        to="{{ .Email }}",
        why="If this was not you, reset your password right away and write to support.",
    ),
}


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    for name, content in TEMPLATES.items():
        content.raw_html_urls = True
        content.app_url = APP_URL
        content.support_email = SUPPORT
        html = render_html(content)
        (OUT / f"{name}.html").write_text(html + "\n", encoding="utf-8")
        print("wrote", OUT / f"{name}.html")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
