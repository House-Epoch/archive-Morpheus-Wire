"""MapCog spatial HTTP client — live calls to mapcog-spatial (not delivery).

Env:
  MORPHEUSWIRE_MAPCOG_URL   e.g. https://mapcog-spatial-production.up.railway.app
  MORPHEUSWIRE_MAPCOG_TOKEN same as MapCog MAPCOG_SERVICE_TOKEN
  (aliases: MAPCOG_URL, MAPCOG_SERVICE_TOKEN, MORPHEUSWIRE_MAPCOG_SERVICE_TOKEN)

Headers on every /v1/* call:
  Authorization: Bearer <token>
  X-MorpheusWire-Run-Id / X-MorpheusWire-Project-Id
  Content-Type: application/json

Soft-fail: callers should catch MapCogError / MapCogUnavailable and continue
pipeline (Q-A / G-H8). health() never raises.
"""

from __future__ import annotations

import json
import logging
import os
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Mapping, Optional
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen

logger = logging.getLogger("morpheuswire.mapcog_client")


class MapCogError(RuntimeError):
    """Structured MapCog HTTP / API failure."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int = 0,
        code: str = "",
        error_class: str = "",
        body: Any = None,
        route: str = "",
    ):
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
    """Service down / unconfigured / network failure."""


# Timeouts (seconds) — redesign guidance
TIMEOUT_HEALTH = 5.0
TIMEOUT_SCOPE = 90.0
TIMEOUT_BUILD = 600.0
TIMEOUT_PLACE = 180.0
TIMEOUT_CAMERA = 300.0
TIMEOUT_LEAF = 45.0
TIMEOUT_WORLD_GET = 30.0


def mapcog_base_url() -> str:
    return (
        os.getenv("MORPHEUSWIRE_MAPCOG_URL")
        or os.getenv("MAPCOG_URL")
        or os.getenv("MAPCOG_BASE_URL")
        or ""
    ).rstrip("/")


def mapcog_service_token() -> str:
    """Bearer token — prefer Morpheus worker env name."""
    return (
        os.getenv("MORPHEUSWIRE_MAPCOG_TOKEN")
        or os.getenv("MAPCOG_SERVICE_TOKEN")
        or os.getenv("MORPHEUSWIRE_MAPCOG_SERVICE_TOKEN")
        or ""
    ).strip()


def mapcog_timeout_s() -> float:
    try:
        return max(1.0, float(os.getenv("MAPCOG_HEALTH_TIMEOUT_S") or "5"))
    except ValueError:
        return TIMEOUT_HEALTH


def project_token_for(project_id: str) -> str:
    pid = str(project_id or "").strip()
    if not pid:
        return "mw_unknown"
    if pid.startswith("mw_"):
        return pid
    return f"mw_{pid}"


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


@dataclass
class MapCogClient:
    """Stateful client with run/project correlation headers."""

    base_url: str = ""
    token: str = ""
    project_id: str = ""
    run_id: str = ""
    # Inject for tests: callable(method, url, headers, body_bytes, timeout) -> (status, text)
    transport: Any = None

    def __post_init__(self) -> None:
        if not self.base_url:
            self.base_url = mapcog_base_url()
        if not self.token:
            self.token = mapcog_service_token()
        if not self.run_id:
            self.run_id = f"run_{uuid.uuid4().hex[:12]}"

    def configured(self) -> bool:
        return bool(self.base_url)

    def _headers(self, *, auth: bool = True) -> dict[str, str]:
        h = {
            "Content-Type": "application/json",
            "Accept": "application/json",
            "X-MorpheusWire-Run-Id": self.run_id or "",
            "X-MorpheusWire-Project-Id": self.project_id or "",
        }
        if auth and self.token:
            h["Authorization"] = f"Bearer {self.token}"
        return h

    def _request(
        self,
        method: str,
        path: str,
        *,
        body: Any = None,
        timeout_s: float = 60.0,
        auth: bool = True,
    ) -> dict[str, Any]:
        if not self.base_url:
            raise MapCogUnavailable(
                "MORPHEUSWIRE_MAPCOG_URL not set",
                code="UNCONFIGURED",
                route=path,
            )
        url = f"{self.base_url}{path if path.startswith('/') else '/' + path}"
        data = None
        if body is not None:
            data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        headers = self._headers(auth=auth)
        t0 = time.perf_counter()
        status_out = 0
        err_msg: str | None = None
        result: dict[str, Any] | None = None

        try:
            if self.transport is not None:
                status, text = self.transport(method, url, headers, data, timeout_s)
                status_out = int(status or 0)
                result = self._parse_response(status_out, text, route=path)
                return result

            req = Request(url, data=data, headers=headers, method=method.upper())
            try:
                with urlopen(req, timeout=timeout_s) as resp:  # noqa: S310 — controlled URL
                    status_out = int(getattr(resp, "status", 200) or 200)
                    text = resp.read().decode("utf-8", errors="replace")
                result = self._parse_response(status_out, text, route=path)
                return result
            except HTTPError as exc:
                text = ""
                try:
                    text = exc.read().decode("utf-8", errors="replace")
                except Exception:  # noqa: BLE001
                    text = str(exc)
                status_out = int(exc.code or 0)
                result = self._parse_response(status_out, text, route=path)
                return result
            except (URLError, TimeoutError, OSError) as exc:
                err_msg = str(exc)
                raise MapCogUnavailable(
                    f"MapCog network error: {exc}",
                    code="NETWORK",
                    route=path,
                ) from exc
        finally:
            # Mechanical I/O log (admin Debug ops) — never fail the request path
            try:
                from pipeline.graph.op_log import append_op

                body_keys = list(body.keys())[:20] if isinstance(body, dict) else None
                out_keys = list(result.keys())[:20] if isinstance(result, dict) else None
                project_dir = os.getenv("MORPHEUSWIRE_CURRENT_PROJECT_DIR") or None
                append_op(
                    project_dir,
                    op=f"mapcog.{method.lower()}.{path.strip('/').replace('/', '.')}",
                    phase=3,
                    status="ok" if not err_msg and status_out < 400 else "error",
                    project_id=self.project_id or None,
                    run_id=self.run_id or None,
                    input_summary={
                        "method": method,
                        "route": path,
                        "body_keys": body_keys,
                        "timeout_s": timeout_s,
                    },
                    output_summary={"status": status_out, "keys": out_keys},
                    error=err_msg,
                    duration_ms=round((time.perf_counter() - t0) * 1000, 1),
                    metadata={"provider": "mapcog"},
                )
            except Exception:  # noqa: BLE001
                pass

    def _parse_response(self, status: int, text: str, *, route: str) -> dict[str, Any]:
        data: Any
        try:
            data = json.loads(text) if text.strip() else {}
        except json.JSONDecodeError:
            data = {"raw": text[:500]}
        if status >= 400:
            if isinstance(data, dict):
                code = str(data.get("code") or data.get("error") or f"HTTP_{status}")
                err_class = str(data.get("error_class") or "")
                msg = str(data.get("message") or data.get("detail") or text[:200])
            else:
                code, err_class, msg = f"HTTP_{status}", "", text[:200]
            if status in {401, 403}:
                raise MapCogError(
                    msg or "unauthorized",
                    status_code=status,
                    code=code or "UNAUTHORIZED",
                    error_class=err_class or "terminal",
                    body=data,
                    route=route,
                )
            if status >= 500:
                raise MapCogUnavailable(
                    msg or f"MapCog {status}",
                    status_code=status,
                    code=code,
                    error_class=err_class or "retryable",
                    body=data,
                    route=route,
                )
            raise MapCogError(
                msg,
                status_code=status,
                code=code,
                error_class=err_class or "validation",
                body=data,
                route=route,
            )
        if not isinstance(data, dict):
            return {"ok": True, "data": data}
        return data

    # ── Routes ────────────────────────────────────────────────────────────

    def health(self, *, timeout_s: Optional[float] = None) -> MapCogHealth:
        """GET /health — never raises."""
        base = self.base_url or mapcog_base_url()
        if not base:
            from pipeline.spatial.soft_fail import decide, SITUATION_MAPCOG_HEALTH_DOWN

            return MapCogHealth(
                ok=False,
                status="unconfigured",
                error="MORPHEUSWIRE_MAPCOG_URL not set",
                soft_fail=decide(SITUATION_MAPCOG_HEALTH_DOWN).to_public_dict(),
            )
        started = time.monotonic()
        try:
            # health without auth typically
            old_base, self.base_url = self.base_url, base
            data = self._request(
                "GET",
                "/health",
                timeout_s=timeout_s or mapcog_timeout_s(),
                auth=False,
            )
            self.base_url = old_base or base
            latency = (time.monotonic() - started) * 1000.0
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
        except Exception as exc:  # noqa: BLE001
            from pipeline.spatial.soft_fail import decide, SITUATION_MAPCOG_HEALTH_DOWN

            return MapCogHealth(
                ok=False,
                status="down",
                base_url=base,
                latency_ms=round((time.monotonic() - started) * 1000.0, 1),
                error=str(exc)[:200],
                soft_fail=decide(SITUATION_MAPCOG_HEALTH_DOWN).to_public_dict(),
            )

    def scope_scene(self, body: Mapping[str, Any], *, timeout_s: float = TIMEOUT_SCOPE) -> dict[str, Any]:
        return self._request("POST", "/v1/scope/scene", body=dict(body), timeout_s=timeout_s)

    def worlds_build(self, body: Mapping[str, Any], *, timeout_s: float = TIMEOUT_BUILD) -> dict[str, Any]:
        return self._request("POST", "/v1/worlds/build", body=dict(body), timeout_s=timeout_s)

    def worlds_get(self, project_token: str, version: int | str, *, timeout_s: float = TIMEOUT_WORLD_GET) -> dict[str, Any]:
        tok = quote(str(project_token), safe="")
        return self._request(
            "GET",
            f"/v1/worlds/{tok}?v={version}",
            timeout_s=timeout_s,
        )

    def acts_place(self, body: Mapping[str, Any], *, timeout_s: float = TIMEOUT_PLACE) -> dict[str, Any]:
        return self._request("POST", "/v1/acts/place", body=dict(body), timeout_s=timeout_s)

    def acts_camera(self, body: Mapping[str, Any], *, timeout_s: float = TIMEOUT_CAMERA) -> dict[str, Any]:
        return self._request("POST", "/v1/acts/camera", body=dict(body), timeout_s=timeout_s)

    def leaf_solve(self, body: Mapping[str, Any], *, timeout_s: float = TIMEOUT_LEAF) -> dict[str, Any]:
        return self._request("POST", "/v1/leaf/solve", body=dict(body), timeout_s=timeout_s)


# ── Module-level helpers (backward compatible) ────────────────────────────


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
