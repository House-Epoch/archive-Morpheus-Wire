from __future__ import annotations

import asyncio
import json
from pathlib import Path

from web import admin_console_api
from web.admin_console import api, auth, content, infra, members, news_more, news_posts, ops, postgrest, projects, state, trials


def test_admin_console_api_uses_admin_console_router() -> None:
    assert admin_console_api.router is api.router
    assert admin_console_api.admin_router is api.admin_router


def test_admin_console_api_reexports_admin_console_helpers() -> None:
    assert admin_console_api._fetch_viewer is auth._fetch_viewer
    assert admin_console_api._require_admin_viewer is auth._require_admin_viewer
    assert admin_console_api._assert_member_grant_write_allowed is auth._assert_member_grant_write_allowed
    assert admin_console_api._pgrest_write is postgrest._pgrest_write
    assert admin_console_api._pgrest_service_get is postgrest._pgrest_service_get
    assert admin_console_api._ensure_team_member is postgrest._ensure_team_member
    assert admin_console_api._plain_text is content._plain_text
    assert admin_console_api._serialize_news_more_post is content._serialize_news_more_post
    assert admin_console_api._VALID_GRANT_ROLES is state._VALID_GRANT_ROLES
    assert admin_console_api._snapshot_cache is state._snapshot_cache


def test_admin_console_content_sanitizes_executable_html() -> None:
    sanitized = content._sanitize_embedded_html(
        '<section onclick="boom()"><script>alert(1)</script><a href="javascript:bad">Read</a></section>'
    )

    assert "<script" not in sanitized.lower()
    assert "onclick" not in sanitized.lower()
    assert "javascript:" not in sanitized.lower()


def test_admin_console_import_registers_packaged_news_post_routes() -> None:
    routes = {
        (route.path, frozenset(route.methods or set()))
        for route in admin_console_api.router.routes
        if getattr(route, "path", "").startswith("/api/team/{team_id}/news-posts")
    }

    assert news_posts.list_news_posts is not None
    assert ("/api/team/{team_id}/news-posts", frozenset({"GET"})) in routes
    assert ("/api/team/{team_id}/news-posts", frozenset({"POST"})) in routes
    assert ("/api/team/{team_id}/news-posts/{post_id}", frozenset({"PATCH"})) in routes
    assert ("/api/team/{team_id}/news-posts/{post_id}", frozenset({"DELETE"})) in routes


def test_admin_console_import_registers_packaged_news_more_routes() -> None:
    routes = {
        (route.path, frozenset(route.methods or set()))
        for route in admin_console_api.router.routes
        if getattr(route, "path", "").startswith("/api/team/{team_id}/news-more-posts")
    }

    assert news_more.list_news_more_posts is not None
    assert ("/api/team/{team_id}/news-more-posts", frozenset({"GET"})) in routes
    assert ("/api/team/{team_id}/news-more-posts", frozenset({"POST"})) in routes


def test_pipeline_report_download_resolves_owner_scoped_local_pdf(monkeypatch, tmp_path: Path) -> None:
    project_dir = tmp_path / "owner-1" / "project-1"
    report_path = project_dir / "reports" / "phase_translation.pdf"
    report_path.parent.mkdir(parents=True)
    report_path.write_bytes(b"%PDF-1.4\n")

    async def fake_require_admin_viewer(_request):
        return {"token": "viewer-token", "user_id": "admin-1"}

    async def fake_ensure_team_member(_team_id, _token):
        return {"id": "team-1"}

    async def fake_pgrest_get(path, *, token, params=None, accept="application/json"):
        assert path == "morpheuswire_pipeline_reports"
        assert token == "viewer-token"
        assert accept == "application/json"
        return [{
            "project_id": "project-1",
            "report_path": "reports/phase_translation.pdf",
            "report_kind": "phase_translation_audit",
            "storage_bucket": None,
            "storage_object_path": None,
            "pdf_size_bytes": None,
        }]

    async def fake_pgrest_service_get(path, *, params=None):
        if path == "user_projects":
            return [{"id": "project-1", "owner_user_id": "owner-1", "storage_prefix": "owner-1/project-1"}]
        return []

    async def fake_storage_download(**_kwargs):
        return None

    monkeypatch.setenv("MORPHEUSWIRE_PROJECTS_ROOT", str(tmp_path))
    monkeypatch.setattr(admin_console_api, "_require_admin_viewer", fake_require_admin_viewer)
    monkeypatch.setattr(admin_console_api, "_ensure_team_member", fake_ensure_team_member)
    monkeypatch.setattr(admin_console_api, "_pgrest_get", fake_pgrest_get)
    monkeypatch.setattr(admin_console_api, "_pgrest_service_get", fake_pgrest_service_get)
    monkeypatch.setattr(admin_console_api, "_download_pipeline_report_storage_pdf", fake_storage_download)

    response = asyncio.run(admin_console_api.download_pipeline_report("team-1", "report-1", object()))

    assert str(response.path) == str(report_path)


