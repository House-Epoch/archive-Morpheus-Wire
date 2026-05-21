#!/usr/bin/env python3
"""Localhost UI pipeline harness with REP-Box visual evidence.

This harness is intentionally local-only. It writes diagnostics under
``.test-artifacts/local-ui-harness`` and never produces deployment artifacts.
It expects the gateway, Vite studio, and REP-Box to be running on localhost.
"""
from __future__ import annotations

import argparse
import base64
import html
import json
import os
import re
import shutil
import sys
import time
import uuid
from dataclasses import dataclass, field
from types import SimpleNamespace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import httpx

try:  # Local diagnostics should keep working even if app deps are partial.
    from core.usage_tracking import FALLBACK_PRICING
except Exception:  # noqa: BLE001
    FALLBACK_PRICING = {
        ("xai", "grok-4.3"): SimpleNamespace(
            input_per_1m_usd=1.25,
            output_per_1m_usd=2.50,
            reasoning_per_1m_usd=2.50,
            cached_input_per_1m_usd=0.20,
            per_call_usd=0.0,
        ),
        ("xai", "grok-4.3-latest"): SimpleNamespace(
            input_per_1m_usd=1.25,
            output_per_1m_usd=2.50,
            reasoning_per_1m_usd=2.50,
            cached_input_per_1m_usd=0.20,
            per_call_usd=0.0,
        ),
    }

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CENTRAL_ENV = Path(
    "/home/nikoles16/Documents/11011-Plugins/Central+Keys/"
    "CENTRAL_ACCESS_LIBRARY.env.bak.20260508T112030Z"
)
DEFAULT_ARTIFACT_ROOT = REPO_ROOT / ".test-artifacts" / "local-ui-harness"
SENSITIVE_KEY_RE = re.compile(
    r"(token|password|secret|authorization|apikey|api[_-]?key|anon[_-]?key|service[_-]?role)",
    re.IGNORECASE,
)
TERMINAL_ERROR_STATES = {"error", "failed", "cancelled", "canceled", "paused"}


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def parse_env_file(path: Path | None) -> dict[str, str]:
    if path is None or not path.exists():
        return {}
    values: dict[str, str] = {}
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[len("export ") :].strip()
        if "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip()
        if not key:
            continue
        if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
            value = value[1:-1]
        values[key] = value
    return values


def merged_env(central_env: Path | None) -> dict[str, str]:
    data = parse_env_file(central_env)
    # Existing local REP-Box utilities keep the browser test-user login in
    # ~/.claude/.env while Central+Keys carries the service/API keys.
    data.update({k: v for k, v in parse_env_file(Path.home() / ".claude" / ".env").items() if v})
    data.update({k: v for k, v in os.environ.items() if v})
    return data


def first_env(env: dict[str, str], *names: str) -> str:
    for name in names:
        value = str(env.get(name) or "").strip()
        if value:
            return value
    return ""


def browser_local_url(url: str) -> str:
    parts = urlsplit(url)
    if parts.hostname in {"localhost", "127.0.0.1"}:
        netloc = "host.docker.internal"
        if parts.port:
            netloc = f"{netloc}:{parts.port}"
        return urlunsplit((parts.scheme, netloc, parts.path or "", parts.query, parts.fragment))
    return url


def redact_url(url: str) -> str:
    parts = urlsplit(url)
    query = []
    for key, value in parse_qsl(parts.query, keep_blank_values=True):
        query.append((key, "<redacted>" if SENSITIVE_KEY_RE.search(key) else value))
    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(query), parts.fragment))


def sanitize(value: Any) -> Any:
    if isinstance(value, dict):
        sanitized: dict[str, Any] = {}
        for key, item in value.items():
            text_key = str(key)
            if SENSITIVE_KEY_RE.search(text_key):
                sanitized[text_key] = "<redacted>"
            elif text_key == "script":
                sanitized[text_key] = f"<script redacted; {len(str(item))} chars>"
            else:
                sanitized[text_key] = sanitize(item)
        return sanitized
    if isinstance(value, list):
        return [sanitize(item) for item in value]
    if isinstance(value, str):
        if len(value) > 80 and value.count(".") >= 2 and re.match(r"^[A-Za-z0-9_=.-]+$", value):
            return "<redacted-token-like-string>"
        return value
    return value


def preview(value: Any, *, limit: int = 1200) -> str:
    if value is None:
        return ""
    if isinstance(value, (dict, list)):
        text = json.dumps(sanitize(value), ensure_ascii=False, sort_keys=True)
    else:
        text = str(sanitize(value))
    text = text.replace("\x00", "")
    return text if len(text) <= limit else f"{text[:limit]}...<truncated {len(text) - limit} chars>"


@dataclass
class ApiCall:
    sequence: int
    started_at: str
    surface: str
    label: str
    method: str
    url: str
    status_code: int | None
    ok: bool
    duration_ms: int
    request_bytes: int
    response_bytes: int
    correlation_id: str | None = None
    error: str | None = None
    request_preview: str = ""
    response_preview: str = ""

    def as_dict(self) -> dict[str, Any]:
        return {
            "sequence": self.sequence,
            "started_at": self.started_at,
            "surface": self.surface,
            "label": self.label,
            "method": self.method,
            "url": redact_url(self.url),
            "status_code": self.status_code,
            "ok": self.ok,
            "duration_ms": self.duration_ms,
            "request_bytes": self.request_bytes,
            "response_bytes": self.response_bytes,
            "correlation_id": self.correlation_id,
            "error": self.error,
            "request_preview": self.request_preview,
            "response_preview": self.response_preview,
        }


@dataclass
class HarnessState:
    run_id: str
    artifact_dir: Path
    api_calls: list[ApiCall] = field(default_factory=list)
    observations: list[dict[str, Any]] = field(default_factory=list)
    screenshots: list[dict[str, str]] = field(default_factory=list)
    project_id: str | None = None
    project_dir: str | None = None
    final_status: str = "running"
    failure: str | None = None


