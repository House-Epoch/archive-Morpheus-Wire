"""Disabled remote-spatial compatibility surface.

Morpheuse spatial execution is packaged under ``pipeline.spatial.native3d``.
This module preserves old import names while deliberately containing no URL,
credential, HTTP, socket, or retry implementation. Former remote operations
raise :class:`MapCogUnavailable` and direct callers to the native APIs.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping, Optional


class MapCogError(RuntimeError):
    """Structured compatibility error for retired remote operations."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int = 0,
        code: str = "",
        error_class: str = "",
        body: Any = None,
        route: str = "",
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.error_class = error_class
        self.body = body
        self.route = route

    def to_dict(self) -> dict[str, Any]:
        return {
            "message": str(self),
            "statusCode": self.status_code,
            "code": self.code,
            "errorClass": self.error_class,
            "route": self.route,
        }


class MapCogUnavailable(MapCogError):
    """Raised whenever retired remote execution is requested."""


# Kept for source compatibility; no network operation consumes these values.
TIMEOUT_HEALTH = 0.0
TIMEOUT_SCOPE = 0.0
TIMEOUT_BUILD = 0.0
TIMEOUT_PLACE = 0.0
TIMEOUT_CAMERA = 0.0
TIMEOUT_LEAF = 0.0
TIMEOUT_WORLD_GET = 0.0


def mapcog_base_url() -> str:
    """Remote execution is disabled, so there is no base URL."""
    return ""


def mapcog_service_token() -> str:
    """Remote execution is disabled, so no service credential is read."""
    return ""


def mapcog_timeout_s() -> float:
    return 0.0


def project_token_for(project_id: str) -> str:
    """Retain the stable project-token normalization used in old audit files."""
    value = str(project_id or "").strip()
    if not value:
        return "mw_unknown"
    return value if value.startswith("mw_") else f"mw_{value}"


@dataclass
class MapCogHealth:
    """Compatibility health shape backed by the packaged native provider."""

    ok: bool
    status: str = "unknown"
    base_url: str = ""
    latency_ms: float = 0.0
    version: str = ""
    service: str = "morpheuse-native3d"
    error: str = ""
    soft_fail: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "status": self.status,
            "baseUrl": "",
            "latencyMs": self.latency_ms,
            "version": self.version,
            "service": self.service,
            "error": self.error,
            "softFail": self.soft_fail,
            "inProcess": True,
            "remoteDisabled": True,
        }


@dataclass
class MapCogClient:
    """Compatibility object that cannot perform remote spatial operations."""

    base_url: str = ""
    token: str = ""
    project_id: str = ""
    run_id: str = ""
    transport: Any = None

    def configured(self) -> bool:
        return False

    def health(self, *, timeout_s: Optional[float] = None) -> MapCogHealth:
        del timeout_s
        try:
            from pipeline.spatial.native_provider import native3d_health

            health = native3d_health()
            ok = bool(health.get("ok"))
            return MapCogHealth(
                ok=ok,
                status="ok" if ok else "error",
                version=str(health.get("version") or health.get("schema_version") or ""),
                error=str(health.get("error") or ""),
            )
        except Exception as exc:  # noqa: BLE001
            return MapCogHealth(
                ok=False,
                status="error",
                error=f"{type(exc).__name__}: {exc}",
            )

    @staticmethod
    def _disabled(route: str) -> None:
        raise MapCogUnavailable(
            "Remote spatial execution is disabled; use "
            "pipeline.spatial.native_provider or run_native_grounding().",
            code="REMOTE_SPATIAL_DISABLED",
            error_class="configuration",
            route=route,
        )

    def scope_scene(self, body: Mapping[str, Any], *, timeout_s: float = 0.0) -> dict[str, Any]:
        del body, timeout_s
        self._disabled("scope_scene")

    def worlds_build(self, body: Mapping[str, Any], *, timeout_s: float = 0.0) -> dict[str, Any]:
        del body, timeout_s
        self._disabled("worlds_build")

    def worlds_get(self, project_token: str, version: int | str, *, timeout_s: float = 0.0) -> dict[str, Any]:
        del project_token, version, timeout_s
        self._disabled("worlds_get")

    def acts_place(self, body: Mapping[str, Any], *, timeout_s: float = 0.0) -> dict[str, Any]:
        del body, timeout_s
        self._disabled("acts_place")

    def acts_camera(self, body: Mapping[str, Any], *, timeout_s: float = 0.0) -> dict[str, Any]:
        del body, timeout_s
        self._disabled("acts_camera")

    def leaf_solve(self, body: Mapping[str, Any], *, timeout_s: float = 0.0) -> dict[str, Any]:
        del body, timeout_s
        self._disabled("leaf_solve")


def probe_health(*, timeout_s: Optional[float] = None) -> MapCogHealth:
    return MapCogClient().health(timeout_s=timeout_s)


def is_available() -> bool:
    return probe_health().ok


def get_client(*, project_id: str = "", run_id: str = "") -> MapCogClient:
    return MapCogClient(project_id=project_id, run_id=run_id)


__all__ = [
    "MapCogClient",
    "MapCogError",
    "MapCogHealth",
    "MapCogUnavailable",
    "TIMEOUT_BUILD",
    "TIMEOUT_CAMERA",
    "TIMEOUT_HEALTH",
    "TIMEOUT_LEAF",
    "TIMEOUT_PLACE",
    "TIMEOUT_SCOPE",
    "get_client",
    "is_available",
    "mapcog_base_url",
    "mapcog_service_token",
    "mapcog_timeout_s",
    "probe_health",
    "project_token_for",
]