def test_pipeline_report_download_resolves_owner_scoped_validation_json(monkeypatch, tmp_path: Path) -> None:
    project_dir = tmp_path / "owner-1" / "project-1"
    report_path = project_dir / "reports" / "phase_3_validation_job-a.json"
    report_path.parent.mkdir(parents=True)
    report_path.write_text('{"overall_status":"pass"}', encoding="utf-8")

    async def fake_require_admin_viewer(_request):
        return {"token": "viewer-token", "user_id": "admin-1"}

    async def fake_ensure_team_member(_team_id, _token):
        return {"id": "team-1"}

    async def fake_pgrest_get(path, *, token, params=None, accept="application/json"):
        assert path == "morpheuswire_pipeline_reports"
        assert token == "viewer-token"
        assert accept == "application/json"
        return [{
            "project_id": "project-1",
            "report_path": "reports/phase_3_validation_job-a.json",
            "report_kind": "phase_boundary_validation",
            "storage_bucket": None,
            "storage_object_path": None,
            "pdf_size_bytes": None,
        }]

    async def fake_pgrest_service_get(path, *, params=None):
        if path == "user_projects":
            return [{"id": "project-1", "owner_user_id": "owner-1", "storage_prefix": "owner-1/project-1"}]
        return []

    monkeypatch.setenv("MORPHEUSWIRE_PROJECTS_ROOT", str(tmp_path))
    monkeypatch.setattr(admin_console_api, "_require_admin_viewer", fake_require_admin_viewer)
    monkeypatch.setattr(admin_console_api, "_ensure_team_member", fake_ensure_team_member)
    monkeypatch.setattr(admin_console_api, "_pgrest_get", fake_pgrest_get)
    monkeypatch.setattr(admin_console_api, "_pgrest_service_get", fake_pgrest_service_get)

    response = asyncio.run(admin_console_api.download_pipeline_report("team-1", "report-1", object()))

    assert str(response.path) == str(report_path)
    assert response.media_type == "application/json"


def test_admin_console_import_registers_packaged_member_routes() -> None:
    routes = {
        (route.path, frozenset(route.methods or set()))
        for route in admin_console_api.router.routes
        if getattr(route, "path", "").startswith("/api/team/{team_id}/members")
    }

    assert members.list_members is not None
    assert ("/api/team/{team_id}/members", frozenset({"GET"})) in routes
    assert ("/api/team/{team_id}/members", frozenset({"POST"})) in routes
    assert ("/api/team/{team_id}/members/{grant_id}", frozenset({"PATCH"})) in routes
    assert ("/api/team/{team_id}/members/{grant_id}", frozenset({"DELETE"})) in routes


