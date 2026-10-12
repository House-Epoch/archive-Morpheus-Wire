import os
import socket
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

# Unit tests never reach a provider. MORPHEUSWIRE_ALLOW_NETWORK_TESTS=1 opts a
# run into live calls; otherwise provider keys are stripped before any import.
_ALLOW_NETWORK = (os.getenv("MORPHEUSWIRE_ALLOW_NETWORK_TESTS") or "").strip().lower() in {"1", "true", "yes", "on"}
if not _ALLOW_NETWORK:
    for _key in ("REPLICATE_API_TOKEN", "XAI_API_KEY", "OPENAI_API_KEY", "GEMINI_API_KEY", "ANTHROPIC_API_KEY"):
        os.environ.pop(_key, None)

_LOOPBACK = {"127.0.0.1", "localhost", "::1"}


@pytest.fixture(autouse=True)
def _reset_usage_context():
    """Keep request/job attribution ContextVars isolated between tests."""
    try:
        from core.usage_tracking import CURRENT_CONTEXT, UsageContext
        token = CURRENT_CONTEXT.set(UsageContext())
        try:
            yield
        finally:
            CURRENT_CONTEXT.reset(token)
    except ModuleNotFoundError:
        yield


@pytest.fixture(autouse=True)
def _deny_network_by_default(request, monkeypatch):
    """Block outbound sockets and HTTP unless the run or the test opts in."""
    if _ALLOW_NETWORK or any(request.node.get_closest_marker(m) for m in ("live", "network", "e2e")):
        yield
        return

    real_connect = socket.socket.connect

    def _blocked_connect(self, address):  # type: ignore[no-untyped-def]
        host = address[0] if isinstance(address, tuple) and address else address
        if host in _LOOPBACK:
            return real_connect(self, address)
        raise RuntimeError(f"Network disabled in unit tests (attempted connect to {address!r}).")

    monkeypatch.setattr(socket.socket, "connect", _blocked_connect)

    # asyncio on Windows connects through ConnectEx, not socket.connect: guard httpx too.
    import httpx

    real_sync = httpx.HTTPTransport.handle_request
    real_async = httpx.AsyncHTTPTransport.handle_async_request

    def _guarded_sync(self, req):  # type: ignore[no-untyped-def]
        if req.url.host not in _LOOPBACK:
            raise RuntimeError(f"Network disabled in unit tests (attempted HTTP request to {req.url}).")
        return real_sync(self, req)

    async def _guarded_async(self, req):  # type: ignore[no-untyped-def]
        if req.url.host not in _LOOPBACK:
            raise RuntimeError(f"Network disabled in unit tests (attempted HTTP request to {req.url}).")
        return await real_async(self, req)

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", _guarded_sync)
    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", _guarded_async)
    yield
