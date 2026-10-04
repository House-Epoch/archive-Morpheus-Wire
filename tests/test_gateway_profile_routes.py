from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock

import httpx
import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from web.routes import gateway_profile as profiles


def _client(monkeypatch, *, rows: Any = None, error: Exception | None = None):
    reads = AsyncMock(return_value=[] if rows is None else rows, side_effect=error)
    writes = AsyncMock(return_value=[])
    monkeypatch.setattr(profiles, "_pgrest_service_get", reads)
    monkeypatch.setattr(profiles, "_pgrest_write", writes)
    deps = profiles.GatewayProfileDependencies(
        fetch_supabase_user=AsyncMock(return_value={"id": "owner-a"}),
        bearer_token_from_request=lambda request: request.headers.get("authorization"),
        gateway_log=lambda *args, **kwargs: None,
    )
    app = FastAPI()
    profiles.register_gateway_profile_routes(app, lambda: deps)
    return TestClient(app), reads, writes


def test_missing_profile_defaults_are_a_read_without_side_effects(monkeypatch):
    client, reads, writes = _client(monkeypatch)

    response = client.get("/api/profile", headers={"authorization": "Bearer token"})

    assert response.status_code == 200
    assert response.json()["profile"]["user_id"] == "owner-a"
    assert response.json()["profile"]["display_name"] == ""
    assert response.json()["profile"]["phase_complete_email_opt_in"] is True
    assert reads.call_args.kwargs["params"]["user_id"] == "eq.owner-a"
    writes.assert_not_awaited()


@pytest.mark.parametrize("error", [
    HTTPException(status_code=404, detail="missing table"),
    HTTPException(status_code=403, detail="denied"),
    httpx.ReadTimeout("unavailable"),
    ValueError("invalid JSON"),
])
def test_failed_profile_read_is_unavailable_and_cannot_be_saved_as_missing(monkeypatch, error):
    client, _, writes = _client(monkeypatch, error=error)

    for method, kwargs in (("GET", {}), ("PATCH", {"json": {"display_name": "Replacement"}})):
        response = client.request(method, "/api/profile", headers={"authorization": "Bearer token"}, **kwargs)
        assert response.status_code == 503
        assert response.json() == {"detail": "profile_unavailable"}
    writes.assert_not_awaited()


@pytest.mark.parametrize("rows", [{"error": "bad shape"}, [None], [{"user_id": "other-owner"}]])
def test_malformed_or_wrong_owner_profile_is_never_presented_as_empty(monkeypatch, rows):
    client, _, writes = _client(monkeypatch, rows=rows)

    response = client.get("/api/profile", headers={"authorization": "Bearer token"})

    assert response.status_code == 503
    writes.assert_not_awaited()


def test_saved_profile_round_trip_uses_the_verified_owner(monkeypatch):
    client, reads, writes = _client(monkeypatch, rows=[{"user_id": "owner-a", "display_name": "Before"}])
    writes.return_value = [{"user_id": "owner-a", "display_name": "After"}]

    response = client.patch("/api/profile", headers={"authorization": "Bearer token"},
                            json={"user_id": "other-owner", "display_name": "After"})

    assert response.status_code == 200
    assert response.json()["profile"]["display_name"] == "After"
    assert response.json()["profile"]["user_id"] == "owner-a"
    assert writes.call_args.args == ("PATCH", "user_profiles")
    assert writes.call_args.kwargs["params"] == {"user_id": "eq.owner-a"}
    assert writes.call_args.kwargs["body"] == {"display_name": "After"}


def test_save_never_claims_success_without_a_persisted_row(monkeypatch):
    client, _, writes = _client(monkeypatch)

    response = client.patch("/api/profile", headers={"authorization": "Bearer token"},
                            json={"display_name": "After"})

    assert response.status_code == 503
    assert response.json() == {"detail": "profile_update_unconfirmed"}
    assert writes.call_args.kwargs["body"] == {"user_id": "owner-a", "display_name": "After"}


@pytest.mark.parametrize("rows", [None, {}, [None], [{"user_id": "other-owner", "display_name": "After"}]])
def test_save_rejects_malformed_or_wrong_owner_write_confirmation(monkeypatch, rows):
    client, _, writes = _client(monkeypatch, rows=[{"user_id": "owner-a", "display_name": "Before"}])
    writes.return_value = rows

    response = client.patch("/api/profile", headers={"authorization": "Bearer token"},
                            json={"display_name": "After"})

    assert response.status_code == 503
    assert response.json() == {"detail": "profile_update_unconfirmed"}


def test_save_rejects_unchanged_persisted_fields_after_empty_write(monkeypatch):
    client, _, _ = _client(monkeypatch, rows=[{"user_id": "owner-a", "display_name": "Before"}])

    response = client.patch("/api/profile", headers={"authorization": "Bearer token"},
                            json={"display_name": "After"})

    assert response.status_code == 503
    assert response.json() == {"detail": "profile_update_unconfirmed"}


def test_avatar_delete_cannot_confirm_an_unchanged_stored_url(monkeypatch):
    old_profile = {"user_id": "owner-a", "avatar_url": "https://example.test/old-avatar.png"}
    client, _, _ = _client(monkeypatch, rows=[old_profile])
    monkeypatch.setattr(profiles._StorageSettings, "from_env", lambda: None)

    response = client.delete("/api/profile/avatar", headers={"authorization": "Bearer token"})

    assert response.status_code == 503
    assert response.json() == {"detail": "profile_update_unconfirmed"}
