"""The branded email shell: logo, brand, plain-text twin, template safety."""
from __future__ import annotations

import re
from pathlib import Path

from core.email_shell import EmailContent, render, render_html, render_text

REPO = Path(__file__).resolve().parents[1]


def _sample() -> EmailContent:
    return EmailContent(
        subject="Thanks for your purchase",
        intro="Your payment for Blaze credit pack went through.",
        facts=[("Purchase", "Blaze credit pack"), ("Amount", "$24.99 USD")],
        cta_label="Open the studio",
        cta_url="https://app.morpheuswire.io/?ref=<receipt>",
        kicker="Receipt",
        why="This receipt was sent to the account that made the purchase.",
        support_email="info@morpheuswire.io",
        app_url="https://app.morpheuswire.io",
    )


def test_html_carries_the_hosted_logo_with_alt_text_and_no_svg() -> None:
    html = render_html(_sample())
    assert '<img src="https://app.morpheuswire.io/email/logo-icon.png"' in html
    assert 'alt="Morpheus Wire"' in html
    assert ">Morpheus Wire</a>" in html  # the name reads even with images blocked
    assert "<svg" not in html
    assert "data:image" not in html
    # Every gradient sits beside a solid bgcolor fallback.
    assert html.count("background-image:linear-gradient") == html.count('bgcolor="#6f5cff"')
    # Hidden preheader precedes the layout table.
    assert html.index("display:none;max-height:0") < html.index('<table role="presentation"')


def test_html_escapes_user_content_and_urls() -> None:
    html = render_html(_sample())
    assert "?ref=&lt;receipt&gt;" in html
    assert "<receipt>" not in html
    assert "Blaze credit pack" in html
    assert "$24.99 USD" in html


def test_text_twin_carries_every_fact_link_and_the_brand() -> None:
    text = render_text(_sample())
    assert text.startswith("MORPHEUS WIRE\nReceipt")
    assert "Purchase: Blaze credit pack" in text
    assert "Amount: $24.99 USD" in text
    assert "Open the studio: https://app.morpheuswire.io/?ref=<receipt>" in text
    assert "info@morpheuswire.io" in text
    assert "This receipt was sent to the account that made the purchase." in text
    assert "<" not in text.replace("<receipt>", "")


def test_render_returns_html_and_text_pair() -> None:
    html, text = render(_sample())
    assert html.startswith("<!doctype html>")
    assert "MORPHEUS WIRE" in text


def test_code_block_renders_without_a_button() -> None:
    content = EmailContent(subject="Your one-time code", intro="Enter this code.", code="123456")
    html = render_html(content)
    assert "123456" in html
    assert "border-radius:999px" not in html  # no CTA button
    assert "One-time code: 123456" in render_text(content)


def test_generated_auth_templates_match_the_shell_and_keep_placeholders() -> None:
    from scripts.generate_auth_email_templates import TEMPLATES

    for name, content in TEMPLATES.items():
        path = REPO / "supabase" / "templates" / f"{name}.html"
        html = path.read_text(encoding="utf-8")
        assert "/email/logo-icon.png" in html, name
        assert 'alt="Morpheus Wire"' in html, name
        placeholders = set(re.findall(r"{{ \.\w+ }}", html))
        if content.cta_url:
            assert "{{ .SiteURL }}" in placeholders and "{{ .TokenHash }}" in placeholders, name
            # Go template placeholders are emitted verbatim, never HTML-escaped.
            assert "%7B%7B" not in html and "&#123;" not in html, name
        if content.code:
            assert "{{ .Token }}" in placeholders, name
