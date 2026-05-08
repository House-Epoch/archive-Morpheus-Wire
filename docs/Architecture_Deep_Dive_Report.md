# Morpheus Wire — Architecture Deep Dive Report

**Date:** 2026-05-08  
**Scope:** Full-stack production readiness, performance, egress, routing, and request/response handling  
**Codebase:** `houseepoch/morpheuse-wire` (main branch)

---

## 1. Executive Summary

### Overall Production Readiness Score: **6.5 / 10**

The codebase has strong foundations — RFC 7807 errors, security headers, correlation IDs, circuit breakers, structured logging, ASGI middleware, and solid auth patterns. However, several **critical gaps** remain that would cause real production incidents at scale.

### Top 5 Critical Issues

| # | Issue | Severity | Impact |
|---|-------|----------|--------|
| 1 | **Unbounded proxy timeout** (`timeout=None` on runtime proxy) | Critical | A slow/stuck sidecar blocks the gateway's connection pool indefinitely — one hung project cascades to all users |
| 2 | **`/ops/metrics` exposed without auth** | Critical | Prometheus endpoint leaks request rates, error rates, latency percentiles, and route breakdowns to any anonymous caller |
| 3 | **`/auth/lookup` has no rate limit** — returns grant status + account existence for any email | High | Email enumeration attack vector; can map every whitelisted user in minutes |
| 4 | **Monolithic file architecture** — `web_gateway.py` (5303 lines), `server.py` (10354 lines), `run_pipeline.py` (15572 lines) | High | Merge conflicts, cognitive overload, increased blast radius for every change |
| 5 | **No graceful shutdown draining** — startup/shutdown uses deprecated `on_event` with no in-flight request tracking | High | Deploys on Railway kill mid-flight requests (including long pipeline mutations) with no retry signal |

### Key Strengths

- **RFC 7807 error responses** with correlation IDs — excellent operator UX
- **Security headers middleware** (CSP, HSTS, X-Frame-Options, Permissions-Policy) — OWASP-compliant defaults
- **Body size limit middleware** — prevents memory exhaustion from oversized POSTs
- **Idempotency-Key middleware** — pure ASGI, well-designed non-eligible passthrough
- **Circuit breakers** with alert hooks — self-healing downstream fault tolerance
- **OpenTelemetry instrumentation** — trace context propagation gateway → sidecar → worker
- **Structured logging** with correlation IDs, dedup window, and Supabase event sink
- **Supabase auth with transient-error distinction** — prevents 401 floods during upstream blips
- **Write lease system** — prevents concurrent edits with jitter + TTL
- **Boot watchdog** — catches silent initialization failures via webhook
- **Frontend code splitting** — lazy-loaded routes + vendor chunk splitting in Vite

### Estimated Impact if Fixed

- **P50 latency:** -15–25% (proxy timeout + hydration debounce improvements)
- **Egress costs:** -20–30% (signed URL caching, media mirror batching)
- **Availability:** +0.5–1 nine (graceful shutdown + proxy timeout alone prevent cascading failures)
- **Security posture:** Eliminates 2 critical and 3 high-severity findings

---

## 2. Detailed Findings

### A. Production Readiness

#### Security

| Severity | File(s) | Line(s) | Finding | Risk |
|----------|---------|---------|---------|------|
| **Critical** | `web_gateway.py` | 3283–3294 | `/ops/metrics` has **no authentication**. Returns request counts, error rates, latency percentiles, route category breakdowns. | Information disclosure — attacker fingerprints traffic patterns, peak hours, error-prone routes |
| **High** | `web_gateway.py` | 3135–3156 | `/auth/lookup` is **unauthenticated** and returns `hasGrant`, `hasAccount`, `role` for any email. No rate limit. | Email enumeration — automated scanning reveals all whitelisted users and their roles |
| **High** | `web_gateway.py` | 2944–2969 | `/auth/telemetry` is **unauthenticated** and logs IP + user agent. No rate limit beyond body size. | Log injection / log flooding — attacker can flood pipeline_events table |
| **Medium** | `web_gateway.py` | 2972–2978 | `/auth/config` exposes `supabaseUrl` and `supabaseAnonKey` to anonymous callers | Anon key is public by design (Supabase docs say so), but exposing the exact project URL helps targeted attacks |
| **Medium** | `apps/.../newsMore.ts` | 39–64 | Custom HTML sanitizer instead of DOMPurify. Regex fallback for SSR lacks coverage for `<object>`, `<embed>`, `<svg>` XSS vectors, `data:` URIs, `vbscript:` | XSS via news post body_html if admin account is compromised or DB is injected |
| **Medium** | `apps/.../LoadingScreen.tsx` | 390 | `dangerouslySetInnerHTML={{ __html: item.text }}` — items appear to be hardcoded strings, but if ever sourced from backend, this is a stored XSS vector | Low immediate risk (static data), but fragile pattern |
| **Low** | `web_gateway.py` | 2358–2363 | CORS `allow_methods=["*"]`, `allow_headers=["*"]` — overly permissive. Should whitelist specific methods and headers. | Widens attack surface for CORS-based exploits |
| **Low** | `.gitignore` | 2–3 | `.env` and `.env.local` are gitignored (correct), but no `.env.*.local` pattern, no `*.pem`, no `credentials*` | Risk of accidental secret commit for non-standard env file names |

