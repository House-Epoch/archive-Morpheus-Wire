import asyncio
from types import SimpleNamespace

import pytest

from pipeline.storyatom import deferred_response_salvage as salvage


def test_gate_allows_when_response_already_durable():
    rows = [{"state": "response_received", "provider_request_id": "abc", "response_reference": {"artifact_id": "x"}}]
    assert salvage.salvage_gate_for_timeout_retry(rows) == "allow"
    rows = [{"state": "accepted", "provider_request_id": "abc", "response_reference": {"artifact_id": "x"}}]
    assert salvage.salvage_gate_for_timeout_retry(rows) == "allow"


def test_gate_salvages_retrieval_started_with_request_id():
    rows = [{
        "state": "retrieval_started",
        "provider_request_id": "0c21b532-8a5f-9757-b1ab-9ace19a004fa",
        "response_reference": None,
        "capability": {"retrieval": "single_use", "protocol": "xai.deferred_chat/v1"},
    }]
    assert salvage.salvage_gate_for_timeout_retry(rows) == "salvage"


def test_gate_blocks_submission_started_without_replay():
    rows = [{"state": "submission_started", "provider_request_id": None, "response_reference": None}]
    assert salvage.salvage_gate_for_timeout_retry(rows) == "block"


def test_gate_blocks_acknowledged_without_request_id():
    rows = [{
        "state": "retrieval_started",
        "provider_request_id": "",
        "response_reference": None,
        "capability": {"retrieval": "single_use"},
    }]
    assert salvage.salvage_gate_for_timeout_retry(rows) == "block"


@pytest.mark.asyncio
async def test_salvage_project_success_enables_retry(monkeypatch):
    row = {
        "id": "attempt",
        "state": "retrieval_started",
        "version": 1,
        "provider_request_id": "req-1",
        "response_reference": None,
        "identity": {"attempt_id": "attempt"},
        "capability": {"retrieval": "single_use"},
    }
    async def select_rows(table, filters=None):
        assert table == "morpheuswire_semantic_submissions"
        return [row]

    persistence = SimpleNamespace(select_rows=select_rows)

    async def fake_fetch(**kwargs):
        assert kwargs["request_id"] == "req-1"
        return 200, b'{"id":"req-1","choices":[]}'

    async def fake_journal(**kwargs):
        assert kwargs["body"].startswith(b"{")
        row["state"] = "response_received"
        return row

    monkeypatch.setattr(salvage, "fetch_deferred_completion", fake_fetch)
    monkeypatch.setattr(salvage, "journal_response_received", fake_journal)
    assert await salvage.salvage_project_deferred_timeouts(
        persistence=persistence, project_id="p", owner_user_id="u", job_key="atom_outline", api_key="k",
        assets=object(),
    )


@pytest.mark.asyncio
async def test_salvage_http_404_blocks_retry(monkeypatch):
    row = {
        "id": "attempt",
        "state": "retrieval_started",
        "provider_request_id": "req-1",
        "response_reference": None,
        "capability": {"retrieval": "single_use"},
    }

    async def select_rows(table, filters=None):
        return [row]

    persistence = SimpleNamespace(select_rows=select_rows)

    async def fake_fetch(**kwargs):
        return 404, b'{"error":"gone"}'

    monkeypatch.setattr(salvage, "fetch_deferred_completion", fake_fetch)

    async def boom(**kwargs):
        raise AssertionError("must not journal on 404")

    monkeypatch.setattr(salvage, "journal_response_received", boom)
    assert await salvage.salvage_project_deferred_timeouts(
        persistence=persistence, project_id="p", owner_user_id="u", job_key="atom_outline", api_key="k",
        assets=object(),
    ) is False


@pytest.mark.asyncio
async def test_fetch_never_posts():
    methods = []

    class FakeClient:
        async def get(self, url, headers=None):
            methods.append(("GET", url))
            return SimpleNamespace(status_code=200, content=b"{}")

        async def aclose(self):
            return None

        async def post(self, *a, **k):
            raise AssertionError("POST forbidden")

    status, body = await salvage.fetch_deferred_completion(
        request_id="abc", api_key="k", client=FakeClient()
    )
    assert status == 200 and body == b"{}"
    assert methods == [("GET", "https://api.x.ai/v1/chat/deferred-completion/abc")]