def test_list_members_enriches_activity_sign_in_and_costs(monkeypatch) -> None:
    grants = [
        {
            "id": "grant-a",
            "email": "alice@example.com",
            "role": "member",
            "permissions": [],
            "expires_at": None,
            "granted_by_email": "ops@example.com",
            "note": None,
            "revoked_at": None,
            "created_at": "2026-01-01T00:00:00Z",
            "updated_at": "2026-01-01T00:00:00Z",
        },
        {
            "id": "grant-b",
            "email": "bob@example.com",
            "role": "trial",
            "permissions": [],
            "expires_at": None,
            "granted_by_email": "ops@example.com",
            "note": None,
            "revoked_at": None,
            "created_at": "2026-01-01T00:00:00Z",
            "updated_at": "2026-01-01T00:00:00Z",
        },
    ]

    async def fake_require_admin_viewer(_request):
        return {"token": "viewer-token"}

    async def fake_ensure_team_member(_team_id, _token):
        return {"id": "team-1"}

    async def fake_auth_users_by_email(_emails):
        return {
            "alice@example.com": {
                "id": "user-a",
                "email": "alice@example.com",
                "last_sign_in_at": "2026-01-02T00:00:00Z",
            }
        }

    async def fake_pgrest_service_get(path, *, params):
        if path == "access_grants":
            return [dict(row) for row in grants]
        if path == "user_projects":
            assert "team_id" not in params
            return [
                {
                    "id": "project-a",
                    "owner_user_id": "user-a",
                    "owner_email": "alice@example.com",
                    "created_at": "2026-01-01T00:00:00Z",
                    "updated_at": "2026-01-03T00:00:00Z",
                    "last_opened_at": "2026-01-04T00:00:00Z",
                },
                {
                    "id": "project-b",
                    "owner_user_id": "user-b",
                    "owner_email": "bob@example.com",
                    "created_at": "2026-01-01T00:00:00Z",
                    "updated_at": "2026-01-05T00:00:00Z",
                    "last_opened_at": None,
                },
            ]
        if path == "morpheuswire_token_usage":
            assert "team_id" not in params
            return [
                {
                    "id": "token-a",
                    "project_id": "project-a",
                    "user_id": "user-a",
                    "estimated_cost_usd": "1.25",
                    "created_at": "2026-01-06T00:00:00Z",
                },
                {
                    "id": "token-b",
                    "project_id": "project-b",
                    "team_id": None,
                    "user_id": None,
                    "estimated_cost_usd": "0.5",
                    "created_at": "2026-01-07T00:00:00Z",
                },
            ]
        if path == "morpheuswire_usage_jobs":
            assert "team_id" not in params
            return [
                {
                    "id": "job-a",
                    "project_id": "project-a",
                    "user_id": "user-a",
                    "created_at": "2026-01-06T01:00:00Z",
                    "started_at": "2026-01-06T01:00:00Z",
                    "completed_at": "2026-01-08T00:00:00Z",
                    "updated_at": "2026-01-08T00:00:00Z",
                }
            ]
        if path == "morpheuswire_infra_costs":
            assert "team_id" not in params
            return [
                {
                    "id": "infra-a",
                    "project_id": "project-a",
                    "user_id": None,
                    "total_cost_usd": "0.75",
                    "started_at": "2026-01-06T02:00:00Z",
                    "ended_at": "2026-01-06T03:00:00Z",
                    "created_at": "2026-01-06T02:00:00Z",
                }
            ]
        raise AssertionError(path)

    monkeypatch.setattr(members, "_require_admin_viewer", fake_require_admin_viewer)
    monkeypatch.setattr(members, "_ensure_team_member", fake_ensure_team_member)
    monkeypatch.setattr(members, "_fetch_auth_users_by_email", fake_auth_users_by_email)
    monkeypatch.setattr(members, "_pgrest_service_get", fake_pgrest_service_get)

    response = asyncio.run(members.list_members("team-1", object(), limit=200, offset=0))
    payload = json.loads(response.body)
    by_email = {row["email"]: row for row in payload["members"]}

    assert by_email["alice@example.com"]["last_sign_in_at"] == "2026-01-02T00:00:00Z"
    assert by_email["alice@example.com"]["last_activity_at"] == "2026-01-08T00:00:00Z"
    assert by_email["alice@example.com"]["total_spent_usd"] == 1.25
    assert by_email["alice@example.com"]["total_cost_usd"] == 2.0
    assert by_email["bob@example.com"]["last_activity_at"] == "2026-01-07T00:00:00Z"
    assert by_email["bob@example.com"]["last_sign_in_at"] is None
    assert by_email["bob@example.com"]["total_spent_usd"] == 0.5
    assert by_email["bob@example.com"]["total_cost_usd"] == 0.5


def test_admin_console_import_registers_packaged_trial_routes() -> None:
    routes = {
        (route.path, frozenset(route.methods or set()))
        for route in admin_console_api.router.routes
        if getattr(route, "path", "").startswith("/api/team/{team_id}/trials")
    }

    assert trials.grant_trial is not None
    assert ("/api/team/{team_id}/trials", frozenset({"GET"})) in routes
    assert ("/api/team/{team_id}/trials", frozenset({"POST"})) in routes
    assert ("/api/team/{team_id}/trials/{grant_id}", frozenset({"DELETE"})) in routes