class Recorder:
    def __init__(self, state: HarnessState) -> None:
        self.state = state
        self.path = state.artifact_dir / "api_calls.jsonl"
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def append(self, call: ApiCall) -> None:
        self.state.api_calls.append(call)
        with self.path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(call.as_dict(), ensure_ascii=False) + "\n")

    def http(
        self,
        client: httpx.Client,
        *,
        surface: str,
        label: str,
        method: str,
        url: str,
        headers: dict[str, str] | None = None,
        json_body: Any = None,
        timeout: float = 30.0,
        capture_response: bool = True,
    ) -> tuple[httpx.Response | None, Any]:
        body_bytes = len(json.dumps(json_body).encode("utf-8")) if json_body is not None else 0
        started = utc_now()
        start = time.monotonic()
        response: httpx.Response | None = None
        payload: Any = None
        error: str | None = None
        response_text = ""
        try:
            request_headers = {
                "X-MW-Harness-Run": self.state.run_id,
                "X-Request-ID": f"{self.state.run_id}-{len(self.state.api_calls) + 1}",
                **(headers or {}),
            }
            response = client.request(
                method,
                url,
                headers=request_headers,
                json=json_body,
                timeout=timeout,
            )
            response_text = response.text if capture_response else ""
            if capture_response:
                try:
                    payload = response.json()
                except ValueError:
                    payload = None
        except Exception as exc:  # noqa: BLE001 - diagnostics must capture transport failures
            error = f"{type(exc).__name__}: {exc}"
        duration_ms = int((time.monotonic() - start) * 1000)
        call = ApiCall(
            sequence=len(self.state.api_calls) + 1,
            started_at=started,
            surface=surface,
            label=label,
            method=method.upper(),
            url=redact_url(url),
            status_code=response.status_code if response is not None else None,
            ok=bool(response is not None and response.is_success),
            duration_ms=duration_ms,
            request_bytes=body_bytes,
            response_bytes=len(response.content) if response is not None and capture_response else 0,
            correlation_id=response.headers.get("x-correlation-id") if response is not None else None,
            error=error,
            request_preview=preview(json_body),
            response_preview=preview(payload if payload is not None else response_text),
        )
        self.append(call)
        return response, payload

    def browser_fetch(self, result: dict[str, Any]) -> None:
        response_text = str(result.get("response_text") or "")
        request_body = result.get("request_body")
        call = ApiCall(
            sequence=len(self.state.api_calls) + 1,
            started_at=str(result.get("started_at") or utc_now()),
            surface="browser_fetch",
            label=str(result.get("label") or ""),
            method=str(result.get("method") or "GET").upper(),
            url=redact_url(str(result.get("url") or "")),
            status_code=int(result["status"]) if result.get("status") is not None else None,
            ok=bool(result.get("ok")),
            duration_ms=int(result.get("duration_ms") or 0),
            request_bytes=len(json.dumps(request_body).encode("utf-8")) if request_body is not None else 0,
            response_bytes=int(result.get("response_bytes") or len(response_text.encode("utf-8"))),
            correlation_id=result.get("correlation_id"),
            error=result.get("error"),
            request_preview=preview(request_body),
            response_preview=preview(result.get("response_json") if result.get("response_json") is not None else response_text),
        )
        self.append(call)


class RepBoxClient:
    def __init__(self, base_url: str, recorder: Recorder) -> None:
        self.base_url = base_url.rstrip("/")
        self.recorder = recorder
        self.client = httpx.Client()
        self.session_id: str | None = None

    def request(
        self,
        label: str,
        method: str,
        path: str,
        *,
        json_body: Any = None,
        timeout: float = 60.0,
        capture_response: bool = True,
    ) -> Any:
        response, payload = self.recorder.http(
            self.client,
            surface="repbox",
            label=label,
            method=method,
            url=f"{self.base_url}{path}",
            json_body=json_body,
            timeout=timeout,
            capture_response=capture_response,
        )
        if response is None:
            raise RuntimeError(f"REP-Box call failed: {label}")
        if not response.is_success:
            raise RuntimeError(f"REP-Box {label} returned {response.status_code}: {response.text[:500]}")
        return payload

    def log(self, message: str, **data: Any) -> None:
        body = {
            "source": "morpheus-local-ui-harness",
            "level": "info",
            "session_id": self.session_id,
            "message": message,
            "data": sanitize(data),
        }
        self.request("repbox operation log", "POST", "/operations/log", json_body=body, timeout=10)

    def create_session(self, name: str) -> str:
        payload = self.request(
            "create browser session",
            "POST",
            "/browser/sessions",
            json_body={"name": name, "viewport_width": 1440, "viewport_height": 900},
        )
        session_id = ((payload or {}).get("session") or {}).get("session_id")
        if not session_id:
            raise RuntimeError(f"REP-Box did not return a session id: {payload}")
        self.session_id = str(session_id)
        return self.session_id

    def close(self) -> None:
        if not self.session_id:
            return
        try:
            self.request("close browser session", "DELETE", f"/browser/sessions/{self.session_id}", timeout=10)
        finally:
            self.session_id = None

    def navigate(self, url: str, *, wait_until: str = "domcontentloaded", timeout_ms: int = 60000) -> Any:
        if not self.session_id:
            raise RuntimeError("browser session is not created")
        return self.request(
            "browser navigate",
            "POST",
            f"/browser/sessions/{self.session_id}/navigate",
            json_body={"url": url, "wait_until": wait_until, "timeout_ms": timeout_ms},
            timeout=max(10.0, timeout_ms / 1000 + 5),
        )

    def evaluate(self, label: str, script: str, *, timeout_ms: int = 60000) -> Any:
        if not self.session_id:
            raise RuntimeError("browser session is not created")
        payload = self.request(
            label,
            "POST",
            f"/browser/sessions/{self.session_id}/action",
            json_body={"action": "evaluate", "script": script, "timeout_ms": timeout_ms},
            timeout=max(10.0, timeout_ms / 1000 + 5),
        )
        return (payload or {}).get("result")

    def observe(self, label: str, *, full_page: bool = False) -> dict[str, Any]:
        if not self.session_id:
            raise RuntimeError("browser session is not created")
        payload = self.request(
            label,
            "POST",
            f"/browser/sessions/{self.session_id}/observe",
            json_body={
                "include_screenshot": True,
                "include_dom": True,
                "full_page": full_page,
                "max_elements": 250,
            },
            timeout=60,
        )
        return payload or {}


def save_observation(state: HarnessState, label: str, observation: dict[str, Any]) -> None:
    dom = observation.get("dom") if isinstance(observation.get("dom"), dict) else {}
    state.observations.append(
        {
            "label": label,
            "title": dom.get("title") or observation.get("title"),
            "url": dom.get("url") or observation.get("url"),
            "text_preview": preview(dom.get("text") or observation.get("text"), limit=1000),
        }
    )
    image64 = observation.get("screenshot_base64")
    if isinstance(image64, str) and image64:
        screenshot_dir = state.artifact_dir / "screenshots"
        screenshot_dir.mkdir(parents=True, exist_ok=True)
        safe_label = re.sub(r"[^A-Za-z0-9_.-]+", "_", label).strip("_") or "screenshot"
        path = screenshot_dir / f"{safe_label}.png"
        path.write_bytes(base64.b64decode(image64))
        state.screenshots.append({"label": label, "path": str(path.relative_to(state.artifact_dir))})