#### Reliability & Resilience

| Severity | File(s) | Line(s) | Finding | Risk |
|----------|---------|---------|---------|------|
| **Critical** | `web_gateway.py` | 5146 | `timeout=None` on `client.request()` in `proxy_runtime_http`. A sidecar that hangs on a long pipeline op blocks the httpx connection pool slot forever. | Connection pool exhaustion — all 100 connections consumed by stuck sidecars, entire gateway becomes unresponsive |
| **High** | `web_gateway.py` | 2518, 2627 | Uses deprecated `@app.on_event("startup")`/`@app.on_event("shutdown")`. No in-flight request counter or drain logic. | Zero-downtime deploys impossible — Railway SIGTERM kills active requests mid-flight |
| **High** | `server.py` | 1319 | `http_client = httpx.AsyncClient(timeout=None)` in sidecar — same unbounded timeout risk | Stuck downstream calls lock the sidecar event loop |
| **Medium** | `web_gateway.py` | 2002–2004 | `_RUNTIME_MAX_BACKENDS = 3` — bounded but no LRU eviction + health check for idle sidecars. A crashed sidecar stays in `backends` dict until explicitly stopped. | Ghost entries consume the 3-slot budget, blocking new project opens |
| **Medium** | `alerts.py` | 93 | Each `dispatch_alert` creates a **new** `httpx.AsyncClient` instance (no connection reuse). Under alert storms this creates hundreds of short-lived connections. | FD exhaustion under sustained alert bursts + unnecessary TLS handshakes |

#### Observability

| Severity | File(s) | Line(s) | Finding | Risk |
|----------|---------|---------|---------|------|
| **Medium** | `gateway_metrics.py` | 114 | `_MAX_RECORDS = 50_000` in-memory deque. Each record is a dataclass (~120 bytes). At 50K records that's ~6MB. Window stats iterate the full deque on every snapshot. | CPU spike on `/ops/metrics` under load; O(n) iteration per window calculation |
| **Low** | Multiple | — | OTel is wired but the `observability/` package directory doesn't exist in the repo (import guarded with try/except). No Grafana/Tempo/Loki config committed. | OTel silently no-ops; operators have zero distributed tracing in practice |

#### Deployment

| Severity | File(s) | Line(s) | Finding | Risk |
|----------|---------|---------|---------|------|
| **Medium** | `Dockerfile` | 38 | `COPY . .` copies the entire repo including tests, docs, scripts, and .git metadata into the image. No multi-stage Python layer separation. | Bloated image (~200MB+ unnecessary), longer build times, accidental inclusion of dev artifacts |
| **Medium** | `.github/workflows/ci.yml` | 41–47 | `pip-audit --strict` runs with `|| true` — vulnerability audit always passes even with critical CVEs. 4 backend test files are `--deselect`ed. | Known vulnerabilities ship uncaught; deselected tests silently rot |
| **Low** | `Dockerfile` | 49 | Non-root user `morpheuswire` is created — good practice | N/A (positive) |

### B. Performance