def test_admin_console_import_registers_packaged_infra_routes() -> None:
    routes = {
        (route.path, frozenset(route.methods or set()))
        for route in admin_console_api.router.routes
        if "/infra" in getattr(route, "path", "")
    }

    assert infra.team_infra_costs is not None
    assert ("/api/team/{team_id}/infra-costs", frozenset({"GET"})) in routes
    assert ("/api/team/{team_id}/infra-costs/mtd", frozenset({"GET"})) in routes
    assert ("/api/team/{team_id}/infra-costs/sessions", frozenset({"GET"})) in routes
    assert ("/api/team/{team_id}/infra-pricing", frozenset({"GET"})) in routes


def test_admin_console_import_registers_packaged_project_admin_routes() -> None:
    routes = {
        (route.path, frozenset(route.methods or set()))
        for route in admin_console_api.router.routes
        if "/admin/projects" in getattr(route, "path", "") or "/admin/all-projects" in getattr(route, "path", "")
    }

    assert projects.list_admin_projects is not None
    assert ("/api/team/{team_id}/admin/projects", frozenset({"GET"})) in routes
    assert ("/api/team/{team_id}/admin/all-projects", frozenset({"GET"})) in routes
    assert ("/api/team/{team_id}/admin/projects/{project_id}", frozenset({"PATCH"})) in routes


def test_admin_console_import_registers_demo_project_routes() -> None:
    routes = {
        (route.path, frozenset(route.methods or set()))
        for route in admin_console_api.router.routes
        if "/admin/demo-project" in getattr(route, "path", "")
    }

    assert ("/api/team/{team_id}/admin/demo-project", frozenset({"GET"})) in routes
    assert ("/api/team/{team_id}/admin/demo-project/platform", frozenset({"POST"})) in routes
    assert ("/api/team/{team_id}/admin/demo-project/external", frozenset({"POST"})) in routes
    assert ("/api/team/{team_id}/admin/demo-project/walkthrough", frozenset({"PATCH"})) in routes
    assert ("/api/team/{team_id}/admin/demo-project", frozenset({"DELETE"})) in routes


def test_platform_demo_selection_backfills_project_identity(monkeypatch) -> None:
    writes: list[dict[str, object]] = []

    async def fake_write(method, path, *, body=None, params=None, prefer="return=representation"):
        writes.append({
            "method": method,
            "path": path,
            "body": body,
            "params": params,
            "prefer": prefer,
        })
        return [{
            "id": "orchid_project",
            "owner_user_id": "owner-1",
            "ulid": body["ulid"],
            "storage_prefix": body["storage_prefix"],
        }]

    monkeypatch.setattr(projects, "new_ulid", lambda: "01K0ORCHIDDEMO00000000000")
    monkeypatch.setattr(projects, "_pgrest_write", fake_write)

    result = asyncio.run(projects._ensure_platform_project_identity({
        "id": "orchid_project",
        "owner_user_id": "owner-1",
        "ulid": None,
        "storage_prefix": None,
    }))

    assert result["ulid"] == "01K0ORCHIDDEMO00000000000"
    assert result["storage_prefix"] == "owner-1/orchid_project"
    assert writes == [{
        "method": "PATCH",
        "path": "user_projects",
        "body": {
            "ulid": "01K0ORCHIDDEMO00000000000",
            "storage_prefix": "owner-1/orchid_project",
        },
        "params": {"id": "eq.orchid_project"},
        "prefer": "return=representation",
    }]


def test_admin_console_registers_mechanical_project_route() -> None:
    routes = {
        (route.path, frozenset(route.methods or set()))
        for route in admin_console_api.router.routes
        if "/projects/mechanical" in getattr(route, "path", "")
    }

    assert ("/api/team/{team_id}/projects/mechanical", frozenset({"GET"})) in routes


def test_admin_console_import_registers_ops_overview_routes() -> None:
    team_routes = {
        (route.path, frozenset(route.methods or set()))
        for route in admin_console_api.router.routes
        if "/ops/overview" in getattr(route, "path", "")
    }
    admin_routes = {
        (route.path, frozenset(route.methods or set()))
        for route in admin_console_api.admin_router.routes
        if "/ops/overview" in getattr(route, "path", "")
    }

    assert ops.admin_ops_overview is not None
    assert ("/api/team/{team_id}/ops/overview", frozenset({"GET"})) in team_routes
    assert ("/api/admin/{team_id}/ops/overview", frozenset({"GET"})) in admin_routes
