from __future__ import annotations

import asyncio
from pathlib import Path

from web.routes.gateway_static import GatewayStaticDependencies, frontend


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