def fetch_script(calls: list[dict[str, Any]]) -> str:
    calls_json = json.dumps(calls)
    return f"""
(async () => {{
  const calls = {calls_json};
  const results = [];
  for (const call of calls) {{
    const startedAt = new Date().toISOString();
    const start = performance.now();
    let requestUrl = call.url;
    const headers = Object.assign({{}}, call.headers || {{}});
    if (call.json !== undefined && !headers['Content-Type']) headers['Content-Type'] = 'application/json';
    if (call.accessToken) {{
      headers['Authorization'] = `Bearer ${{call.accessToken}}`;
      try {{
        const parsed = new URL(call.url, window.location.origin);
        parsed.searchParams.set('access_token', call.accessToken);
        requestUrl = parsed.origin === window.location.origin
          ? `${{parsed.pathname}}${{parsed.search}}${{parsed.hash}}`
          : parsed.toString();
      }} catch (_err) {{}}
    }}
    let text = '';
    let jsonPayload = null;
    let status = null;
    let ok = false;
    let error = null;
    try {{
      const response = await fetch(requestUrl, {{
        method: call.method || 'GET',
        headers,
        body: call.json !== undefined ? JSON.stringify(call.json) : undefined,
      }});
      status = response.status;
      ok = response.ok;
      text = await response.text();
      try {{ jsonPayload = text ? JSON.parse(text) : null; }} catch (_err) {{}}
      results.push({{
        label: call.label,
        method: call.method || 'GET',
        url: requestUrl,
        status,
        ok,
        duration_ms: Math.round(performance.now() - start),
        started_at: startedAt,
        response_bytes: text.length,
        response_text: text.slice(0, 4000),
        response_json: jsonPayload,
        request_body: call.logBody === false ? undefined : call.json,
        correlation_id: response.headers.get('x-correlation-id'),
        error,
      }});
    }} catch (err) {{
      results.push({{
        label: call.label,
        method: call.method || 'GET',
        url: requestUrl,
        status,
        ok,
        duration_ms: Math.round(performance.now() - start),
        started_at: startedAt,
        response_bytes: text.length,
        response_text: text.slice(0, 4000),
        response_json: jsonPayload,
        request_body: call.logBody === false ? undefined : call.json,
        correlation_id: null,
        error: String(err),
      }});
    }}
  }}
  return results;
}})()
"""


def install_fetch_logger_script() -> str:
    return r"""
(() => {
  if (window.__mwHarnessFetchInstalled) return true;
  window.__mwHarnessFetchInstalled = true;
  window.__mwHarnessApiLog = [];
  const originalFetch = window.fetch.bind(window);
  window.fetch = async (input, init = {}) => {
    const startedAt = new Date().toISOString();
    const start = performance.now();
    const url = typeof input === 'string' ? input : (input && input.url) || '';
    const method = (init && init.method) || (input && input.method) || 'GET';
    const entry = { startedAt, method, url, status: null, ok: false, durationMs: null, error: null, responsePreview: '' };
    try {
      const response = await originalFetch(input, init);
      entry.status = response.status;
      entry.ok = response.ok;
      entry.durationMs = Math.round(performance.now() - start);
      try {
        const clone = response.clone();
        const contentType = clone.headers.get('content-type') || '';
        if (contentType.includes('application/json') || contentType.startsWith('text/')) {
          const text = await clone.text();
          entry.responsePreview = text.slice(0, 800);
        }
      } catch (_err) {}
      window.__mwHarnessApiLog.push(entry);
      return response;
    } catch (err) {
      entry.durationMs = Math.round(performance.now() - start);
      entry.error = String(err);
      window.__mwHarnessApiLog.push(entry);
      throw err;
    }
  };
  return true;
})()
"""


def browser_fetch(repbox: RepBoxClient, recorder: Recorder, calls: list[dict[str, Any]], *, timeout_ms: int = 60000) -> list[dict[str, Any]]:
    results = repbox.evaluate("browser fetch batch", fetch_script(calls), timeout_ms=timeout_ms)
    if not isinstance(results, list):
        raise RuntimeError(f"browser fetch did not return a list: {results!r}")
    for item in results:
        if isinstance(item, dict):
            recorder.browser_fetch(item)
    failures = [
        item for item in results if isinstance(item, dict) and (item.get("error") or not item.get("ok"))
    ]
    if failures:
        first = failures[0]
        raise RuntimeError(
            f"browser API call failed: {first.get('label')} status={first.get('status')} error={first.get('error')}"
        )
    return [item for item in results if isinstance(item, dict)]


def auth_session(env: dict[str, str], recorder: Recorder, client: httpx.Client) -> dict[str, Any]:
    supabase_url = first_env(env, "MORPHEUSWIRE_SUPABASE_URL", "VITE_SUPABASE_URL", "SUPABASE_URL").rstrip("/")
    anon_key = first_env(env, "MORPHEUSWIRE_SUPABASE_ANON_KEY", "VITE_SUPABASE_ANON_KEY", "SUPABASE_ANON_KEY")
    email = first_env(env, "MORPHEUSWIRE_DEV_USER_EMAIL", "DEV_USER_EMAIL", "TEST_USER_EMAIL")
    password = first_env(env, "MORPHEUSWIRE_DEV_USER_PASSWORD", "DEV_USER_PASSWORD", "TEST_USER_PASSWORD")
    missing = [
        name
        for name, value in {
            "SUPABASE_URL": supabase_url,
            "SUPABASE_ANON_KEY": anon_key,
            "MORPHEUSWIRE_DEV_USER_EMAIL": email,
            "MORPHEUSWIRE_DEV_USER_PASSWORD": password,
        }.items()
        if not value
    ]
    if missing:
        raise RuntimeError(f"Missing required Central+Keys values: {', '.join(missing)}")

    response, _payload = recorder.http(
        client,
        surface="supabase_auth",
        label="password auth",
        method="POST",
        url=f"{supabase_url}/auth/v1/token?grant_type=password",
        headers={"apikey": anon_key, "Content-Type": "application/json"},
        json_body={"email": email, "password": password},
        timeout=30,
        capture_response=False,
    )
    if response is None or not response.is_success:
        detail = response.text[:500] if response is not None else "transport error"
        raise RuntimeError(f"Supabase auth failed: {detail}")
    session = response.json()
    project_ref = supabase_url.split("//", 1)[-1].split(".", 1)[0]
    session["__storage_key"] = f"sb-{project_ref}-auth-token"
    return session


def wait_for_job(
    repbox: RepBoxClient,
    recorder: Recorder,
    *,
    project_id: str,
    job_id: str,
    access_token: str,
    timeout_seconds: int,
    poll_seconds: float,
) -> dict[str, Any]:
    deadline = time.monotonic() + timeout_seconds
    latest_worker: dict[str, Any] | None = None
    while time.monotonic() < deadline:
        results = browser_fetch(
            repbox,
            recorder,
            [
                {
                    "label": f"poll workers {job_id}",
                    "method": "GET",
                    "url": f"/runtime/{project_id}/api/projects/{project_id}/workers",
                    "accessToken": access_token,
                    "logBody": False,
                },
                {
                    "label": f"poll workspace {job_id}",
                    "method": "GET",
                    "url": f"/runtime/{project_id}/api/projects/{project_id}/workspace",
                    "accessToken": access_token,
                    "logBody": False,
                },
            ],
            timeout_ms=60000,
        )
        workers_payload = results[0].get("response_json")
        workers = workers_payload if isinstance(workers_payload, list) else []
        latest_worker = next((item for item in workers if str(item.get("id") or "") == job_id), None)
        if latest_worker:
            status = str(latest_worker.get("status") or "").strip().lower()
            if status == "complete":
                return latest_worker
            if status in TERMINAL_ERROR_STATES:
                raise RuntimeError(f"Worker {job_id} ended with {status}: {latest_worker.get('message')}")
        time.sleep(poll_seconds)
    raise RuntimeError(f"Timed out waiting for {job_id}; latest={latest_worker}")