| Severity | File(s) | Line(s) | Finding | Risk |
|----------|---------|---------|---------|------|
| **High** | `web_gateway.py` | 802–823 | `supabase_admin_has_user()` lists ALL auth.users (`per_page=1000`) and filters client-side because Supabase GoTrue doesn't support server-side email filter. Called on every `/auth/lookup`. | O(n) scan of entire user table on every lookup — becomes a bottleneck as user count grows past 1K |
| **High** | `apps/.../package.json` | 53–54 | `@react-three/drei` + `@react-three/fiber` + `three` (~1.2MB compressed) are in production dependencies. Only used for the landing page particle effect. | 3x bundle bloat for a cosmetic animation that most users scroll past in < 2 seconds |
| **Medium** | `web_gateway.py` | 5141–5147 | Runtime proxy reads the entire request body into memory (`await request.body()`) before forwarding. Large file uploads buffer fully in gateway RAM. | Memory spikes on file uploads; 10MB body limit helps but doesn't prevent per-request waste |
| **Medium** | `supabase_cache.py` | 40–41 | Cache key uses `json.dumps(sorted(params.items()))` — re-serializes on every get/put. No hash-based key. | Microsecond overhead per cache op; fine at current scale but compounds under load |
| **Medium** | `gateway_metrics.py` | 139–151 | `_window_stats()` iterates **all** 50K records linearly for every call. No pre-bucketed aggregation. | `/ops/metrics` response time grows linearly with traffic volume |
| **Low** | `vite.config.ts` | — | Manual chunks are well-designed (`vendor-tour`, `vendor-supabase`, `vendor-radix`, `vendor-icons`, `vendor-state`). | Good — maintains independent browser caching |

### C. Egress Management

| Severity | File(s) | Line(s) | Finding | Risk |
|----------|---------|---------|---------|------|
| **High** | `handlers/base.py` | 91 | All Replicate predictions go through `https://api.replicate.com/v1` with per-call client instantiation inside the retry/breaker stack. No connection pooling at the handler layer. | Replicate egress is the biggest cost center — every prediction pays TLS handshake overhead |
| **High** | `media_mirror.py` | 66–76 | Storage client is pooled per-event-loop but `max_connections=32` to Supabase Storage. During a batch mirror of 200+ assets, all 32 connections saturate → head-of-line blocking. | Asset sync becomes the bottleneck after phase 4/5 completes and the mirror tries to push all frames at once |
| **Medium** | `alerts.py` | 93 | Alert dispatch creates a fresh `httpx.AsyncClient` per call — no pooling, no keep-alive reuse. | Unnecessary egress overhead + FD waste on alert storms |
| **Medium** | `web_gateway.py` | 727–799 | `fetch_supabase_user` hits Supabase GoTrue `/auth/v1/user` on every authenticated request (first call per HTTP request is cached on `request.state`, but WebSocket re-hits every time). | Auth egress scales linearly with request volume; should use short-TTL JWT validation locally |
| **Low** | `llm/xai_client.py` | — | xAI/Grok calls are wrapped with circuit breakers but no response caching for identical prompts. Deterministic prompt assembly means the same frame re-generation hits the API fresh. | Cost wasted on duplicate prompt submissions during retry/re-run scenarios |

**Outgoing Call Inventory:**

| Destination | Protocol | Called From | Frequency | Notes |
|-------------|----------|------------|-----------|-------|
| Supabase GoTrue | HTTPS | `fetch_supabase_user`, `supabase_admin_has_user` | Every authed request | Pooled via shared httpx client |
| Supabase PostgREST | HTTPS | `supabase_rest_write`, `supabase_rest_select` | Every DB operation | Pooled, 10s timeout |
| Supabase Storage | HTTPS | `media_mirror.py` | Every media upload/signed-URL | Pooled, 60s timeout |
| Replicate API | HTTPS | `handlers/base.py` | Per media generation + poll loop | 3-attempt retry + circuit breaker |
| xAI Grok | HTTPS | `llm/xai_client.py` | Per LLM call + vision refinement | Via OpenAI SDK wrapper |
| Webhook (alerts) | HTTPS | `alerts.py` | On circuit breaker transitions, stalled projects | Fresh client per call |
| Railway Infra API | HTTPS | `infra_cost_tracker.py` | Periodic cost polling | Conditional on RAILWAY_ACCOUNT_TOKEN |

### D. Routing

