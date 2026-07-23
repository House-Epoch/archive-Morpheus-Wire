"""Featured-demo business-logic service (non-route).

The service-boundary cleanup is documented in docs/Architecture/README.md.

Owns the entrypoint for the admin Admin-Console "Walkthrough Media" tab's
unfiltered demo-pool query. Previously this function lived in
``web/routes/gateway_public.py`` (a *route* module), which forced
``web/admin_console/projects.py`` (also a route module) to peer-import
across the route layer. That violated the module-boundary contract from
``tests/test_module_boundaries.py``:

    route modules must not import peer route modules

Now ``admin_console`` imports from this service (a non-route module),
and the boundary test sees a clean route→service dependency edge.

The function body still delegates to the manifest-builder helpers that
remain in ``web.routes.gateway_public`` — moving the whole 700+ lines of
demo-manifest building is a larger refactor (B.1 territory). For now,
this service module is a focused entrypoint that mediates the
admin→public-helpers coupling without forcing a sweeping rewrite.
"""

from __future__ import annotations

from typing import Any

from fastapi import HTTPException

from web.demo_manifest_service import (
    GatewayPublicDependencies,
    _build_minimal_demo_manifest,
    _build_public_demo_manifest,
    _featured_walkthrough_config,
    _fetch_featured_demo_setting,
    _hydrate_selected_demo_scaffold,
    _selected_demo_project_dir,
)


async def build_admin_demo_media_pool(
    *,
    deps: GatewayPublicDependencies,
) -> dict[str, Any]:
    """Return the unfiltered featured-demo media pool for the admin config UI.

    Mirrors :func:`web.routes.gateway_public.public_featured_demo_project`
    but skips the walkthrough filter pass and removes the public 12-frame
    cap so the Admin Console can show every frame/clip/cast/location/prop
    the project actually contains.
    """
    setting = await _fetch_featured_demo_setting(deps)
    if not setting:
        raise HTTPException(status_code=404, detail="featured_demo_project_not_configured")

    project_dir = _selected_demo_project_dir(setting, deps)
    if project_dir is None:
        return {
            **_build_minimal_demo_manifest(setting),
            "walkthrough_config": _featured_walkthrough_config(setting),
        }
    if not project_dir.exists() or not (project_dir / "project_manifest.json").exists():
        await _hydrate_selected_demo_scaffold(setting, project_dir, deps)
    if not project_dir.exists() or not (project_dir / "project_manifest.json").exists():
        raise HTTPException(status_code=404, detail="featured_demo_project_artifacts_missing")
    pool = await _build_public_demo_manifest(
        setting,
        project_dir,
        deps,
        frame_limit=10_000,
        apply_walkthrough_filter=False,
    )
    pool["walkthrough_config"] = _featured_walkthrough_config(setting)
    return pool