def _container_project_root(path: Path) -> bool:
    return path.as_posix().startswith("/data/projects")


def local_project_dir(
    env: dict[str, str],
    session: dict[str, Any],
    project_id: str,
    artifact_root: Path = DEFAULT_ARTIFACT_ROOT,
) -> Path | None:
    root = first_env(env, "SCREENWIRE_PROJECTS_ROOT")
    local_root = first_env(env, "SCREENWIRE_LOCAL_PROJECTS_ROOT", "SCREENWIRE_HOST_PROJECTS_ROOT")
    user = session.get("user") if isinstance(session.get("user"), dict) else {}
    user_id = str(user.get("id") or "").strip()
    if not user_id:
        return None

    candidates: list[Path] = []
    if local_root:
        candidates.append(Path(local_root) / user_id / project_id)
    if root:
        env_candidate = Path(root) / user_id / project_id
        if not _container_project_root(Path(root)):
            candidates.append(env_candidate)
    candidates.append(artifact_root / "runtime" / "projects" / user_id / project_id)
    if root and _container_project_root(Path(root)):
        candidates.append(Path(root) / user_id / project_id)

    deduped: list[Path] = []
    seen: set[str] = set()
    for candidate in candidates:
        key = str(candidate)
        if key not in seen:
            deduped.append(candidate)
            seen.add(key)
    for candidate in deduped:
        if candidate.exists():
            return candidate
    return deduped[0] if deduped else None


def _usage_int(row: dict[str, Any], key: str) -> int:
    try:
        return max(0, int(row.get(key) or 0))
    except (TypeError, ValueError):
        return 0


def _usage_float(row: dict[str, Any], key: str) -> float:
    try:
        return max(0.0, float(row.get(key) or 0.0))
    except (TypeError, ValueError):
        return 0.0


def _empty_usage_bucket(**labels: Any) -> dict[str, Any]:
    return {
        **labels,
        "calls": 0,
        "input_tokens": 0,
        "output_tokens": 0,
        "reasoning_tokens": 0,
        "cached_input_tokens": 0,
        "total_tokens": 0,
        "input_cost_usd": 0.0,
        "output_cost_usd": 0.0,
        "reasoning_cost_usd": 0.0,
        "cached_input_cost_usd": 0.0,
        "per_call_cost_usd": 0.0,
        "estimated_cost_usd": 0.0,
    }


def _add_usage(bucket: dict[str, Any], row: dict[str, Any]) -> None:
    input_tokens = _usage_int(row, "input_tokens")
    output_tokens = _usage_int(row, "output_tokens")
    reasoning_tokens = _usage_int(row, "reasoning_tokens")
    cached_input_tokens = _usage_int(row, "cached_input_tokens")
    bucket["calls"] += 1
    bucket["input_tokens"] += input_tokens
    bucket["output_tokens"] += output_tokens
    bucket["reasoning_tokens"] += reasoning_tokens
    bucket["cached_input_tokens"] += cached_input_tokens
    bucket["total_tokens"] += input_tokens + output_tokens + reasoning_tokens
    for key in (
        "input_cost_usd",
        "output_cost_usd",
        "reasoning_cost_usd",
        "cached_input_cost_usd",
        "per_call_cost_usd",
    ):
        bucket[key] = round(float(bucket.get(key) or 0.0) + _usage_float(row, key), 6)
    bucket["estimated_cost_usd"] = round(
        float(bucket["estimated_cost_usd"]) + _usage_float(row, "estimated_cost_usd"),
        6,
    )


def _usage_cost_components(payload: dict[str, Any], row: dict[str, Any]) -> dict[str, float]:
    provider = str(payload.get("provider") or row.get("provider") or "").lower()
    model = str(payload.get("model") or row.get("model") or "")
    rate = FALLBACK_PRICING.get((provider, model)) if isinstance(FALLBACK_PRICING, dict) else None
    input_cost = _usage_float(payload, "input_cost_usd")
    output_cost = _usage_float(payload, "output_cost_usd")
    reasoning_cost = _usage_float(payload, "reasoning_cost_usd")
    cached_cost = _usage_float(payload, "cached_input_cost_usd")
    per_call_cost = _usage_float(payload, "per_call_cost_usd")
    if rate is not None:
        uncached_input_tokens = max(0, row["input_tokens"] - row["cached_input_tokens"])
        input_cost = input_cost or uncached_input_tokens * float(getattr(rate, "input_per_1m_usd", 0.0)) / 1_000_000.0
        output_cost = output_cost or row["output_tokens"] * float(getattr(rate, "output_per_1m_usd", 0.0)) / 1_000_000.0
        reasoning_cost = (
            reasoning_cost
            or row["reasoning_tokens"] * float(getattr(rate, "reasoning_per_1m_usd", 0.0)) / 1_000_000.0
        )
        cached_cost = (
            cached_cost
            or row["cached_input_tokens"] * float(getattr(rate, "cached_input_per_1m_usd", 0.0)) / 1_000_000.0
        )
        per_call_cost = per_call_cost or float(getattr(rate, "per_call_usd", 0.0))
    estimated = _usage_float(payload, "estimated_cost_usd")
    calculated = input_cost + output_cost + reasoning_cost + cached_cost + per_call_cost
    return {
        "input_cost_usd": round(input_cost, 6),
        "output_cost_usd": round(output_cost, 6),
        "reasoning_cost_usd": round(reasoning_cost, 6),
        "cached_input_cost_usd": round(cached_cost, 6),
        "per_call_cost_usd": round(per_call_cost, 6),
        "estimated_cost_usd": round(estimated or calculated, 6),
    }


