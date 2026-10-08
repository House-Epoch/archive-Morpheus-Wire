"""Dedicated hosted entrypoint. Run in the isolated MCP dependency environment."""
from __future__ import annotations

import os

import httpx

from core.project_recall import ProjectRecallService
from morpheus_chatgpt.auth import OAuthConfiguration, OAuthTokenVerifier
from persistence.project_recall import SupabaseRecallRepository
from morpheus_chatgpt.server import create_server, http_app


def create_app():
    # Explicit issuer mode. Missing or invalid settings never select a fallback.
    mode = os.getenv("MORPHEUSWIRE_MCP_OAUTH_MODE", "external")
    if mode == "hosted":
        from morpheus_chatgpt.oauth_provider import (
            HostedOAuthConfiguration, MorpheusOAuthProvider, SupabaseAccountAuthority,
        )
        from morpheus_chatgpt.oauth_routes import oauth_routes
        from morpheus_chatgpt.oauth_store import RpcAuthStore
        config = HostedOAuthConfiguration.from_env()
        publishable_key = os.environ.get("SUPABASE_ANON_KEY", "")
        if not publishable_key:
            raise RuntimeError("The existing Supabase public browser key is required")
    elif mode == "external":
        config = OAuthConfiguration.from_env()
    else:
        raise RuntimeError("Unsupported MCP OAuth issuer mode")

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
    command_service = None
    if config.metadata_writes_enabled:
        from core.project_commands import ProjectCommandService
        from persistence.project_commands import SupabaseProjectCommandRepository
        command_service = ProjectCommandService(SupabaseProjectCommandRepository(assets))

    async def close():
        await assets.aclose()
        await storage_http.aclose()
        await auth_http.aclose()

    if mode == "hosted":
        accounts = SupabaseAccountAuthority(settings.url, publishable_key, settings.service_role_key, auth_http)
        verifier = MorpheusOAuthProvider(config, RpcAuthStore(settings.url, settings.service_role_key, auth_http), accounts)
    else:
        verifier = OAuthTokenVerifier(config, auth_http)
    server = create_server(config, ProjectRecallService(repository, storage_path_encoder=repository.storage_path_encoder),
                           verifier, close=close, command_service=command_service)
    app = http_app(server, config)
    if mode == "hosted":
        app.routes.extend(oauth_routes(verifier, accounts))
    return app


def main():
    import uvicorn
    uvicorn.run("morpheus_chatgpt.bootstrap:create_app", factory=True,
                host=os.getenv("MORPHEUSWIRE_MCP_BIND_HOST", "127.0.0.1"),
                port=int(os.getenv("PORT", "8788")), access_log=False)


if __name__ == "__main__":
    main()
