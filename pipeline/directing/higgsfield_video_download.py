"""Bounded, DNS-pinned downloads of purchased Higgsfield MP4 output.

The caller binds the URL to an authenticated exact purchased request. DNS
is checked once per redirect hop and the resulting public IPs are pinned into
the TCP backend; httpcore continues to use the URL hostname for TLS SNI and
certificate verification.
"""
from __future__ import annotations

import asyncio
import ipaddress
import socket
from collections.abc import Awaitable, Callable, Iterable
from urllib.parse import urljoin, urlsplit

import httpcore
import httpx
from httpcore._backends.auto import AutoBackend
from httpcore._backends.base import AsyncNetworkBackend, AsyncNetworkStream, SOCKET_OPTION
from httpx._config import create_ssl_context

from pipeline.directing.paid import PaidDirectorError

_REDIRECTS = {301, 302, 303, 307, 308}
_DEFAULT_MAX_BYTES = 100_000_000


async def _resolve_public(host: str, port: int) -> list[str]:
    answers = await asyncio.get_running_loop().getaddrinfo(
        host, port, type=socket.SOCK_STREAM
    )
    return [row[4][0] for row in answers]


def _normalize_hosts(hosts: Iterable[str] | None) -> frozenset[str] | None:
    if hosts is None:
        return None
    result = set()
    for host in hosts:
        if not isinstance(host, str) or not host or host != host.lower() or host.endswith('.'):
            raise PaidDirectorError('Exact lowercase delivery hostnames are required')
        try:
            parsed = urlsplit('https://' + host)
            if (parsed.hostname != host or parsed.port not in {None, 443}
                    or parsed.username or parsed.password or parsed.path or parsed.query
                    or parsed.fragment or '*' in host):
                raise ValueError
            host.encode('ascii')
        except (ValueError, UnicodeError):
            raise PaidDirectorError('Exact lowercase delivery hostnames are required') from None
        result.add(host)
    return frozenset(result)


def _validate_url(url: str, hosts: frozenset[str] | None) -> str:
    try:
        parts = urlsplit(url)
        host = (parts.hostname or '').lower()
        if (parts.scheme != 'https' or not host or (hosts is not None and host not in hosts)
                or parts.username or parts.password
                or parts.port not in {None, 443} or parts.fragment or not parts.path.startswith('/')):
            raise ValueError
        return host
    except (AttributeError, TypeError, ValueError):
        raise PaidDirectorError('Video URL is outside the exact HTTPS delivery host allowlist') from None


async def _public_addresses(host: str, resolver: Callable) -> tuple[str, ...]:
    try:
        answer = resolver(host, 443)
        rows = await answer if isinstance(answer, Awaitable) else answer
        addresses = []
        for row in rows:
            raw = row[4][0] if isinstance(row, tuple) and len(row) >= 5 else row
            address = ipaddress.ip_address(raw)
            if not address.is_global or address.is_multicast or address.is_unspecified:
                raise ValueError
            normalized = str(address)
            if normalized not in addresses:
                addresses.append(normalized)
        if not addresses:
            raise ValueError
        return tuple(addresses)
    except (OSError, TypeError, ValueError, IndexError):
        raise PaidDirectorError('Video delivery host did not resolve exclusively to public IP addresses') from None


class _PinnedBackend(AsyncNetworkBackend):
    """Connect to validated numeric IPs while preserving origin TLS identity."""

    def __init__(self, host: str, addresses: tuple[str, ...], backend: AsyncNetworkBackend):
        self.host, self.addresses, self.backend = host, addresses, backend

    async def connect_tcp(self, host: str, port: int, timeout: float | None = None,
                          local_address: str | None = None,
                          socket_options: Iterable[SOCKET_OPTION] | None = None) -> AsyncNetworkStream:
        if host.lower() != self.host or port != 443:
            raise OSError('Pinned downloader received an unexpected TCP destination')
        last_error = None
        for address in self.addresses:
            try:
                return await self.backend.connect_tcp(address, port, timeout=timeout,
                    local_address=local_address, socket_options=socket_options)
            except OSError as exc:
                last_error = exc
        raise last_error or OSError('No pinned delivery address was reachable')

    async def connect_unix_socket(self, path: str, timeout: float | None = None,
                                  socket_options: Iterable[SOCKET_OPTION] | None = None):
        raise OSError('Unix sockets are disabled for video delivery')

    async def sleep(self, seconds: float) -> None:
        await self.backend.sleep(seconds)