| Severity | File(s) | Line(s) | Finding | Risk |
|----------|---------|---------|---------|------|
| **Medium** | `web_gateway.py` | 5275–5303 | Catch-all `/{full_path:path}` serves SPA HTML for any unmatched route. No explicit 404 for API paths that don't exist — a typo in an API call returns `index.html` with 200 OK. | Client-side JSON.parse fails silently; debugging requires comparing response Content-Type |
| **Medium** | `web_gateway.py` | 5041–5061 | `proxy_bare_project_api` is a second API proxy route that rewrites `/api/projects/{id}/*` to the same runtime proxy. Two code paths for the same logical operation. | Maintenance burden — middleware changes to one path may miss the other |
| **Low** | `apps/.../App.tsx` | 1–1282 | Single-file App component handles all routing via state machine (`currentView`, `accessMode`, `appSurface`). No React Router. All navigation is state-driven. | Works for current scope but will become unmaintainable as surfaces grow. No URL-based deep linking (except auth callbacks). |
| **Low** | `web_gateway.py` | 3159–3171 | Backward-compat alias routes (`/api/auth/email-status`, `/api/auth/lookup`) duplicate logic. | Tech debt — should be middleware redirects with deprecation header |

### E. Request & Response Handling

| Severity | File(s) | Line(s) | Finding | Risk |
|----------|---------|---------|---------|------|
| **High** | `web_gateway.py` | 2476–2515 | **Duplicate exception handlers**: `correlation_http_exception_handler` and the RFC 7807 `install_error_handlers` BOTH register handlers for `StarletteHTTPException` and `Exception`. FastAPI uses the last-registered handler, so the RFC 7807 handlers win — but the correlation handlers are dead code, and the RFC 7807 handler's response shape (`application/problem+json`) differs from the correlation handler's shape (`{"detail": ..., "correlation_id": ...}`). | Inconsistent error response format depending on handler registration order; dead code confusion |
| **Medium** | `web_gateway.py` | 2999–3047 | `public_news_more_posts` clamps `limit` to 200 via `min(limit, 200)`, but the Pydantic model has no `le=200` constraint — the validation error fires only if limit is negative. | Inconsistent validation — some constraints are in Pydantic, some in handler logic |
| **Medium** | `web_gateway.py` | — | No standardized pagination metadata across list endpoints. `/bridge/projects` returns `{"projects": [...]}`, `/api/feedback/alpha` returns `{"feedback": [...]}`, `/api/news-more/posts` returns `{"posts": [...]}`. No `total`, `page`, `per_page` fields. | Frontend has to hardcode different response shapes for every list endpoint |
| **Low** | `error_responses.py` | 95–106 | Validation error handler truncates to 5 errors in summary, 10 in detail. Good practice. | Positive finding |

---

## 3. Prioritized Action Plan

### P0 — Fix Immediately (Security + Reliability)

1. **Add timeout to runtime proxy** (`web_gateway.py:5146`)
   - Change `timeout=None` to `timeout=httpx.Timeout(120.0, connect=10.0)` for the runtime proxy
   - Same fix for `server.py:1319`

2. **Protect `/ops/metrics`** — require admin auth or a static bearer token

3. **Rate-limit `/auth/lookup`** — add IP-based rate limiting (same pattern as `/api/access/request-beta`)

4. **Rate-limit `/auth/telemetry`** — prevent log flooding from anonymous callers

5. **Resolve duplicate exception handlers** — remove the inline `correlation_http_exception_handler` and `correlation_unhandled_exception_handler` since the RFC 7807 handlers from `install_error_handlers` cover the same cases. Ensure the RFC 7807 handler includes the `correlation_id` field (it already does).

6. **Add graceful shutdown draining** — migrate from deprecated `on_event` to the `lifespan` context manager pattern with an in-flight request counter

### P1 — Next Sprint (Performance + Architecture)

7. **Pool alert HTTP client** — replace per-call `httpx.AsyncClient` in `alerts.py` with a module-level pooled client
8. **Add proxy streaming** — use `httpx.stream()` instead of `await request.body()` for the runtime proxy to avoid full body buffering
9. **Replace custom HTML sanitizer** with DOMPurify for `dangerouslySetInnerHTML` usage
10. **Lazy-load Three.js** — move `@react-three/drei`, `@react-three/fiber`, `three` to dynamic imports only on the landing page particle effect
11. **Add `.dockerignore` patterns** for tests, docs, scripts, .git to slim the production image
12. **Fix catch-all SPA route** — add explicit 404 responses for `/api/*` and `/bridge/*` paths that don't match any handler

### P2 — Nice to Have (Polish + Future-Proofing)

