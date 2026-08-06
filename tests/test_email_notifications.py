"""Product email notification tests (core/email_notifications.py).

The module's contract: no-op when RESEND_API_KEY is unset, fail-open on
delivery errors, and TTL dedup so a re-run phase or a webhook/poll
fulfillment race never double-mails the same recipient.
"""
from __future__ import annotations

import pytest

from core import email_notifications


@pytest.fixture(autouse=True)
def _fresh_dedup_cache(monkeypatch):
    monkeypatch.setattr(email_notifications, "_recent_sends", {})


@pytest.fixture
def deliveries(monkeypatch):
    sent: list[dict] = []

    async def _capture(*, to, subject, html, text):
        sent.append({"to": to, "subject": subject, "html": html, "text": text})
        return True

    monkeypatch.setattr(email_notifications, "_deliver", _capture)
    monkeypatch.setenv("RESEND_API_KEY", "re_test_key")
    return sent


async def test_unconfigured_sender_is_a_no_op(monkeypatch):
    monkeypatch.delenv("RESEND_API_KEY", raising=False)

    async def _explode(**kwargs):  # pragma: no cover - must not be reached
        raise AssertionError("_deliver must not be called when unconfigured")

    monkeypatch.setattr(email_notifications, "_deliver", _explode)
    assert not email_notifications.email_notifications_configured()
    assert (
        await email_notifications.send_phase_complete_email(
            to="owner@example.test",
            project_id="proj_1",
            project_name="Balloon Kitten",
            target_phase=5,
            completion_message="Story Atom frame images completed",
        )
        is False
    )
    assert (
        await email_notifications.send_purchase_receipt_email(
            to="buyer@example.test", order={"id": "order-1"}
        )
        is False
    )


async def test_phase_email_links_back_to_the_project(deliveries):
    ok = await email_notifications.send_phase_complete_email(
        to="owner@example.test",
        project_id="balloon_kitten_1776",
        project_name="Balloon Kitten",
        target_phase=5,
        completion_message="Story Atom frame images completed",
    )
    assert ok is True
    assert len(deliveries) == 1
    message = deliveries[0]
    assert message["to"] == "owner@example.test"
    assert message["subject"] == "Story Atom frame images completed — Balloon Kitten"
    # The PR #303 deep-link fix makes /?project= open the linked project.
    assert "https://app.morpheuswire.io/?project=balloon_kitten_1776" in message["html"]
    assert "https://app.morpheuswire.io/?project=balloon_kitten_1776" in message["text"]
    assert "Balloon Kitten" in message["text"]


async def test_phase_email_blank_recipient_is_rejected(deliveries):
    ok = await email_notifications.send_phase_complete_email(
        to="   ",
        project_id="proj_1",
        project_name="Balloon Kitten",
        target_phase=5,
        completion_message="Story Atom frame images completed",
    )
    assert ok is False
    assert deliveries == []


async def test_phase_email_dedups_same_phase_but_not_other_phases(deliveries):
    kwargs = dict(
        to="owner@example.test",
        project_id="proj_1",
        project_name="Balloon Kitten",
        completion_message="Entity reference rendering completed",
    )
    assert await email_notifications.send_phase_complete_email(target_phase=4, **kwargs)
    assert not await email_notifications.send_phase_complete_email(target_phase=4, **kwargs)
    assert await email_notifications.send_phase_complete_email(target_phase=5, **kwargs)
    assert len(deliveries) == 2


async def test_receipt_email_carries_the_order_facts(deliveries):
    ok = await email_notifications.send_purchase_receipt_email(
        to="buyer@example.test",
        order={
            "id": "order-42",
            "order_type": "pack",
            "amount_usd": 24.99,
            "credits_granted": 250.0,
            "metadata": {"description": "Blaze credit pack"},
        },
    )
    assert ok is True
    assert len(deliveries) == 1
    message = deliveries[0]
    assert message["subject"] == "Receipt: Blaze credit pack"
    assert "$24.99 USD" in message["text"]
    assert "250" in message["text"]
    assert "order-42" in message["text"]


async def test_receipt_email_dedups_by_order_id(deliveries):
    order = {
        "id": "order-42",
        "order_type": "pack",
        "amount_usd": 24.99,
        "credits": 250.0,
        "metadata": {},
    }
    assert await email_notifications.send_purchase_receipt_email(
        to="buyer@example.test", order=order
    )
    assert not await email_notifications.send_purchase_receipt_email(
        to="buyer@example.test", order=order
    )
    assert len(deliveries) == 1