class _PinnedHTTPTransport(httpx.AsyncHTTPTransport):
    def __init__(self, host: str, addresses: tuple[str, ...], backend: AsyncNetworkBackend):
        # Only one hop is sent through this pool. A new pool and DNS pin are
        # created for every redirect, so pooled connections cannot outlive a hop.
        self._pool = httpcore.AsyncConnectionPool(
            ssl_context=create_ssl_context(verify=True, trust_env=False),
            max_connections=1, max_keepalive_connections=0, keepalive_expiry=0,
            http1=True, http2=False, retries=0,
            network_backend=_PinnedBackend(host, addresses, backend),
        )


async def fetch_higgsfield_video(
    url: str,
    *,
    delivery_hosts: Iterable[str] | None = None,
    maximum_bytes: int = _DEFAULT_MAX_BYTES,
    maximum_redirects: int = 3,
    timeout_seconds: float = 60,
    _resolver: Callable = _resolve_public,
    _network_backend: AsyncNetworkBackend | None = None,
    _transport: httpx.AsyncBaseTransport | None = None,
) -> bytes:
    """Fetch a bounded MP4 from a URL authorized by its caller.

    The source owner must obtain `url` from the authenticated status response
    for the exact durable request ID. Public DNS validation and TCP pinning
    protect that dynamic provider CDN destination. Pass `delivery_hosts` when
    the caller also has exact hostname evidence to enforce. `_transport` is an
    HTTPX test seam; production must leave it unset so DNS answers are pinned.
    """
    if (type(maximum_bytes) is not int or maximum_bytes < 1
            or type(maximum_redirects) is not int or not 0 <= maximum_redirects <= 3
            or not isinstance(timeout_seconds, (int, float)) or timeout_seconds <= 0):
        raise PaidDirectorError('Positive bounded video download limits are required')
    hosts = _normalize_hosts(delivery_hosts)
    host = _validate_url(url, hosts)
    backend = _network_backend or AutoBackend()

    for redirect_count in range(maximum_redirects + 1):
        # Resolve and reject the complete answer set for every hop, including
        # when a test transport replaces the network layer.
        addresses = await _public_addresses(host, _resolver)
        transport = _transport or _PinnedHTTPTransport(host, addresses, backend)
        owns_transport = _transport is None
        client = httpx.AsyncClient(transport=transport, timeout=httpx.Timeout(
            timeout_seconds, connect=min(timeout_seconds, 10)), follow_redirects=False,
            trust_env=False)
        try:
            # Deliberately no authorization, cookies, or caller-controlled headers.
            async with client.stream('GET', url, headers={'Accept': 'video/mp4'}) as response:
                if response.status_code in _REDIRECTS:
                    if redirect_count >= maximum_redirects:
                        raise PaidDirectorError('Video delivery exceeded its redirect limit')
                    location = response.headers.get('location')
                    if not location:
                        raise PaidDirectorError('Video delivery redirect has no destination')
                    next_url = urljoin(url, location)
                    host = _validate_url(next_url, hosts)
                    url = next_url
                    continue
                if response.status_code != 200:
                    raise PaidDirectorError('Video delivery returned an unavailable response')
                content_type = response.headers.get('content-type', '').split(';', 1)[0].strip().lower()
                if content_type != 'video/mp4':
                    raise PaidDirectorError('Video delivery response is not video/mp4')
                length = response.headers.get('content-length')
                if length is not None:
                    try:
                        if int(length) < 0 or int(length) > maximum_bytes:
                            raise PaidDirectorError('Video delivery exceeds its configured byte bound')
                    except ValueError:
                        raise PaidDirectorError('Video delivery has an invalid content length') from None
                body = bytearray()
                async for chunk in response.aiter_bytes():
                    if len(body) + len(chunk) > maximum_bytes:
                        raise PaidDirectorError('Video delivery exceeds its configured byte bound')
                    body.extend(chunk)
                if not body:
                    raise PaidDirectorError('Video delivery returned an empty MP4')
                return bytes(body)
        except httpx.HTTPError:
            raise PaidDirectorError('Video delivery was interrupted; retain its purchased request receipt') from None
        finally:
            await client.aclose()
            if owns_transport:
                await transport.aclose()
    raise PaidDirectorError('Video delivery exceeded its redirect limit')
