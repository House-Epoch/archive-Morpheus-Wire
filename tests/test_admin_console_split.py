from __future__ import annotations

import asyncio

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
