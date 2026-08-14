from __future__ import annotations

import asyncio
from pathlib import Path

from web.routes.gateway_static import GatewayStaticDependencies, _is_api_or_infra_path, frontend


def test_api_and_infra_paths_are_not_spa_fallbacks() -> None:
    assert _is_api_or_infra_path("api/projects")
    assert _is_api_or_infra_path("api/billing/credits")
    assert _is_api_or_infra_path("bridge/health")
    assert _is_api_or_infra_path("runtime/foo/api/x")
    assert _is_api_or_infra_path("health")
    assert _is_api_or_infra_path("ready")
    assert not _is_api_or_infra_path("assets/index.js")
    assert not _is_api_or_infra_path("about")
    assert not _is_api_or_infra_path("")


def test_spa_auth_routes_fall_through_to_the_shell() -> None:
    # Supabase email links land on these client routes; they must render
    # the SPA even though they sit under the /auth/ API prefix.
    assert not _is_api_or_infra_path("auth/action")
    assert not _is_api_or_infra_path("auth/confirm")
    assert not _is_api_or_infra_path("auth/action/")
    assert not _is_api_or_infra_path("/auth/action")
    # Unknown /auth/* paths stay JSON 404s.
    assert _is_api_or_infra_path("auth/bogus")
    assert _is_api_or_infra_path("auth/")
    assert _is_api_or_infra_path("auth/config")


def test_frontend_serves_shell_for_auth_action(tmp_path: Path) -> None:
    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "index.html").write_text("index", encoding="utf-8")

    response = asyncio.run(
        frontend("auth/action", deps=GatewayStaticDependencies(frontend_dist=dist))
    )

    assert Path(response.path) == dist / "index.html"
    assert response.headers["cache-control"] == "no-cache"


def test_frontend_returns_json_404_for_unknown_api_paths(tmp_path: Path) -> None:
    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "index.html").write_text("index", encoding="utf-8")

    response = asyncio.run(
        frontend("api/projects", deps=GatewayStaticDependencies(frontend_dist=dist))
    )

    assert response.status_code == 404
    assert response.body and b"Route not found" in response.body


def test_frontend_rejects_prefix_matched_sibling_directory(tmp_path: Path) -> None:
    dist = tmp_path / "dist"
    sibling = tmp_path / "dist2"
    dist.mkdir()
    sibling.mkdir()
    (dist / "index.html").write_text("index", encoding="utf-8")
    (sibling / "secret.txt").write_text("secret", encoding="utf-8")

    response = asyncio.run(
        frontend("../dist2/secret.txt", deps=GatewayStaticDependencies(frontend_dist=dist))
    )

    assert Path(response.path) == dist / "index.html"


def test_frontend_serves_file_inside_dist(tmp_path: Path) -> None:
    dist = tmp_path / "dist"
    assets = dist / "assets"
    assets.mkdir(parents=True)
    target = assets / "app.js"
    target.write_text("console.log('ok')", encoding="utf-8")

    response = asyncio.run(
        frontend("assets/app.js", deps=GatewayStaticDependencies(frontend_dist=dist))
    )

    assert Path(response.path) == target


def test_hashed_assets_get_immutable_cache_control(tmp_path: Path) -> None:
    dist = tmp_path / "dist"
    assets = dist / "assets"
    assets.mkdir(parents=True)
    (assets / "index-abc123.js").write_text("x", encoding="utf-8")

    response = asyncio.run(
        frontend("assets/index-abc123.js", deps=GatewayStaticDependencies(frontend_dist=dist))
    )

    assert response.headers["cache-control"] == "public, max-age=31536000, immutable"


def test_index_html_is_no_cache(tmp_path: Path) -> None:
    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "index.html").write_text("index", encoding="utf-8")

    # Direct hit on index.html and the SPA fallback both revalidate so a
    # rolling deploy's new bundle hashes are picked up.
    direct = asyncio.run(
        frontend("index.html", deps=GatewayStaticDependencies(frontend_dist=dist))
    )
    fallback = asyncio.run(
        frontend("some/client/route", deps=GatewayStaticDependencies(frontend_dist=dist))
    )

    assert direct.headers["cache-control"] == "no-cache"
    assert fallback.headers["cache-control"] == "no-cache"


def test_non_hashed_static_file_gets_short_cache(tmp_path: Path) -> None:
    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "favicon.svg").write_text("<svg/>", encoding="utf-8")

    response = asyncio.run(
        frontend("favicon.svg", deps=GatewayStaticDependencies(frontend_dist=dist))
    )

    assert "max-age=3600" in response.headers["cache-control"]