13. **Break up monolithic files** — extract route groups from `web_gateway.py` into FastAPI `APIRouter` modules
14. **Pre-bucket metrics** — use time-bucketed counters instead of linear deque scan in `gateway_metrics.py`
15. **Add pagination metadata** — standardize all list endpoints to return `{ data: [...], total, page, per_page }`
16. **Implement JWT local validation** — validate Supabase JWTs locally with the project's JWT secret to reduce auth egress by ~90%
17. **Tighten CORS** — whitelist specific methods and headers instead of `["*"]`
18. **Remove `pip-audit || true`** — fail CI on known vulnerabilities
19. **Install React Router** for URL-based deep linking as surfaces grow

---

## 4. Concrete Implementation Recommendations

### P0-1: Proxy timeout fix

```python
# web_gateway.py:5141-5147 — BEFORE
upstream = await client.request(
    request.method,
    target_url,
    headers=headers,
    content=await request.body(),
    timeout=None,
)

# AFTER
_RUNTIME_PROXY_TIMEOUT = httpx.Timeout(
    connect=10.0,
    read=120.0,   # pipeline ops can be slow but not infinite
    write=30.0,
    pool=15.0,
)
upstream = await client.request(
    request.method,
    target_url,
    headers=headers,
    content=await request.body(),
    timeout=_RUNTIME_PROXY_TIMEOUT,
)
```

### P0-2: Protect ops/metrics

```python
# web_gateway.py — add to ops_metrics
@app.get("/ops/metrics")
async def ops_metrics(request: Request) -> Response:
    # Require admin auth or ops token
    ops_token = os.getenv("MORPHEUSWIRE_OPS_TOKEN", "")
    bearer = bearer_token_from_request(request)
    auth_header = request.headers.get("authorization", "")
    if ops_token and auth_header == f"Bearer {ops_token}":
        pass  # ops token auth
    else:
        user = await require_authenticated_user(request)
        email = normalize_email(str(user.get("email") or ""))
        if email not in SUPER_ADMIN_EMAILS:
            raise HTTPException(status_code=403, detail="Admin access required.")
    # ... existing logic
```

### P0-3: Rate-limit auth/lookup

```python
# Add "lookup" bucket to _RATE_LIMIT_BUCKETS
_RATE_LIMIT_BUCKETS: dict[str, dict[str, list[float]]] = {
    "beta": {},
    "contact": {},
    "lookup": {},
    "telemetry": {},
}

# In auth_lookup:
@app.get("/auth/lookup")
async def auth_lookup(email: str, request: Request) -> dict[str, Any]:
    ip = request.client.host if request.client else "unknown"
    if not _ingress_rate_check("lookup", ip):
        raise HTTPException(status_code=429, detail="Too many requests. Please try again later.")
    # ... existing logic
```

### P0-5: Remove duplicate exception handlers

The `correlation_http_exception_handler` and `correlation_unhandled_exception_handler` registered at lines 2476–2515 are overridden by the RFC 7807 handlers installed at line 2432. Remove the inline handlers and ensure the RFC 7807 `_build_problem` function includes the `correlation_id` (it already does at line 78–80 of `error_responses.py`).

### P1-7: Pool alert HTTP client

```python
# alerts.py — replace per-call client creation
_alert_client: httpx.AsyncClient | None = None

def _get_alert_client() -> httpx.AsyncClient:
    global _alert_client
    if _alert_client is None or _alert_client.is_closed:
        _alert_client = httpx.AsyncClient(
            timeout=httpx.Timeout(5.0, connect=3.0),
            limits=httpx.Limits(max_connections=5, max_keepalive_connections=2),
        )
    return _alert_client

async def dispatch_alert(...):
    # ... dedup check ...
    try:
        client = _get_alert_client()
        response = await client.post(_WEBHOOK_URL, json=payload, ...)
```

---

## 5. Architecture & Pattern Recommendations

### 5.1 Modular Route Extraction

The `web_gateway.py` monolith (5303 lines) should be decomposed into FastAPI `APIRouter` modules:

```
web_gateway.py          → core app, middleware stack, startup/shutdown
routes/
  auth.py               → /auth/*, /api/auth/*
  bridge.py             → /bridge/*
  ops.py                → /health*, /ready*, /ops/*
  public.py             → /api/access/*, /api/feedback/*, /api/news-more/*
  runtime_proxy.py      → /runtime/*, /api/projects/*/*, WebSocket proxy
```

### 5.2 Dependency Inversion for Supabase

