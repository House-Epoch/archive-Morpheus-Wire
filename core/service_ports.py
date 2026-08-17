"""One owner for local service ports and the sidecar address.

These numbers were spread across ~17 call sites, each repeating its own literal
default, and three of them collided:

    web/gateway.py       PORT     default 8000
    web/sidecar_app.py   SW_PORT  default 8000
    SW_SERVER_URL        default  http://127.0.0.1:8000

With nothing set, the gateway and the sidecar raced for one port. One bound it,
the other exited, and every call meant for the sidecar reached whichever won.

Worse, 8000 is a popular port that a developer machine usually has spoken for
already. On this repo's own workstation Docker Desktop has held it since
2026-08-14 *and answers `/health` with a 200* — so a health check passes, the
launcher reports the sidecar "up", and only the actual pipeline calls fail. That
combination is why local dev looked intermittent rather than broken.

So the defaults here are chosen to be free rather than conventional, and they
live in one place so a new call site inherits them instead of inventing one:

    gateway  3000   also the Vite proxy target (apps/morpheus-studio/vite.config.ts)
    worker   8001   health endpoint only
    sidecar  8002   deliberately NOT 8000
    studio   5173   Vite default

Production is unaffected: Railway sets `PORT` on both services, and its worker
sets `SW_PORT` and `SW_SERVER_URL` explicitly. Where the deployed web service
leaves them unset, the bind and the client URL both resolve through this module,
so they move together and cannot disagree.
"""

from __future__ import annotations

import os


GATEWAY_PORT_DEFAULT = 3000
WORKER_HEALTH_PORT_DEFAULT = 8001
SIDECAR_PORT_DEFAULT = 8002
STUDIO_PORT_DEFAULT = 5173

SIDECAR_HOST_DEFAULT = "127.0.0.1"


def _port(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None or not str(raw).strip():
        return default
    try:
        value = int(str(raw).strip())
    except (TypeError, ValueError):
        return default
    return value if 1 <= value <= 65535 else default


def gateway_port() -> int:
    """Port the API gateway binds. ``PORT`` wins (Railway sets it)."""
    return _port("PORT", GATEWAY_PORT_DEFAULT)


def worker_health_port() -> int:
    return _port("MORPHEUSWIRE_WORKER_HEALTH_PORT", WORKER_HEALTH_PORT_DEFAULT)


def sidecar_port() -> int:
    """Port the per-project sidecar binds. ``SW_PORT`` wins."""
    return _port("SW_PORT", SIDECAR_PORT_DEFAULT)


def studio_port() -> int:
    return _port("STUDIO_PORT", STUDIO_PORT_DEFAULT)


def sidecar_url() -> str:
    """Base URL clients use to reach the sidecar, without a trailing slash.

    ``SW_SERVER_URL`` wins when set. Otherwise it is derived from
    :func:`sidecar_port`, so the address a client dials and the port the sidecar
    binds can never drift apart -- which is what happened when each side carried
    its own literal.
    """
    explicit = os.getenv("SW_SERVER_URL")
    if explicit and explicit.strip():
        return explicit.strip().rstrip("/")
    return f"http://{SIDECAR_HOST_DEFAULT}:{sidecar_port()}"


__all__ = [
    "GATEWAY_PORT_DEFAULT",
    "SIDECAR_HOST_DEFAULT",
    "SIDECAR_PORT_DEFAULT",
    "STUDIO_PORT_DEFAULT",
    "WORKER_HEALTH_PORT_DEFAULT",
    "gateway_port",
    "sidecar_port",
    "sidecar_url",
    "studio_port",
    "worker_health_port",
]
