"""D1 — MapCog HTTP client (health + soft-fail aware).

Default: unprobed / down → soft-skip (G-H8). Live service optional via
``MORPHEUSWIRE_MAPCOG_URL`` (or ``MAPCOG_URL``).
"""

from __future__ import annotations

import os
import time
from dataclasses import dataclass, field
from typing import Any, Optional
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


def mapcog_base_url() -> str:
    return (
        os.getenv("MORPHEUSWIRE_MAPCOG_URL")
        or os.getenv("MAPCOG_URL")
        or ""
    ).rstrip("/")


def mapcog_service_token() -> str:
    return (
        os.getenv("MAPCOG_SERVICE_TOKEN")
        or os.getenv("MORPHEUSWIRE_MAPCOG_SERVICE_TOKEN")
        or ""
    ).strip()


def mapcog_timeout_s() -> float:
    try:
        return max(1.0, float(os.getenv("MAPCOG_HEALTH_TIMEOUT_S") or "5"))
    except ValueError:
        return 5.0


@dataclass
class MapCogHealth:
    ok: bool
    status: str = "unknown"  # ok|down|unconfigured|error
    base_url: str = ""
    latency_ms: float = 0.0
    version: str = ""
    service: str = ""
    error: str = ""
    soft_fail: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "status": self.status,
            "baseUrl": self.base_url,
            "latencyMs": self.latency_ms,
            "version": self.version,
            "service": self.service,
            "error": self.error,
            "softFail": self.soft_fail,
        }


def probe_health(*, timeout_s: Optional[float] = None) -> MapCogHealth:
    """GET /health on MapCog. Never raises — soft-fail matrix applies."""
    base = mapcog_base_url()
    if not base:
        from pipeline.spatial.soft_fail import decide, SITUATION_MAPCOG_HEALTH_DOWN

        d = decide(SITUATION_MAPCOG_HEALTH_DOWN)
        return MapCogHealth(
            ok=False,
            status="unconfigured",
            error="MORPHEUSWIRE_MAPCOG_URL not set",
            soft_fail=d.to_public_dict(),
        )

    url = f"{base}/health"
    started = time.monotonic()
    try:
        req = Request(url, method="GET")
        token = mapcog_service_token()
        # health is typically unauthenticated; token unused unless required later
        _ = token
        with urlopen(req, timeout=timeout_s or mapcog_timeout_s()) as resp:  # noqa: S310
            body = resp.read().decode("utf-8", errors="replace")
        latency = (time.monotonic() - started) * 1000.0
        data: dict[str, Any] = {}
        try:
            import json

            parsed = json.loads(body)
            if isinstance(parsed, dict):
                data = parsed
        except Exception:  # noqa: BLE001
            pass
        status = str(data.get("status") or "ok").lower()
        ok = status in {"ok", "healthy", "up"}
        return MapCogHealth(
            ok=ok,
            status="ok" if ok else "error",
            base_url=base,
            latency_ms=round(latency, 1),
            version=str(data.get("version") or ""),
            service=str(data.get("service") or "mapcog-spatial"),
        )
    except (HTTPError, URLError, TimeoutError, OSError) as exc:
        from pipeline.spatial.soft_fail import decide, SITUATION_MAPCOG_HEALTH_DOWN

        d = decide(SITUATION_MAPCOG_HEALTH_DOWN)
        return MapCogHealth(
            ok=False,
            status="down",
            base_url=base,
            latency_ms=round((time.monotonic() - started) * 1000.0, 1),
            error=str(exc)[:200],
            soft_fail=d.to_public_dict(),
        )


def is_available() -> bool:
    return probe_health().ok


__all__ = [
    "MapCogHealth",
    "is_available",
    "mapcog_base_url",
    "mapcog_service_token",
    "mapcog_timeout_s",
    "probe_health",
]