Current pattern: every module directly imports and calls `supabase_rest_write`/`supabase_rest_select` with raw PostgREST params. This couples business logic to the Supabase HTTP API.

Recommended: introduce a thin repository interface:

```python
class ProjectRepository(Protocol):
    async def get_project(self, project_id: str, owner_id: str) -> ProjectRow | None: ...
    async def list_projects(self, owner_id: str) -> list[ProjectRow]: ...
    async def update_project(self, project_id: str, updates: dict) -> ProjectRow: ...
```

This enables testing without Supabase and makes future migration to any other PostgreSQL client trivial.

### 5.3 Frontend State Management

The single-file App.tsx (1282 lines) state machine (`currentView`, `accessMode`, `appSurface`) would benefit from:
1. React Router for URL-based navigation
2. Route guards via layout routes
3. Separate page components with their own data loading

### 5.4 Worker Health Publishing

The `rep_health_coordinator.py` → `aggregate_health_signals` → `modulate_local_breaker` pattern is per-process. For multi-worker Railway deployments, consider a shared Redis or Supabase table for cross-replica circuit breaker coordination (noted as out-of-scope in `circuit_breaker.py` comments but worth revisiting as scale grows).

---

## 6. Recommended Tooling & Dependencies

| Tool | Purpose | Justification |
|------|---------|---------------|
| `DOMPurify` | HTML sanitization | Replace custom regex-based sanitizer; battle-tested against 100+ XSS vectors |
| `jose` / local JWT validation | Auth token validation | Validate Supabase JWTs locally to eliminate 90% of GoTrue egress |
| `starlette-exporter` or custom | Prometheus metrics | Replace in-memory deque with pre-bucketed counters for O(1) snapshot |
| `.dockerignore` expansion | Image optimization | Exclude `tests/`, `docs/`, `scripts/`, `.git/`, `*.md` from production image |

---

## 7. Implementation Roadmap

### Week 1 — Security + Reliability (P0)
- [ ] Fix proxy timeout (P0-1)
- [ ] Protect `/ops/metrics` (P0-2)
- [ ] Rate-limit `/auth/lookup` and `/auth/telemetry` (P0-3, P0-4)
- [ ] Remove duplicate exception handlers (P0-5)
- [ ] Add graceful shutdown draining (P0-6)

### Week 2 — Performance + Egress (P1)
- [ ] Pool alert HTTP client (P1-7)
- [ ] Implement streaming proxy (P1-8)
- [ ] Replace custom HTML sanitizer with DOMPurify (P1-9)
- [ ] Lazy-load Three.js (P1-10)

### Week 3 — Build + Routing (P1)
- [ ] Optimize Docker image (P1-11)
- [ ] Fix catch-all SPA route for API paths (P1-12)
- [ ] Begin route extraction into APIRouter modules (P2-13)

### Week 4–6 — Architecture Polish (P2)
- [ ] Pre-bucket metrics (P2-14)
- [ ] Standardize pagination (P2-15)
- [ ] Implement local JWT validation (P2-16)
- [ ] Tighten CORS (P2-17)
- [ ] Fix CI audit step (P2-18)

---

## 8. Questions & Assumptions

1. **Assumption:** Single-replica Railway deployment (confirmed by in-memory caches, process-local metrics). If scaling to multi-replica, the supabase_cache, rate limiters, write leases, and metrics all need external backing (Redis/Supabase table).

2. **Assumption:** The `observability/otel_setup.py` module referenced in the import guard doesn't ship in the repo. Is OTel actually operational in production, or is it a future placeholder?

3. **Question:** The `supabase_admin_has_user` function lists all users to check email existence because the GoTrue admin API doesn't support server-side filtering. Is there a Supabase version upgrade path that resolves this? This is a scaling bottleneck.

4. **Question:** The 4 deselected test files in CI — are these tracking known regressions, or have they bitrotted? If regressions, they should be tracked in the issue tracker and periodically re-enabled.

5. **Assumption:** The `three.js` dependency is only used for the landing page `ParticleField` component. If it's also used in the project workspace (e.g., 3D preview), lazy-loading needs a different split point.

6. **Question:** Is the Railway `restartPolicyMaxRetries: 25` intentional? 25 crash-loop retries with `ON_FAILURE` policy means a fundamentally broken deploy keeps restarting for several minutes before Railway gives up. Consider lowering to 5–10.