async def test_lost_cross_process_claim_suppresses_the_send(deliveries, monkeypatch):
    async def _lost(kind, reference):
        return False

    monkeypatch.setattr(email_notifications, "_claim_cross_process", _lost)
    ok = await email_notifications.send_phase_complete_email(
        to="owner@example.test",
        project_id="proj_1",
        project_name="Balloon Kitten",
        target_phase=5,
        completion_message="Story Atom frame images completed",
    )
    assert ok is False
    assert deliveries == []


async def test_failed_delivery_releases_the_claim_and_allows_retry(monkeypatch):
    """A lost send must not consume either dedup layer — the retry is the
    only path to the user actually getting the email."""
    monkeypatch.setenv("RESEND_API_KEY", "re_test_key")
    outcomes = [False, True]
    delivered: list[str] = []
    released: list[tuple[str, str]] = []

    async def _flaky_deliver(*, to, subject, html, text):
        ok = outcomes.pop(0)
        if ok:
            delivered.append(subject)
        return ok

    async def _release(kind, reference):
        released.append((kind, reference))

    monkeypatch.setattr(email_notifications, "_deliver", _flaky_deliver)
    monkeypatch.setattr(email_notifications, "_release_cross_process", _release)

    kwargs = dict(
        to="owner@example.test",
        project_id="proj_1",
        project_name="Balloon Kitten",
        target_phase=5,
        completion_message="Story Atom frame images completed",
    )
    assert await email_notifications.send_phase_complete_email(**kwargs) is False
    assert released == [("phase_complete", "owner@example.test:proj_1:5")]
    # The failure did not consume the in-process window: the retry sends.
    assert await email_notifications.send_phase_complete_email(**kwargs) is True
    assert len(delivered) == 1
    # And the delivered send DID record: a third attempt dedups.
    assert await email_notifications.send_phase_complete_email(**kwargs) is False
    assert len(delivered) == 1


async def test_record_send_cap_holds_even_when_all_entries_are_fresh(monkeypatch):
    monkeypatch.setattr(email_notifications, "_MAX_DEDUP_ENTRIES", 10)
    for index in range(25):
        email_notifications._record_send(f"key:{index}")
    assert len(email_notifications._recent_sends) <= 10
    # The newest key is always retained.
    assert "key:24" in email_notifications._recent_sends


async def test_deliver_posts_to_resend_and_fails_open(monkeypatch):
    monkeypatch.setenv("RESEND_API_KEY", "re_test_key")
    requests: list[dict] = []

    class FakeResponse:
        def __init__(self, status_code: int) -> None:
            self.status_code = status_code
            self.text = "boom" if status_code >= 400 else "ok"

    class FakeAsyncClient:
        status_code = 200

        def __init__(self, *args, **kwargs) -> None:
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return False

        async def post(self, url, *, json, headers):
            requests.append({"url": url, "json": json, "headers": headers})
            return FakeResponse(FakeAsyncClient.status_code)

    monkeypatch.setattr(email_notifications.httpx, "AsyncClient", FakeAsyncClient)

    ok = await email_notifications._deliver(
        to="owner@example.test", subject="Hi", html="<p>Hi</p>", text="Hi"
    )
    assert ok is True
    assert requests[0]["url"] == email_notifications.RESEND_ENDPOINT
    assert requests[0]["json"]["to"] == ["owner@example.test"]
    assert requests[0]["json"]["from"] == "Morpheus Wire <io@morpheuswire.io>"
    assert requests[0]["headers"]["Authorization"] == "Bearer re_test_key"

    FakeAsyncClient.status_code = 500
    ok = await email_notifications._deliver(
        to="owner@example.test", subject="Hi", html="<p>Hi</p>", text="Hi"
    )
    assert ok is False  # non-2xx swallowed, never raised


async def test_resolve_user_email_requires_full_config(monkeypatch):
    monkeypatch.delenv("SUPABASE_URL", raising=False)
    monkeypatch.delenv("SUPABASE_SERVICE_ROLE_KEY", raising=False)
    assert await email_notifications.resolve_user_email("user-1") is None
