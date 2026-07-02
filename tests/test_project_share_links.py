"""Tests for project observer share links.

Covers the pure helpers (token mint/hash, request extraction, expiry), the
owner management + public resolution routes, and — the security-sensitive
surface — the runtime proxy's observer enforcement (share token grants
GET-only access, never claims write leases, and forwards the owner identity).
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi import FastAPI, Request
from fastapi.responses import Response
from fastapi.testclient import TestClient

from web import project_share_links as psl
from web.proxy import RuntimeProxyContext, register_runtime_proxy_routes
from web.routes import gateway_share_links as gsl


# ---------------------------------------------------------------------------
# Pure helpers
# ---------------------------------------------------------------------------


def test_token_has_prefix_and_hash_is_sha256() -> None:
    token = psl.new_share_token()
    assert token.startswith("mwview_")
    digest = psl.hash_share_token(token)
    assert len(digest) == 64
    assert digest == psl.hash_share_token(token)
    assert digest != psl.hash_share_token(psl.new_share_token())


def test_observer_method_allowed_is_read_only() -> None:
    for method in ("GET", "get", "HEAD", "OPTIONS"):
        assert psl.observer_method_allowed(method)
    for method in ("POST", "PUT", "PATCH", "DELETE", ""):
        assert not psl.observer_method_allowed(method)


def test_share_link_expiry_parsing() -> None:
    now = datetime(2026, 7, 2, 12, 0, tzinfo=timezone.utc)
    assert not psl.share_link_is_expired({"expires_at": None}, now=now)
    assert not psl.share_link_is_expired({"expires_at": ""}, now=now)
    assert not psl.share_link_is_expired({"expires_at": "not-a-date"}, now=now)
    future = (now + timedelta(days=1)).isoformat()
    past = (now - timedelta(days=1)).isoformat()
    assert not psl.share_link_is_expired({"expires_at": future}, now=now)
    assert psl.share_link_is_expired({"expires_at": past}, now=now)
    # Z-suffixed timestamps (Postgrest) parse too.
    assert psl.share_link_is_expired({"expires_at": "2026-07-01T00:00:00Z"}, now=now)
    assert psl.share_link_is_usable({"status": "active", "expires_at": future}, now=now)
    assert not psl.share_link_is_usable({"status": "revoked", "expires_at": future}, now=now)
    assert not psl.share_link_is_usable({"status": "active", "expires_at": past}, now=now)


def test_share_link_public_payload_never_includes_token_hash() -> None:
    payload = psl.share_link_public_payload(
        {
            "id": "l1",
            "project_id": "p1",
            "token_hash": "deadbeef",
            "status": "active",
            "view_count": 3,
        }
    )
    assert "token_hash" not in payload
    assert payload["id"] == "l1"
    assert payload["viewCount"] == 3


# ---------------------------------------------------------------------------
# Fake persistence + deps
# ---------------------------------------------------------------------------


class FakeShareTable:
    """Minimal in-memory stand-in for the Postgrest share-links table."""

    def __init__(self) -> None:
        self.rows: list[dict[str, Any]] = []

    @staticmethod
    def _matches(row: dict[str, Any], params: dict[str, str]) -> bool:
        for key, value in params.items():
            if key in {"select", "order", "limit"}:
                continue
            expected = value.split("eq.", 1)[1]
            if str(row.get(key)) != expected:
                return False
        return True

    async def select(
        self, table: str, params: dict[str, str], *, cache_ttl: float = 0
    ) -> list[dict[str, Any]]:
        assert table == psl.SHARE_LINKS_TABLE
        out = [dict(row) for row in self.rows if self._matches(row, params)]
        if "limit" in params:
            out = out[: int(params["limit"])]
        return out

    async def write(
        self,
        method: str,
        table: str,
        *,
        body: dict[str, Any] | None = None,
        params: dict[str, str] | None = None,
        prefer: str = "return=representation",
    ) -> list[dict[str, Any]]:
        assert table == psl.SHARE_LINKS_TABLE
        if method == "POST":
            row = {
                "id": f"link-{len(self.rows) + 1}",
                "view_count": 0,
                "last_viewed_at": None,
                "expires_at": None,
                "revoked_at": None,
                "created_at": "2026-07-02T10:00:00Z",
                **(body or {}),
            }
            self.rows.append(row)
            return [dict(row)]
        if method == "PATCH":
            updated = []
            for row in self.rows:
                if self._matches(row, params or {}):
                    row.update(body or {})
                    updated.append(dict(row))
            return updated
        raise AssertionError(f"unexpected write method {method}")


def make_deps(
    table: FakeShareTable,
    *,
    project_rows: dict[tuple[str, str], dict[str, Any]] | None = None,
    ready_calls: list[tuple[str, str]] | None = None,
    authed_user: dict[str, Any] | None = None,
) -> gsl.GatewayShareLinkDependencies:
    projects = project_rows if project_rows is not None else {
        ("owner-1", "proj-1"): {
            "id": "proj-1",
            "name": "Test Film",
            "status": "complete",
            "progress": 100,
            "created_at": "2026-06-01T00:00:00Z",
            "updated_at": "2026-06-20T00:00:00Z",
        }
    }

    async def require_authenticated_user(_request: Request) -> dict[str, Any]:
        if authed_user is None:
            raise AssertionError("route should not authenticate")
        return authed_user

    async def resolve_authorized_project_dir(owner_user_id: str, project_id: str) -> Path:
        if (owner_user_id, project_id) not in projects:
            from fastapi import HTTPException

            raise HTTPException(status_code=404, detail="Project not found.")
        return Path("/tmp") / owner_user_id / project_id

    async def fetch_user_project_row(owner_user_id: str, project_id: str) -> dict[str, Any] | None:
        return projects.get((owner_user_id, project_id))

    def project_summary_from_row(row: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": row.get("id"),
            "name": row.get("name"),
            "description": "",
            "status": row.get("status"),
            "progress": row.get("progress"),
            "createdAt": row.get("created_at"),
            "updatedAt": row.get("updated_at"),
            "creativityLevel": "balanced",
            "generationMode": "assisted",
            "coverImageUrl": "https://example.com/should-not-leak.png",
            "coverSummary": None,
        }

    async def ensure_project_workspace_ready(
        project_id: str, project_dir: Path, owner_user_id: str
    ) -> None:
        if ready_calls is not None:
            ready_calls.append((project_id, owner_user_id))

    return gsl.GatewayShareLinkDependencies(
        require_authenticated_user=require_authenticated_user,
        resolve_authorized_project_dir=resolve_authorized_project_dir,
        fetch_user_project_row=fetch_user_project_row,
        project_summary_from_row=project_summary_from_row,
        ensure_project_workspace_ready=ensure_project_workspace_ready,
        supabase_rest_select=table.select,
        supabase_rest_write=table.write,
        now_utc=lambda: datetime.now(timezone.utc),
        gateway_log=lambda *args, **kwargs: None,
    )


def seed_link(
    table: FakeShareTable,
    token: str,
    *,
    project_id: str = "proj-1",
    owner_user_id: str = "owner-1",
    status: str = "active",
    expires_at: str | None = None,
) -> dict[str, Any]:
    row = {
        "id": f"link-{len(table.rows) + 1}",
        "project_id": project_id,
        "owner_user_id": owner_user_id,
        "token_hash": psl.hash_share_token(token),
        "status": status,
        "view_count": 0,
        "last_viewed_at": None,
        "expires_at": expires_at,
        "revoked_at": None,
        "created_at": "2026-07-02T10:00:00Z",
    }
    table.rows.append(row)
    return row


@pytest.fixture(autouse=True)
def _clear_rate_limit() -> None:
    gsl._rate_log.clear()


def make_client(deps: gsl.GatewayShareLinkDependencies) -> TestClient:
    app = FastAPI()
    gsl.register_gateway_share_link_routes(app, lambda: deps)
    return TestClient(app)


# ---------------------------------------------------------------------------
# resolve_share_access — the credential resolver used by the proxies
# ---------------------------------------------------------------------------


def _get_request(headers: dict[str, str] | None = None, query: str = "") -> Request:
    scope = {
        "type": "http",
        "method": "GET",
        "path": "/",
        "query_string": query.encode(),
        "headers": [(k.lower().encode(), v.encode()) for k, v in (headers or {}).items()],
    }
    return Request(scope)


@pytest.mark.asyncio
async def test_resolve_share_access_returns_none_without_token() -> None:
    deps = make_deps(FakeShareTable())
    assert await gsl.resolve_share_access(_get_request(), "proj-1", deps=deps) is None


@pytest.mark.asyncio
async def test_resolve_share_access_valid_token_header_and_query() -> None:
    table = FakeShareTable()
    seed_link(table, "mwview_tok")
    deps = make_deps(table)

    for request in (
        _get_request(headers={"X-Share-Token": "mwview_tok"}),
        _get_request(query="share_token=mwview_tok"),
    ):
        access = await gsl.resolve_share_access(request, "proj-1", deps=deps)
        assert access is not None
        assert access.owner_user_id == "owner-1"
        assert access.project_id == "proj-1"


@pytest.mark.asyncio
async def test_resolve_share_access_rejects_bad_tokens() -> None:
    from fastapi import HTTPException

    table = FakeShareTable()
    seed_link(table, "mwview_revoked", status="revoked")
    seed_link(table, "mwview_expired", expires_at="2026-01-01T00:00:00Z")
    seed_link(table, "mwview_other", project_id="proj-2")
    deps = make_deps(table)

    with pytest.raises(HTTPException) as excinfo:
        await gsl.resolve_share_access(
            _get_request(headers={"X-Share-Token": "mwview_unknown"}), "proj-1", deps=deps
        )
    assert excinfo.value.status_code == 401

    with pytest.raises(HTTPException) as excinfo:
        await gsl.resolve_share_access(
            _get_request(headers={"X-Share-Token": "mwview_revoked"}), "proj-1", deps=deps
        )
    assert excinfo.value.status_code == 410

    with pytest.raises(HTTPException) as excinfo:
        await gsl.resolve_share_access(
            _get_request(headers={"X-Share-Token": "mwview_expired"}), "proj-1", deps=deps
        )
    assert excinfo.value.status_code == 410

    # Token valid for a different project must not authorize this one.
    with pytest.raises(HTTPException) as excinfo:
        await gsl.resolve_share_access(
            _get_request(headers={"X-Share-Token": "mwview_other"}), "proj-1", deps=deps
        )
    assert excinfo.value.status_code == 404


# ---------------------------------------------------------------------------
# Owner management routes
# ---------------------------------------------------------------------------


def test_create_share_link_returns_token_once_and_list_never_does() -> None:
    table = FakeShareTable()
    deps = make_deps(table, authed_user={"id": "owner-1", "email": "o@example.com"})
    client = make_client(deps)

    created = client.post("/bridge/projects/proj-1/share-links", json={})
    assert created.status_code == 200
    payload = created.json()
    assert payload["token"].startswith("mwview_")
    assert f"/?share={payload['token']}" in payload["url"]
    assert payload["status"] == "active"
    # Only the hash is persisted.
    assert table.rows[0]["token_hash"] == psl.hash_share_token(payload["token"])

    listed = client.get("/bridge/projects/proj-1/share-links")
    assert listed.status_code == 200
    items = listed.json()["items"]
    assert len(items) == 1
    assert "token" not in items[0]
    assert "token_hash" not in items[0]


def test_create_share_link_requires_project_ownership() -> None:
    table = FakeShareTable()
    deps = make_deps(table, authed_user={"id": "intruder", "email": "x@example.com"})
    client = make_client(deps)
    response = client.post("/bridge/projects/proj-1/share-links", json={})
    assert response.status_code == 404
    assert table.rows == []


def test_revoke_share_link_flips_status_and_scopes_to_owner() -> None:
    table = FakeShareTable()
    row = seed_link(table, "mwview_tok")
    deps = make_deps(table, authed_user={"id": "owner-1", "email": "o@example.com"})
    client = make_client(deps)

    response = client.delete(f"/bridge/projects/proj-1/share-links/{row['id']}")
    assert response.status_code == 200
    assert response.json()["status"] == "revoked"
    assert table.rows[0]["status"] == "revoked"

    missing = client.delete("/bridge/projects/proj-1/share-links/link-nope")
    assert missing.status_code == 404


# ---------------------------------------------------------------------------
# Public resolution routes
# ---------------------------------------------------------------------------


def test_fetch_shared_project_states() -> None:
    table = FakeShareTable()
    seed_link(table, "mwview_ok")
    seed_link(table, "mwview_gone", status="revoked")
    deps = make_deps(table)
    client = make_client(deps)

    assert client.get("/share/projects/mwview_unknown").status_code == 404
    assert client.get("/share/projects/mwview_gone").status_code == 410

    response = client.get("/share/projects/mwview_ok")
    assert response.status_code == 200
    payload = response.json()
    assert payload["projectId"] == "proj-1"
    assert payload["project"]["name"] == "Test Film"
    # Cover URLs resolve through owner-authenticated routes — never handed to
    # anonymous observers.
    assert "coverImageUrl" not in payload["project"]


def test_select_shared_project_boots_runtime_and_counts_view() -> None:
    table = FakeShareTable()
    seed_link(table, "mwview_ok")
    ready_calls: list[tuple[str, str]] = []
    deps = make_deps(table, ready_calls=ready_calls)
    client = make_client(deps)

    response = client.post("/share/projects/mwview_ok/select")
    assert response.status_code == 200
    payload = response.json()
    assert payload["projectId"] == "proj-1"
    assert payload["apiBaseUrl"] == "/runtime/proj-1"
    assert ready_calls == [("proj-1", "owner-1")]
    assert table.rows[0]["view_count"] == 1
    assert table.rows[0]["last_viewed_at"] is not None


def test_public_routes_rate_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MORPHEUSWIRE_SHARE_RPM", "3")
    table = FakeShareTable()
    seed_link(table, "mwview_ok")
    deps = make_deps(table)
    client = make_client(deps)

    for _ in range(3):
        assert client.get("/share/projects/mwview_ok").status_code == 200
    assert client.get("/share/projects/mwview_ok").status_code == 429


# ---------------------------------------------------------------------------
# Runtime proxy observer enforcement
# ---------------------------------------------------------------------------


class _FakeHttpClient:
    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []

    async def request(self, method: str, url: str, **kwargs: Any) -> httpx.Response:
        self.calls.append({"method": method, "url": url, **kwargs})
        return httpx.Response(200, content=b"ok", headers={"content-type": "text/plain"})


def _observer_proxy_app(tmp_path: Path) -> tuple[TestClient, _FakeHttpClient, list[Any]]:
    table = FakeShareTable()
    seed_link(table, "mwview_ok")
    share_deps = make_deps(table)
    fake_client = _FakeHttpClient()
    lease_calls: list[Any] = []

    async def require_authenticated_user(_request: Request) -> dict[str, str]:
        from fastapi import HTTPException

        raise HTTPException(status_code=401, detail="Authentication required.")

    async def resolve_authorized_project_dir(owner_user_id: str, project_id: str) -> Path:
        assert owner_user_id == "owner-1"
        assert project_id == "proj-1"
        return tmp_path

    async def ensure_runtime_backend(project_id: str, project_dir: Path, **kwargs: Any) -> int:
        return 4321

    async def resolve_share_access(request: Request, project_id: str) -> Any:
        return await gsl.resolve_share_access(request, project_id, deps=share_deps)

    def upsert_write_lease(*args: Any, **kwargs: Any) -> None:
        lease_calls.append((args, kwargs))
        return None

    context = RuntimeProxyContext(
        require_authenticated_user=require_authenticated_user,
        session_id_from_request=lambda request: "",
        implicit_session_id=lambda user_id: f"implicit-{user_id}",
        resolve_authorized_project_dir=resolve_authorized_project_dir,
        ensure_runtime_backend=ensure_runtime_backend,
        get_http_client=lambda: fake_client,  # type: ignore[return-value]
        current_correlation_id=lambda: "cid-1",
        runtime_workspace_request=lambda project_id, path, method: True,
        runtime_mutation_request=lambda method: method.upper() not in {"GET", "HEAD", "OPTIONS"},
        upsert_write_lease=upsert_write_lease,
        writer_lease_conflict_response=lambda *args: Response(status_code=423),
        write_lease_headers=lambda *args: {"x-writer-lease": "owner"},
        gateway_log=lambda *args, **kwargs: None,
        hop_by_hop_headers={"connection", "keep-alive", "transfer-encoding"},
        resolve_share_access=resolve_share_access,
    )

    app = FastAPI()
    register_runtime_proxy_routes(app, lambda: context)
    return TestClient(app), fake_client, lease_calls


def test_observer_share_token_grants_read_only_proxy_access(tmp_path: Path) -> None:
    client, fake_client, lease_calls = _observer_proxy_app(tmp_path)

    response = client.get(
        "/runtime/proj-1/api/projects/proj-1/workspace",
        headers={"X-Share-Token": "mwview_ok"},
    )
    assert response.status_code == 200
    # Owner identity forwarded, observer marker stamped, no lease claimed and
    # no lease headers on the response.
    forwarded = fake_client.calls[0]["headers"]
    assert forwarded["X-Morpheuswire-User-Id"] == "owner-1"
    assert forwarded["X-Morpheuswire-Observer"] == "1"
    assert lease_calls == []
    assert "x-writer-lease" not in response.headers


def test_observer_share_token_cannot_spoof_observer_header_off(tmp_path: Path) -> None:
    client, fake_client, _ = _observer_proxy_app(tmp_path)
    client.get(
        "/runtime/proj-1/api/projects/proj-1/workspace",
        headers={"X-Share-Token": "mwview_ok", "X-Morpheuswire-User-Id": "attacker"},
    )
    forwarded = fake_client.calls[0]["headers"]
    assert forwarded["X-Morpheuswire-User-Id"] == "owner-1"


def test_observer_share_token_rejects_mutations(tmp_path: Path) -> None:
    client, fake_client, lease_calls = _observer_proxy_app(tmp_path)

    response = client.post(
        "/runtime/proj-1/api/projects/proj-1/frames/f1/regenerate",
        headers={"X-Share-Token": "mwview_ok"},
    )
    assert response.status_code == 403
    assert fake_client.calls == []
    assert lease_calls == []


def test_proxy_without_token_still_requires_bearer(tmp_path: Path) -> None:
    client, _, _ = _observer_proxy_app(tmp_path)
    response = client.get("/runtime/proj-1/api/projects/proj-1/workspace")
    assert response.status_code == 401