def _usage_rows_from_log(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    if not path.exists():
        return rows
    for raw in path.read_text(encoding="utf-8").splitlines():
        if not raw.strip():
            continue
        try:
            payload = json.loads(raw)
        except json.JSONDecodeError:
            continue
        if not isinstance(payload, dict):
            continue
        metadata = payload.get("metadata") if isinstance(payload.get("metadata"), dict) else {}
        item_id = str(metadata.get("item_id") or "").strip()
        frame_id = str(metadata.get("frame_id") or "").strip()
        if not frame_id and item_id.startswith("f_"):
            frame_id = item_id
        row = {
            "timestamp": payload.get("timestamp"),
            "provider": payload.get("provider") or "",
            "model": payload.get("model") or "",
            "request_kind": payload.get("request_kind") or "",
            "phase": str(metadata.get("phase") or "unknown"),
            "round": str(metadata.get("round") or metadata.get("round_id") or "n/a"),
            "frame_id": frame_id,
            "beat_id": str(metadata.get("beat_id") or ""),
            "item_id": item_id,
            "agent_name": str(metadata.get("agent_name") or metadata.get("handler") or ""),
            "usage_source": str(metadata.get("usage_source") or "unknown"),
            "input_tokens": _usage_int(payload, "input_tokens"),
            "output_tokens": _usage_int(payload, "output_tokens"),
            "reasoning_tokens": _usage_int(payload, "reasoning_tokens"),
            "cached_input_tokens": _usage_int(payload, "cached_input_tokens"),
        }
        row["total_tokens"] = row["input_tokens"] + row["output_tokens"] + row["reasoning_tokens"]
        row.update(_usage_cost_components(payload, row))
        rows.append(row)
    return rows


def token_usage_summary(project_dir: Path | None) -> dict[str, Any]:
    if project_dir is None:
        return {"available": False, "reason": "project dir unavailable"}
    path = project_dir / "logs" / "token_usage.jsonl"
    rows = _usage_rows_from_log(path)
    totals = _empty_usage_bucket()
    by_phase: dict[str, dict[str, Any]] = {}
    by_round: dict[tuple[str, str], dict[str, Any]] = {}
    by_frame: dict[str, dict[str, Any]] = {}
    by_call_site: dict[tuple[str, str, str, str], dict[str, Any]] = {}
    for row in rows:
        _add_usage(totals, row)
        phase = str(row["phase"])
        round_id = str(row["round"])
        frame_id = str(row["frame_id"] or "n/a")
        agent = str(row["agent_name"] or "unknown")
        by_phase.setdefault(phase, _empty_usage_bucket(phase=phase))
        _add_usage(by_phase[phase], row)
        round_key = (phase, round_id)
        by_round.setdefault(round_key, _empty_usage_bucket(phase=phase, round=round_id))
        _add_usage(by_round[round_key], row)
        by_frame.setdefault(frame_id, _empty_usage_bucket(frame_id=frame_id))
        _add_usage(by_frame[frame_id], row)
        call_key = (phase, round_id, frame_id, agent)
        by_call_site.setdefault(
            call_key,
            _empty_usage_bucket(phase=phase, round=round_id, frame_id=frame_id, agent_name=agent),
        )
        _add_usage(by_call_site[call_key], row)
    return {
        "available": path.exists(),
        "path": str(path.relative_to(project_dir)) if path.exists() else "logs/token_usage.jsonl",
        "record_count": len(rows),
        "totals": totals,
        "by_phase": sorted(by_phase.values(), key=lambda item: str(item.get("phase"))),
        "by_round": sorted(by_round.values(), key=lambda item: (str(item.get("phase")), str(item.get("round")))),
        "by_frame": sorted(by_frame.values(), key=lambda item: str(item.get("frame_id"))),
        "by_phase_round_frame": sorted(
            by_call_site.values(),
            key=lambda item: (
                str(item.get("phase")),
                str(item.get("round")),
                str(item.get("frame_id")),
                str(item.get("agent_name")),
            ),
        ),
        "calls": rows,
    }


def artifact_summary(project_dir: Path | None) -> dict[str, Any]:
    if project_dir is None:
        return {"available": False, "reason": "SCREENWIRE_PROJECTS_ROOT or user id unavailable"}
    summary: dict[str, Any] = {
        "available": project_dir.exists(),
        "project_dir": str(project_dir),
        "files": {},
        "unexpected_audit_artifacts": [],
    }
    if not project_dir.exists():
        return summary
    for label, rel in {
        "source_index": "source_files/source.index.json",
        "graph": "graph/narrative_graph.json",
        "reference_manifest": "morpheus/reference_manifest.json",
        "manifest": "project_manifest.json",
        "token_usage": "logs/token_usage.jsonl",
    }.items():
        path = project_dir / rel
        summary["files"][label] = {"path": rel, "exists": path.exists(), "bytes": path.stat().st_size if path.exists() else 0}
    for path in project_dir.rglob("*"):
        if not path.is_file():
            continue
        rel = path.relative_to(project_dir).as_posix()
        low = rel.lower()
        if ("audit" in low or "validator" in low or "inspection" in low) and ("reference" in low or "phase_4" in low):
            summary["unexpected_audit_artifacts"].append(rel)
    manifest_path = project_dir / "project_manifest.json"
    if manifest_path.exists():
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            phases = manifest.get("phases") if isinstance(manifest.get("phases"), dict) else {}
            summary["phase_statuses"] = {
                key: (value or {}).get("status")
                for key, value in sorted(phases.items())
                if str(key).startswith("phase_")
            }
        except Exception as exc:  # noqa: BLE001
            summary["manifest_error"] = f"{type(exc).__name__}: {exc}"
    summary["token_usage"] = token_usage_summary(project_dir)
    return summary


def copy_project_diagnostics(project_dir: Path | None, artifact_dir: Path) -> list[str]:
    if project_dir is None or not project_dir.exists():
        return []
    target_root = artifact_dir / "project_artifacts"
    copied: list[str] = []
    candidates = [
        project_dir / "project_manifest.json",
        project_dir / "source_files" / "source.index.json",
        project_dir / "graph" / "dsl_preamble.txt",
        project_dir / "graph" / "narrative_graph.json",
    ]
    morpheus_dir = project_dir / "morpheus"
    if morpheus_dir.exists():
        candidates.extend(path for path in morpheus_dir.rglob("*") if path.is_file())
    for source in candidates:
        if not source.exists() or not source.is_file():
            continue
        rel = source.relative_to(project_dir)
        destination = target_root / rel
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, destination)
        copied.append(destination.relative_to(artifact_dir).as_posix())
    return copied


def write_json_report(state: HarnessState, config: dict[str, Any], artifacts: dict[str, Any]) -> Path:
    payload = {
        "run_id": state.run_id,
        "status": state.final_status,
        "failure": state.failure,
        "project_id": state.project_id,
        "project_dir": state.project_dir,
        "config": sanitize(config),
        "api_calls": [call.as_dict() for call in state.api_calls],
        "observations": state.observations,
        "screenshots": state.screenshots,
        "artifacts": artifacts,
        "token_usage": artifacts.get("token_usage") if isinstance(artifacts, dict) else None,
    }
    path = state.artifact_dir / "report.json"
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    return path


def path_label(url: str) -> str:
    parts = urlsplit(url)
    return parts.path + (f"?{parts.query}" if parts.query else "")


