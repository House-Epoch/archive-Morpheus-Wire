"""Dedicated hosted entrypoint. Run in the isolated MCP dependency environment."""
from __future__ import annotations

import os

import httpx

from core.project_recall import ProjectRecallService
from morpheus_chatgpt.auth import OAuthConfiguration, OAuthTokenVerifier
from persistence.project_recall import SupabaseRecallRepository
from morpheus_chatgpt.server import create_server, http_app


def create_app():
    # Fail before opening any persistence connection if OAuth is not configured.
    config = OAuthConfiguration.from_env()
    # This service uses injected process configuration, not a checkout's dotenv.
    os.environ["MORPHEUSWIRE_DOTENV_LOADED"] = "1"
    from persistence.assets import Assets
    from persistence.client import SupabaseSettings

    settings = SupabaseSettings.from_env()
    if settings is None:
        raise RuntimeError("Cloud record storage is not configured")
    limits = httpx.Limits(max_connections=20, max_keepalive_connections=10)
    storage_http = httpx.AsyncClient(timeout=15, limits=limits, follow_redirects=False, trust_env=False)
    auth_http = httpx.AsyncClient(timeout=10, limits=limits, follow_redirects=False, trust_env=False)
    assets = Assets(settings, http_client=storage_http)
    repository = SupabaseRecallRepository(assets)

    async def close():
        await assets.aclose()
        await storage_http.aclose()
        await auth_http.aclose()

    server = create_server(config, ProjectRecallService(repository, storage_path_encoder=repository.storage_path_encoder), OAuthTokenVerifier(config, auth_http), close=close)
    return http_app(server, config)


def main():
    import uvicorn
    uvicorn.run("morpheus_chatgpt.bootstrap:create_app", factory=True,
                host=os.getenv("MORPHEUSWIRE_MCP_BIND_HOST", "127.0.0.1"),
                port=int(os.getenv("PORT", "8788")), access_log=False)


if __name__ == "__main__":
    main()
