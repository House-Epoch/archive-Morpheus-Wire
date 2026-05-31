"""Regression tests for the runtime WebSocket proxy (``web.ws``).

These cover the two failure modes that surfaced as ``proxy_runtime_ws_unhandled``
warnings:

* a ``RuntimeError`` ("Unexpected ASGI message 'websocket.send', after sending
  'websocket.close' ...") caused by the upstream->client pump being left running
  after the client disconnected, and
* a ``ConnectionClosedError`` ("no close frame received or sent") raised when the
  per-project runtime backend drops its socket.

Both are normal connection-lifecycle events and must no longer be logged at
WARNING under ``proxy_runtime_ws_unhandled``.
"""

from __future__ import annotations

import asyncio
import logging
from pathlib import Path
from typing import Any

from websockets.exceptions import ConnectionClosedError

import web.ws as ws
from web.ws import RuntimeWebSocketContext, proxy_runtime_ws


class FakeClientWebSocket:
    """Minimal stand-in for a Starlette ``WebSocket`` (the browser side)."""

    def __init__(self, *, incoming: list[dict[str, Any]] | None = None, fail_send: bool = False) -> None:
        self.headers: dict[str, str] = {}
        self._incoming = list(incoming or [])
        self._fail_send = fail_send
        self._park = asyncio.Event()  # never set -> models an idle, still-open client
        self.accepted = False
        self.sent: list[tuple[str, Any]] = []
        self.closed: tuple[int, str] | None = None

    async def accept(self) -> None:
        self.accepted = True

    async def receive(self) -> dict[str, Any]:
        if self._incoming:
            return self._incoming.pop(0)
        await self._park.wait()  # block until the task is cancelled
        return {"type": "websocket.disconnect"}

    def _maybe_fail(self) -> None:
        if self._fail_send:
            raise RuntimeError(
                "Unexpected ASGI message 'websocket.send', after sending "
                "'websocket.close' or response already completed."
            )

    async def send_text(self, data: str) -> None:
        self._maybe_fail()
        self.sent.append(("text", data))

    async def send_bytes(self, data: bytes) -> None:
        self._maybe_fail()
        self.sent.append(("bytes", data))

    async def close(self, code: int = 1000, reason: str = "") -> None:
        self.closed = (code, reason)


class FakeUpstream:
    """Stand-in for a ``websockets`` client connection (the runtime side)."""

    def __init__(
        self,
        *,
        outgoing: list[Any] | None = None,
        raise_on_iter: BaseException | None = None,
        block: bool = False,
    ) -> None:
        self._outgoing = list(outgoing or [])
        self._raise = raise_on_iter
        self._block = block
        self._park = asyncio.Event()
        self.sent: list[Any] = []

    def __aiter__(self) -> "FakeUpstream":
        return self

    async def __anext__(self) -> Any:
        if self._raise is not None:
            exc = self._raise
            self._raise = None
            raise exc
        if self._outgoing:
            return self._outgoing.pop(0)
        if self._block:
            await self._park.wait()  # idle-but-open upstream
        raise StopAsyncIteration

    async def send(self, data: Any) -> None:
        self.sent.append(data)

    async def close(self, *args: Any, **kwargs: Any) -> None:
        return None


def _patch_connect(monkeypatch: Any, upstream: FakeUpstream) -> None:
    class _ConnectCM:
        async def __aenter__(self) -> FakeUpstream:
            return upstream

        async def __aexit__(self, *exc: Any) -> bool:
            return False

    monkeypatch.setattr(ws.websockets, "connect", lambda *a, **k: _ConnectCM())


def _make_context(calls: list[tuple[int, str, dict[str, Any]]]) -> RuntimeWebSocketContext:
    async def require_authenticated_user(_ws: Any) -> dict[str, Any]:
        return {"id": "user-1"}

    async def resolve_authorized_project_dir(_uid: str, _pid: str) -> Path:
        return Path("/tmp/project")

    async def ensure_runtime_backend(_pid: str, _dir: Path, *, owner_user_id: str) -> int:
        return 9999

    def gateway_log(level: int, event: str, /, **fields: Any) -> None:
        calls.append((level, event, fields))

    return RuntimeWebSocketContext(
        require_authenticated_user=require_authenticated_user,
        resolve_authorized_project_dir=resolve_authorized_project_dir,
        ensure_runtime_backend=ensure_runtime_backend,
        bind_correlation_id=lambda _cid, _role: ("token",),
        current_correlation_id=lambda: "cid-test",
        new_correlation_id=lambda: "cid-new",
        reset_correlation_id=lambda _token: None,
        gateway_log=gateway_log,
        runtime_ws_max_size_bytes=1 << 20,
    )


def _run(ctx: RuntimeWebSocketContext, client: FakeClientWebSocket) -> None:
    async def drive() -> None:
        # wait_for guards against the pre-fix hang: the old asyncio.gather kept
        # waiting on the upstream pump after the client disconnected.
        await asyncio.wait_for(proxy_runtime_ws("proj-1", client, context=ctx), timeout=5)

    asyncio.run(drive())


def _events(calls: list[tuple[int, str, dict[str, Any]]]) -> list[str]:
    return [event for _level, event, _fields in calls]


def test_client_disconnect_cancels_upstream_pump(monkeypatch: Any) -> None:
    # Client drops immediately; upstream is idle-but-open. The relay must return
    # promptly (no hang), without logging proxy_runtime_ws_unhandled.
    calls: list[tuple[int, str, dict[str, Any]]] = []
    client = FakeClientWebSocket(incoming=[{"type": "websocket.disconnect"}])
    _patch_connect(monkeypatch, FakeUpstream(block=True))

    _run(_make_context(calls), client)

    assert client.accepted is True
    assert "proxy_runtime_ws_unhandled" not in _events(calls)
    assert client.closed == (1000, "session ended")


def test_upstream_connection_closed_is_not_unhandled(monkeypatch: Any) -> None:
    # The runtime backend drops the socket abnormally (code 1006). This must be a
    # DEBUG breadcrumb, not a WARNING proxy_runtime_ws_unhandled, and the client
    # gets a clean close so it reconnects.
    calls: list[tuple[int, str, dict[str, Any]]] = []
    client = FakeClientWebSocket()  # client stays idle/open
    _patch_connect(monkeypatch, FakeUpstream(raise_on_iter=ConnectionClosedError(None, None)))

    _run(_make_context(calls), client)

    assert "proxy_runtime_ws_unhandled" not in _events(calls)
    breadcrumbs = [
        (level, fields)
        for level, event, fields in calls
        if event == "proxy_runtime_ws_upstream_closed"
    ]
    assert len(breadcrumbs) == 1
    level, fields = breadcrumbs[0]
    assert level == logging.DEBUG
    assert fields["error_type"] == "ConnectionClosedError"
    assert fields["error"] == "no close frame received or sent"
    assert client.closed is not None
    assert client.closed[0] == 1012


def test_send_after_client_gone_is_swallowed(monkeypatch: Any) -> None:
    # The runtime delivers a frame after the client has gone, so forwarding it
    # raises the send-after-close RuntimeError. The pump must swallow it instead
    # of surfacing proxy_runtime_ws_unhandled.
    calls: list[tuple[int, str, dict[str, Any]]] = []
    client = FakeClientWebSocket(fail_send=True)  # any send raises the ASGI RuntimeError
    _patch_connect(monkeypatch, FakeUpstream(outgoing=["late frame"], block=True))

    _run(_make_context(calls), client)

    assert "proxy_runtime_ws_unhandled" not in _events(calls)