def write_html_report(state: HarnessState, config: dict[str, Any], artifacts: dict[str, Any]) -> Path:
    ok_calls = sum(1 for call in state.api_calls if call.ok)
    failed_calls = len(state.api_calls) - ok_calls
    token_usage = artifacts.get("token_usage") if isinstance(artifacts.get("token_usage"), dict) else {}
    token_totals = token_usage.get("totals") if isinstance(token_usage.get("totals"), dict) else {}
    rows = []
    for call in state.api_calls:
        status = call.status_code if call.status_code is not None else "ERR"
        rows.append(
            "<tr>"
            f"<td>{call.sequence}</td>"
            f"<td>{html.escape(call.surface)}</td>"
            f"<td>{html.escape(call.label)}</td>"
            f"<td>{html.escape(call.method)}</td>"
            f"<td>{html.escape(path_label(call.url) or call.url)}</td>"
            f"<td class=\"{'ok' if call.ok else 'bad'}\">{html.escape(str(status))}</td>"
            f"<td>{call.duration_ms}</td>"
            f"<td>{html.escape(call.correlation_id or '')}</td>"
            f"<td>{html.escape(call.error or '')}</td>"
            "</tr>"
        )
    obs_rows = []
    for obs in state.observations:
        obs_rows.append(
            "<tr>"
            f"<td>{html.escape(str(obs.get('label') or ''))}</td>"
            f"<td>{html.escape(str(obs.get('title') or ''))}</td>"
            f"<td>{html.escape(str(obs.get('url') or ''))}</td>"
            f"<td>{html.escape(str(obs.get('text_preview') or ''))}</td>"
            "</tr>"
        )
    artifact_rows = []
    for label, info in (artifacts.get("files") or {}).items():
        artifact_rows.append(
            "<tr>"
            f"<td>{html.escape(str(label))}</td>"
            f"<td>{html.escape(str(info.get('path') or ''))}</td>"
            f"<td class=\"{'ok' if info.get('exists') else 'bad'}\">{html.escape(str(info.get('exists')))}</td>"
            f"<td>{html.escape(str(info.get('bytes') or 0))}</td>"
            "</tr>"
        )
    screenshot_blocks = []
    for shot in state.screenshots[:4]:
        screenshot_blocks.append(
            f"<figure><img src=\"{html.escape(shot['path'])}\" alt=\"{html.escape(shot['label'])}\">"
            f"<figcaption>{html.escape(shot['label'])}</figcaption></figure>"
        )
    audit_items = "".join(
        f"<li>{html.escape(item)}</li>" for item in artifacts.get("unexpected_audit_artifacts", [])
    ) or "<li>None detected</li>"

    def token_row(item: dict[str, Any], columns: list[str]) -> str:
        cells = []
        for column in columns:
            value = item.get(column, "")
            if column.endswith("_cost_usd") or column == "estimated_cost_usd":
                try:
                    value = f"${float(value or 0):.6f}"
                except (TypeError, ValueError):
                    value = "$0.000000"
            elif column.endswith("tokens") or column == "calls":
                try:
                    value = f"{int(value or 0):,}"
                except (TypeError, ValueError):
                    value = "0"
            cells.append(f"<td>{html.escape(str(value))}</td>")
        return "<tr>" + "".join(cells) + "</tr>"

    token_columns = [
        "phase",
        "round",
        "frame_id",
        "agent_name",
        "calls",
        "input_tokens",
        "cached_input_tokens",
        "output_tokens",
        "reasoning_tokens",
        "total_tokens",
        "input_cost_usd",
        "cached_input_cost_usd",
        "output_cost_usd",
        "reasoning_cost_usd",
        "estimated_cost_usd",
    ]
    phase_columns = [
        "phase",
        "calls",
        "input_tokens",
        "cached_input_tokens",
        "output_tokens",
        "reasoning_tokens",
        "total_tokens",
        "input_cost_usd",
        "cached_input_cost_usd",
        "output_cost_usd",
        "reasoning_cost_usd",
        "estimated_cost_usd",
    ]
    phase_rows = "".join(token_row(item, phase_columns) for item in token_usage.get("by_phase", []))
    token_rows = "".join(
        token_row(item, token_columns)
        for item in (token_usage.get("by_phase_round_frame") or [])[:120]
    )
    if not phase_rows:
        phase_rows = "<tr><td colspan=\"12\">No local token usage rows were captured.</td></tr>"
    if not token_rows:
        token_rows = "<tr><td colspan=\"15\">No local token usage rows were captured.</td></tr>"
    html_text = f"""<!doctype html>
<html>
<head>
  <meta charset="utf-8">
  <title>Morpheus Local UI Pipeline Harness {html.escape(state.run_id)}</title>
  <style>
    @page {{ size: Letter; margin: 0; }}
    body {{ margin: 0; background: #e5e7eb; color: #111827; font: 11px/1.35 Arial, sans-serif; }}
    .page {{ width: 8.5in; min-height: 11in; margin: 18px auto; padding: .45in; box-sizing: border-box; background: white; box-shadow: 0 10px 28px rgba(15,23,42,.18); }}
    h1 {{ margin: 0 0 8px; font-size: 22px; letter-spacing: 0; }}
    h2 {{ margin: 18px 0 6px; font-size: 14px; }}
    .meta {{ display: grid; grid-template-columns: repeat(4, 1fr); gap: 8px; margin: 12px 0; }}
    .metric {{ border: 1px solid #d1d5db; border-radius: 6px; padding: 8px; }}
    .metric b {{ display: block; font-size: 16px; }}
    .ok {{ color: #166534; font-weight: 700; }}
    .bad {{ color: #991b1b; font-weight: 700; }}
    table {{ width: 100%; border-collapse: collapse; table-layout: fixed; }}
    th, td {{ border: 1px solid #d1d5db; padding: 4px 5px; vertical-align: top; word-break: break-word; }}
    th {{ background: #f3f4f6; text-align: left; }}
    .api th:nth-child(1), .api td:nth-child(1) {{ width: 26px; }}
    .api th:nth-child(2), .api td:nth-child(2) {{ width: 70px; }}
    .api th:nth-child(4), .api td:nth-child(4) {{ width: 42px; }}
    .api th:nth-child(6), .api td:nth-child(6) {{ width: 46px; }}
    .api th:nth-child(7), .api td:nth-child(7) {{ width: 44px; }}
    .tokens th:nth-child(1), .tokens td:nth-child(1) {{ width: 44px; }}
    .tokens th:nth-child(2), .tokens td:nth-child(2) {{ width: 42px; }}
    .tokens th:nth-child(3), .tokens td:nth-child(3) {{ width: 52px; }}
    .tokens th:nth-child(5), .tokens td:nth-child(5) {{ width: 42px; }}
    .shots {{ display: grid; grid-template-columns: 1fr 1fr; gap: 10px; }}
    figure {{ margin: 0; border: 1px solid #d1d5db; padding: 6px; }}
    img {{ width: 100%; height: auto; display: block; }}
    figcaption {{ margin-top: 4px; color: #4b5563; }}
    pre {{ white-space: pre-wrap; word-break: break-word; border: 1px solid #d1d5db; padding: 8px; background: #f9fafb; }}
    @media print {{ body {{ background: white; }} .page {{ margin: 0; box-shadow: none; page-break-after: always; }} }}
  </style>
</head>
<body>
  <section class="page">
    <h1>Morpheus Local UI Pipeline Harness</h1>
    <div>Run <b>{html.escape(state.run_id)}</b> · status <b class="{'ok' if state.final_status == 'passed' else 'bad'}">{html.escape(state.final_status)}</b></div>
    <div class="meta">
      <div class="metric">API calls<b>{len(state.api_calls)}</b></div>
      <div class="metric">Passed calls<b class="ok">{ok_calls}</b></div>
      <div class="metric">Failed calls<b class="bad">{failed_calls}</b></div>
      <div class="metric">Project<b>{html.escape(state.project_id or 'n/a')}</b></div>
      <div class="metric">Token cost<b>${float(token_totals.get('estimated_cost_usd') or 0):.6f}</b></div>
      <div class="metric">Input tokens<b>{int(token_totals.get('input_tokens') or 0):,}</b></div>
      <div class="metric">Output tokens<b>{int(token_totals.get('output_tokens') or 0):,}</b></div>
      <div class="metric">Token calls<b>{int(token_totals.get('calls') or 0):,}</b></div>
    </div>
    <h2>Local Targets</h2>
    <pre>{html.escape(json.dumps(sanitize(config), indent=2))}</pre>
    <h2>API Call Table</h2>
    <table class="api">
      <thead><tr><th>#</th><th>Surface</th><th>Label</th><th>Verb</th><th>Path</th><th>Status</th><th>ms</th><th>cid</th><th>Error</th></tr></thead>
      <tbody>{''.join(rows)}</tbody>
    </table>
  </section>
  <section class="page">
    <h1>Token Cost Diagnostics</h1>
    <div>Source: <b>{html.escape(str(token_usage.get('path') or 'logs/token_usage.jsonl'))}</b> · rows <b>{int(token_usage.get('record_count') or 0):,}</b></div>
    <h2>By Phase</h2>
    <table class="tokens">
        <thead><tr><th>Phase</th><th>Calls</th><th>Input</th><th>Cached</th><th>Output</th><th>Reasoning</th><th>Total</th><th>Input $</th><th>Cached $</th><th>Output $</th><th>Reason $</th><th>Cost</th></tr></thead>
      <tbody>{phase_rows}</tbody>
    </table>
    <h2>By Phase / Round / Frame / Agent</h2>
    <table class="tokens">
      <thead><tr><th>Phase</th><th>Round</th><th>Frame</th><th>Agent</th><th>Calls</th><th>Input</th><th>Cached</th><th>Output</th><th>Reasoning</th><th>Total</th><th>Input $</th><th>Cached $</th><th>Output $</th><th>Reason $</th><th>Cost</th></tr></thead>
      <tbody>{token_rows}</tbody>
    </table>
  </section>
  <section class="page">
    <h1>Visual And Artifact Diagnostics</h1>
    <h2>REP-Box Observations</h2>
    <table>
      <thead><tr><th>Label</th><th>Title</th><th>URL</th><th>Text Preview</th></tr></thead>
      <tbody>{''.join(obs_rows)}</tbody>
    </table>
    <h2>Generated Artifacts</h2>
    <table>
      <thead><tr><th>Artifact</th><th>Path</th><th>Exists</th><th>Bytes</th></tr></thead>
      <tbody>{''.join(artifact_rows)}</tbody>
    </table>
    <h2>Reference Audit/Validator Artifacts</h2>
    <ul>{audit_items}</ul>
    <h2>Screenshots</h2>
    <div class="shots">{''.join(screenshot_blocks)}</div>
  </section>
</body>
</html>
"""
    path = state.artifact_dir / "report.html"
    path.write_text(html_text, encoding="utf-8")
    return path


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--central-env", type=Path, default=DEFAULT_CENTRAL_ENV)
    parser.add_argument("--artifact-root", type=Path, default=DEFAULT_ARTIFACT_ROOT)
    parser.add_argument("--frontend-url", default="http://localhost:5173")
    parser.add_argument("--frontend-browser-url", default="")
    parser.add_argument("--gateway-url", default="http://localhost:3000")
    parser.add_argument("--repbox-url", default=os.getenv("REPBOX_URL") or "http://localhost:8000")
    parser.add_argument("--project-name", default="")
    parser.add_argument("--timeout-seconds", type=int, default=1800)
    parser.add_argument("--poll-seconds", type=float, default=5.0)
    parser.add_argument("--skip-pipeline", action="store_true")
    parser.add_argument("--cleanup-project", action="store_true")
    parser.add_argument(
        "--source-text",
        default=(
            "A two-shot micro scene: a cartographer enters a quiet archive, finds a glowing rail map, "
            "and realizes the city has moved overnight."
        ),
    )
    return parser


def run(args: argparse.Namespace) -> HarnessState:
    run_id = datetime.now().strftime("%Y%m%dT%H%M%SZ") + "-" + uuid.uuid4().hex[:8]
    artifact_dir = args.artifact_root / run_id
    artifact_dir.mkdir(parents=True, exist_ok=True)
    state = HarnessState(run_id=run_id, artifact_dir=artifact_dir)
    recorder = Recorder(state)
    env = merged_env(args.central_env)
    frontend_browser_url = args.frontend_browser_url or browser_local_url(args.frontend_url)
    config = {
        "local_only": True,
        "central_env": str(args.central_env),
        "artifact_dir": str(artifact_dir),
        "frontend_url": args.frontend_url,
        "frontend_browser_url": frontend_browser_url,
        "gateway_url": args.gateway_url,
        "repbox_url": args.repbox_url,
        "skip_pipeline": args.skip_pipeline,
        "cleanup_project": args.cleanup_project,
        "force_local_pipeline_env": os.getenv("SCREENWIRE_FORCE_LOCAL_PIPELINE", ""),
    }
    client = httpx.Client()
    repbox = RepBoxClient(args.repbox_url, recorder)
    artifacts: dict[str, Any] = {}
    session: dict[str, Any] | None = None
    try:
        recorder.http(client, surface="gateway", label="gateway health", method="GET", url=f"{args.gateway_url.rstrip('/')}/health", timeout=10)
        recorder.http(client, surface="frontend", label="vite document", method="GET", url=args.frontend_url, timeout=10)
        repbox.request("repbox health", "GET", "/health", timeout=10)
        repbox.request(
            "baseline analyze ui",
            "POST",
            "/analyze_ui",
            json_body={
                "url": frontend_browser_url,
                "include_console": True,
                "include_network": True,
                "include_performance": True,
                "wait_until": "domcontentloaded",
            },
            timeout=90,
        )
        session = auth_session(env, recorder, client)
        access_token = str(session.get("access_token") or "")
        if not access_token:
            raise RuntimeError("Supabase auth response did not include access_token")

        repbox.create_session(f"morpheus-local-ui-{run_id}")
        repbox.log("Starting Morpheus local UI harness", run_id=run_id)
        repbox.navigate(frontend_browser_url, wait_until="domcontentloaded")
        storage_key = session.pop("__storage_key")
        repbox.evaluate(
            "install supabase session",
            (
                "(() => {"
                f"window.localStorage.setItem({json.dumps(storage_key)}, {json.dumps(json.dumps(session))});"
                "return true;"
                "})()"
            ),
        )
        repbox.evaluate("install fetch logger", install_fetch_logger_script())
        repbox.navigate(frontend_browser_url, wait_until="domcontentloaded")
        save_observation(state, "authenticated_home", repbox.observe("observe authenticated home"))

        project_name = args.project_name or f"MW Local Harness {run_id}"
        create_results = browser_fetch(
            repbox,
            recorder,
            [
                {
                    "label": "create fresh project",
                    "method": "POST",
                    "url": "/bridge/projects",
                    "accessToken": access_token,
                    "json": {
                        "name": project_name,
                        "description": "Local-only harness project for Stage 1-4 pipeline diagnostics.",
                        "creativityLevel": "strict",
                        "frameBudget": "1",
                        "mediaStyle": "live_clear",
                    },
                }
            ],
            timeout_ms=120000,
        )
        created = create_results[0].get("response_json") or {}
        project_id = str(created.get("id") or created.get("projectId") or "").strip()
        if not project_id:
            raise RuntimeError(f"create project response did not include an id: {created}")
        state.project_id = project_id
        project_dir = local_project_dir(env, session, project_id, args.artifact_root)
        state.project_dir = str(project_dir) if project_dir else None

        browser_fetch(
            repbox,
            recorder,
            [
                {
                    "label": "select fresh project runtime",
                    "method": "POST",
                    "url": f"/bridge/projects/{project_id}/select",
                    "accessToken": access_token,
                    "logBody": False,
                },
                {
                    "label": "set tiny source concept",
                    "method": "POST",
                    "url": f"/runtime/{project_id}/api/projects/{project_id}/concept",
                    "accessToken": access_token,
                    "json": {
                        "sourceText": args.source_text,
                        "mediaStyle": "live_clear",
                        "frameCount": "1",
                        "creativityLevel": "strict",
                    },
                },
                {
                    "label": "workspace after concept",
                    "method": "GET",
                    "url": f"/runtime/{project_id}/api/projects/{project_id}/workspace",
                    "accessToken": access_token,
                    "logBody": False,
                },
            ],
            timeout_ms=120000,
        )

        if not args.skip_pipeline:
            browser_fetch(
                repbox,
                recorder,
                [
                    {
                        "label": "start phase 1 outline",
                        "method": "POST",
                        "url": f"/runtime/{project_id}/api/projects/{project_id}/skeleton/generate",
                        "accessToken": access_token,
                        "logBody": False,
                    }
                ],
                timeout_ms=120000,
            )
            wait_for_job(
                repbox,
                recorder,
                project_id=project_id,
                job_id="skeleton_generation",
                access_token=access_token,
                timeout_seconds=args.timeout_seconds,
                poll_seconds=args.poll_seconds,
            )
            browser_fetch(
                repbox,
                recorder,
                [
                    {
                        "label": "approve skeleton and start phases 2-3",
                        "method": "POST",
                        "url": f"/runtime/{project_id}/api/projects/{project_id}/approve",
                        "accessToken": access_token,
                        "json": {"gate": "skeleton"},
                    }
                ],
                timeout_ms=120000,
            )
            wait_for_job(
                repbox,
                recorder,
                project_id=project_id,
                job_id="preproduction_build",
                access_token=access_token,
                timeout_seconds=args.timeout_seconds,
                poll_seconds=args.poll_seconds,
            )
            browser_fetch(
                repbox,
                recorder,
                [
                    {
                        "label": "approve pre-assets and start phase 4",
                        "method": "POST",
                        "url": f"/runtime/{project_id}/api/projects/{project_id}/approve",
                        "accessToken": access_token,
                        "json": {"gate": "pre_assets"},
                    }
                ],
                timeout_ms=120000,
            )
            wait_for_job(
                repbox,
                recorder,
                project_id=project_id,
                job_id="reference_build",
                access_token=access_token,
                timeout_seconds=args.timeout_seconds,
                poll_seconds=args.poll_seconds,
            )

        repbox.navigate(f"{frontend_browser_url.rstrip('/')}/?project={project_id}", wait_until="domcontentloaded")
        save_observation(state, "final_project_view", repbox.observe("observe final project view", full_page=False))
        browser_api_log = repbox.evaluate("collect browser fetch log", "window.__mwHarnessApiLog || []", timeout_ms=10000)
        (artifact_dir / "browser_fetch_log.json").write_text(
            json.dumps(sanitize(browser_api_log), indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        artifacts = artifact_summary(project_dir)
        token_log = project_dir / "logs" / "token_usage.jsonl" if project_dir else None
        if token_log is not None and token_log.exists():
            copied = artifact_dir / "token_usage.jsonl"
            copied.write_bytes(token_log.read_bytes())
            if isinstance(artifacts.get("token_usage"), dict):
                artifacts["token_usage"]["artifact_copy"] = copied.name
        copied_project_files = copy_project_diagnostics(project_dir, artifact_dir)
        if copied_project_files:
            artifacts["project_artifact_copies"] = copied_project_files
        state.final_status = "passed"
    except Exception as exc:  # noqa: BLE001 - final report should be written on every failure
        state.final_status = "failed"
        state.failure = f"{type(exc).__name__}: {exc}"
        artifacts = artifact_summary(Path(state.project_dir) if state.project_dir else None)
        token_log = Path(state.project_dir) / "logs" / "token_usage.jsonl" if state.project_dir else None
        if token_log is not None and token_log.exists():
            copied = artifact_dir / "token_usage.jsonl"
            copied.write_bytes(token_log.read_bytes())
            if isinstance(artifacts.get("token_usage"), dict):
                artifacts["token_usage"]["artifact_copy"] = copied.name
        copied_project_files = copy_project_diagnostics(Path(state.project_dir) if state.project_dir else None, artifact_dir)
        if copied_project_files:
            artifacts["project_artifact_copies"] = copied_project_files
        raise
    finally:
        if args.cleanup_project and state.project_id:
            try:
                response, _payload = recorder.http(
                    client,
                    surface="gateway",
                    label="cleanup fresh project",
                    method="DELETE",
                    url=f"{args.gateway_url.rstrip('/')}/bridge/projects/{state.project_id}",
                    headers={"Authorization": f"Bearer {access_token}"} if "access_token" in locals() else {},
                    timeout=90,
                )
                if response is not None and response.is_success:
                    artifacts["cleanup"] = "deleted"
                else:
                    artifacts["cleanup"] = "failed"
            except Exception as cleanup_exc:  # noqa: BLE001
                artifacts["cleanup"] = f"failed: {cleanup_exc}"
        try:
            repbox.close()
        except Exception:
            pass
        write_json_report(state, config, artifacts)
        write_html_report(state, config, artifacts)
        client.close()
        repbox.client.close()
    return state


def main(argv: list[str] | None = None) -> int:
    args = build_arg_parser().parse_args(argv)
    try:
        state = run(args)
    except Exception as exc:  # noqa: BLE001
        print(f"[local-ui-harness] FAILED: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    print(f"[local-ui-harness] status={state.final_status}")
    print(f"[local-ui-harness] report={state.artifact_dir / 'report.html'}")
    print(f"[local-ui-harness] api_log={state.artifact_dir / 'api_calls.jsonl'}")
    return 0 if state.final_status == "passed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
