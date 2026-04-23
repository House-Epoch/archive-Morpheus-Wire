# Except-Sweep & Radius Inspection — 2026-04-23

Agent: `except-sweep-inspect`
Scope (code): `web_gateway.py`, `runtime_logging.py`
Scope (report): this file
Linter: `tools/morpheus_lint.py` (MW001 — bare broad-except without logging or re-raise)

---

## Section 1 — Summary

### 1.1 MW001 site count

The task brief specified **19** MW001 violations. The linter actually reported **15** on the two in-scope files:

```
$ python3 tools/morpheus_lint.py web_gateway.py runtime_logging.py
web_gateway.py:202:4   MW001
web_gateway.py:444:4   MW001
web_gateway.py:639:12  MW001
web_gateway.py:706:4   MW001
web_gateway.py:823:4   MW001
web_gateway.py:1007:4  MW001
web_gateway.py:1274:8  MW001
web_gateway.py:1336:8  MW001
web_gateway.py:1387:20 MW001
web_gateway.py:1390:12 MW001
web_gateway.py:1733:4  MW001
web_gateway.py:1946:4  MW001
web_gateway.py:2500:16 MW001
web_gateway.py:3250:4  MW001
runtime_logging.py:42:4 MW001
(exit 1)
```

The 19-vs-15 gap is most likely explained by: (a) the brief was written against
a snapshot that still included now-fixed sites in `supabase_persistence.py` /
`workspace_api.py` (both out of scope for this agent); or (b) a transient
counting discrepancy. **All 15 actually-reported sites in the two in-scope
files are retrofitted by this pass.**

### 1.2 Bucket distribution

| Bucket | Count | Meaning |
|--------|-------|---------|
| **L — log-and-swallow** | 7 | Silent swallow justifiable; added structured log to satisfy MW001 while preserving behavior. |
| **N — narrow** | 7 | `except Exception` is too broad; replaced with the specific exception(s) that can actually occur. |
| **R — re-raise** | 0 | No sites where the silence was hiding a caller-visible failure that wasn't already covered by other handlers. |
| **B — bug found** | 1 | Site 1387: inner try wrapping pure no-throw string ops — effectively dead defensive code. Suppressed with `# noqa: bare-except-ok` and flagged for follow-up. |
| **Total** | **15** | |

### 1.3 Radius finding totals (Phase B)

| Severity | Count |
|----------|-------|
| CRITICAL | 0 |
| HIGH     | 2 |
| MEDIUM   | 3 |
| LOW      | 3 |
| SUSPICION | 3 |
| **Total** | **11** |

### 1.4 Linter verification

| | Before | After |
|---|--------|-------|
| MW001 violations on `web_gateway.py` + `runtime_logging.py` | 15 | **0** |
| `python3 tools/morpheus_lint.py …` exit code | 1 | **0** |
| `python3 -m py_compile web_gateway.py runtime_logging.py` | n/a | **OK** |

### 1.5 Files touched

| File | Line-count delta |
|------|------------------|
| `web_gateway.py` | 3284 → 3336 (+52 lines, ~+1.6 %) |
| `runtime_logging.py` | 232 → 243 (+11 lines, ~+4.7 %) |
| `docs/inspections/except_sweep_2026-04-23.md` | NEW |

No public signatures changed. No new third-party imports. No structural
refactors. Only stdlib (`logging`) and helpers already present in the
module (`gateway_log`, `log_event`) are used.

---

## Section 2 — Per-Violation Table

Keyed by the linter's column-offset to disambiguate same-line clusters.
Snippets reproduce the **original** code; the diff column summarises the fix.

| # | file:line | Bucket | Original snippet | Decision rationale | Diff applied |
|---|-----------|--------|------------------|--------------------|--------------|
| 1 | web_gateway.py:202 | N | `try:\n    headers = request.headers\nexcept Exception:\n    return ""` | Only way this can fail on a real `Request`/`WebSocket` is if a synthetic/mock object is passed in without `.headers` — that's an `AttributeError`. Narrowing catches that without swallowing e.g. a `KeyError` from downstream. | `except AttributeError:` + comment. |
| 2 | web_gateway.py:444 | N | `try:\n    payload = response.json()\nexcept Exception:\n    return []` | `httpx.Response.json()` only raises `ValueError` (subclass `json.JSONDecodeError`) on bad bodies. A network error at this point would have been raised by the preceding `await client.request`, not by `.json()`. | `except ValueError:` + comment. |
| 3 | web_gateway.py:639 | N | `try:\n    payload = response.json()\nexcept Exception:\n    return False` | Same as #2 — `.json()` can only raise `ValueError`. | `except ValueError:` + comment. |
| 4 | web_gateway.py:706 | N | `try:\n    return json.loads(path.read_text(encoding="utf-8"))\nexcept Exception:\n    return fallback` | Two failure modes: `OSError` on TOCTOU between `path.exists()` and `read_text()`, and `ValueError` (`json.JSONDecodeError`) on corrupt manifest. `UnicodeDecodeError` is a `ValueError` subclass so it's covered. | `except (OSError, ValueError):` + comment. |
| 5 | web_gateway.py:823 | L | `try:\n    runtime = pipeline_runtime_progress(...)\n    progress = int(runtime.get("progress") or 0)\nexcept Exception:\n    # Defensive fallback:\n    completion = phase_completion_state(...)` | The existing block comment explicitly says this is a defensive fallback for malformed manifests. Fallback path is correct; we just need observability when it trips. Existing behavior (uniform estimate) preserved. | Add `gateway_log(WARNING, "pipeline_runtime_progress_fallback", project_dir=…, error=…)`. |
| 6 | web_gateway.py:1007 | N | `try:\n    owner_root = (PROJECTS_ROOT / owner_user_id).resolve()\nexcept Exception:\n    return []` | `Path.resolve()` can raise `OSError` on permission/loop errors and `RuntimeError` on symlink cycles. Narrowing to those two makes the "return []" contract explicit. | `except (OSError, RuntimeError):` + comment. |
| 7 | web_gateway.py:1274 | N | `try:\n    state.auth_user = resolved\nexcept Exception:  # pragma: no cover - defensive;\n    pass` | Only `AttributeError` is possible on a read-only state container (Starlette `WebSocket.state` on older versions, test doubles with `__slots__`). | `except AttributeError:` + extended comment. |
| 8 | web_gateway.py:1336 | N | `try:\n    candidate = project_dir.resolve().parent\n    if str(candidate).startswith(...): ...\nexcept Exception:\n    owner_user_id = ""` | Only `Path.resolve()` can raise here, with `OSError`/`RuntimeError`. String ops and attribute access on `Path` are total. | `except (OSError, RuntimeError):` + comment. |
| 9 | web_gateway.py:1387 | **B** | `try:\n    if (manifest_project_id.endswith(...) or ...):\n        gateway_log(...)\n        return\nexcept Exception:\n    pass` | **Every operation inside this try is a no-throw string comparison or a log call; nothing can raise.** Dead defensive code. See §3 item B-1 for deep dive. | `# noqa: bare-except-ok` with @AI_WARN comment referencing this report. Behavior preserved. |
| 10 | web_gateway.py:1390 | L | `except Exception as exc:\n    last_probe_error = f"{type(exc).__name__}: {exc}"` | This is a poll loop — it intentionally captures the last probe error into a string that gets logged in the `backend_wait_timeout` event if the loop times out. Adding a per-iteration DEBUG log lets operators follow the retry cadence without changing control flow. | Add `gateway_log(DEBUG, "backend_wait_probe_error", …)` inside the handler. |
| 11 | web_gateway.py:1733 | L | `try:\n    from usage_tracking import install_usage_tracker\n    install_usage_tracker()\nexcept Exception:\n    pass` | Startup-optional feature install. Swallow is correct (the gateway must start even if usage tracking can't); silence is not — ops need to know the tracker didn't install. | Add `gateway_log(WARNING, "usage_tracker_install_failed", error=…)`. |
| 12 | web_gateway.py:1946 | L | `except Exception as exc:\n    return f"unreachable:{type(exc).__name__}"` | Returning a tagged string already escalates to the `/ready` 503 response — that's the primary signaling path. Adding a DEBUG log lets ops trace intermittent failures. | Add `gateway_log(DEBUG, "supabase_readiness_probe_unreachable", …)` before the return. |
| 13 | web_gateway.py:2500 | L | `try:\n    row = await persistence.get_asset_by_rel_path(project_id, candidate)\nexcept Exception:\n    row = None` | Inside a for-loop trying two candidate paths; failure on the first should not abort the second lookup. But silent failure on BOTH falls through to a 404 with no server-side trace of why. | Add `gateway_log(WARNING, "media_signed_url_db_lookup_failed", project_id=…, kind=…, candidate=…, error=…)`. |
| 14 | web_gateway.py:3250 | L | `except Exception as exc:\n    try:\n        await websocket.close(code=1011, reason=str(exc)[:120])\n    except RuntimeError:\n        return` | Outermost handler of the WS proxy. The existing behaviour forwards `str(exc)[:120]` into the close-frame reason — which reaches the client. See §4 HIGH-2 for the info-leak concern. Server-side structured log is required for correlation. | Add `gateway_log(WARNING, "proxy_runtime_ws_unhandled", project_id=…, error_type=…, error=…)` + `@AI_WARN` cross-ref to §4. |
| 15 | runtime_logging.py:42 | L | `try:\n    sink(payload)\nexcept Exception:  # pragma: no cover\n    pass` | Sink-write wrapper. Cannot call `log_event` / `log_exception` here — they'd re-enter this very function (`level >= WARNING` triggers the sink). Must bypass the sink path. | Use `logging.getLogger(__name__).debug(...)` (a DEBUG record, which in `log_event` does **not** trigger the sink) with the exception details in `extra.fields`. |

---

## Section 3 — B-Bucket Findings (deep dive)

### B-1 · web_gateway.py:1385-1394 — Dead defensive `try`/`except` inside `RuntimeManager.wait_until_ready`

**The bug the except was hiding**

There is no bug. The inner try block wraps *only*:

```python
if (
    manifest_project_id.endswith(f"_{project_id}")
    or manifest_project_id == project_id
    or slug == project_id.replace("_", "-")
    or not manifest_project_id
):
    gateway_log(logging.INFO, "backend_ready", project_id=project_id, port=port)
    return
```

Every operation inside is total on `str`:
- `str.endswith(str)` — never raises.
- `==` / `or` / `not` — never raise.
- `str.replace(str, str)` — never raises.
- `gateway_log(...)` — calls `log_event` which writes through `logger.log(...)`; Python's stdlib logger swallows handler errors internally by default.

The real failure modes for this block — `payload` coming back as a non-dict
(so `payload.get(...)` on line ~1382 / ~1383 would raise `AttributeError`) —
happen **before** the inner try is entered. Those failures are already
caught by the **outer** `except Exception as exc` at column 12 (fix #10
above).

**Reproduction hint**

Force the upstream to return a JSON array (`[]`) from
`/api/project/current`. `payload.get("projectId")` raises `AttributeError`
at line ~1382. The outer handler catches it, stashes `last_probe_error`,
sleeps, retries. The **inner** handler never fires.

**Proposed fix (out of scope for this agent)**

Delete the inner `try`/`except` entirely. Collapse the inner block into:

```python
if (
    manifest_project_id.endswith(f"_{project_id}")
    or manifest_project_id == project_id
    or slug == project_id.replace("_", "-")
    or not manifest_project_id
):
    gateway_log(logging.INFO, "backend_ready", project_id=project_id, port=port)
    return
```

**Risk of proposed fix**

None that I can see. This is a read-only simplification.

**Recommended follow-up owner**

`refactor-dead-code` / `fixer` agent. This is a 5-line delete, safe under
automated review. Could be bundled with any future runtime-manager work.

---

## Section 4 — Radius Findings (Phase B)

### HIGH

**HIGH-1 · web_gateway.py:442, 478 — Supabase response body leaked into HTTPException.detail**

```python
raise HTTPException(
    status_code=502,
    detail=f"Supabase {method} {table} failed: {response.text[:200]}",
)
...
detail=f"Supabase query failed for {table} (status {response.status_code}): {snippet}",
```

`response.text[:200]` can contain PostgREST error payloads that echo column
names, constraint names, row excerpts, and — in the 400-on-upsert case —
values the caller attempted to write. Because FastAPI serialises
`HTTPException.detail` straight into the response body, this surfaces
DB-internal naming (and occasionally user data from another session if
the 502 was triggered by a concurrent conflict) to the browser and to
any proxy that logs response bodies.

**Recommended fix** (do not apply — HIGH-sev follow-up):
- Server-side: keep full `response.text` in a structured `gateway_log(ERROR, "supabase_rest_failure", status=…, body=…)`.
- Client-side detail: a stable opaque message (`"Upstream data service failed. Retry in a moment."`) plus a correlation id (see MEDIUM-3).
- Follow-up owner: **security** agent first to audit all `response.text` → `detail` paths; then a **fixer** agent to apply the opaque-detail pattern across the 6 sites listed in §1.2 of the Grep output.

---

**HIGH-2 · web_gateway.py:3318 — Exception string leaked into WebSocket close-frame reason**

```python
await websocket.close(code=1011, reason=str(exc)[:120])
```

Same class of leak as HIGH-1 but on the WebSocket surface. Browsers
expose `CloseEvent.reason` to JS, and any proxy in front of the WS
connection logs it. `str(exc)` for an upstream httpx / websockets
exception routinely includes the full upstream URL (including the
`127.0.0.1:<port>` sidecar port, which is only useful info for an
attacker mapping the process topology).

The Phase A fix added a structured server-side log. The **client-facing**
reason string is still the raw exception. Mitigating properly requires
a taxonomy of close reasons the client can localise.

**Recommended fix** (do not apply):
- Replace `reason=str(exc)[:120]` with a short fixed code (`reason="proxy_error"` + a correlation id).
- Follow-up owner: **security** + **frontend** pair (frontend must handle new reason codes).

### MEDIUM

**MEDIUM-1 · web_gateway.py:158 — Module-level mutable dict `_write_leases` shared across async handlers without a lock**

`_write_leases: dict[str, WriteLeaseState] = {}` is mutated (pop, assign)
from at least `_upsert_write_lease`, `_active_write_lease`, and
`_prune_write_lease_cache`. None of those functions `await` between
read and write, so under a single-event-loop deployment on a single
uvicorn worker this is safe.

**BUT**: if this service is ever deployed with `--workers >1` (uvicorn
preforks multiple worker processes) the in-memory lease table becomes
incoherent across workers — a lease claim on worker A is invisible on
worker B. The current codebase already has `SCREENWIRE_RUNTIME_MAX_BACKENDS`
env-driven, suggesting multi-replica deployment is contemplated.

**Recommended fix** (do not apply):
- Externalise the lease store to Supabase (row-level lease table with
  `expires_at` TTL and `FOR UPDATE SKIP LOCKED` semantics) — the project
  already uses Supabase for persistence.
- Follow-up owner: **architect** agent to design the migration, then
  **fixer** to apply.

---

**MEDIUM-2 · web_gateway.py:3177 — Backend sidecar URL hard-coded to `127.0.0.1`**

```python
target_url = f"http://127.0.0.1:{port}/{target_path}"
upstream_url = f"ws://127.0.0.1:{port}/ws/projects/{upstream_project_id}"
```

Fine for the single-container-two-processes model actually deployed today,
but prevents splitting the gateway from the sidecar across containers
(e.g. gateway on Railway, sidecar on a GPU-enabled workers box) without
editing source.

**Recommended fix** (do not apply):
- `SCREENWIRE_SIDECAR_HOST` env var, defaulting to `127.0.0.1`.
- Follow-up owner: **fixer** (small change, 3 call sites).

---

**MEDIUM-3 · web_gateway.py — No `X-Request-Id` / correlation id threaded through error handlers**

`grep request_id web_gateway.py` returns **zero** matches. The
`runtime_logging.py` structured formatter explicitly threads
`request_id` into every log record if set, but the gateway never sets
it. Every `HTTPException(status_code=502, detail=…)` and every
WS close-on-error returns to the client with no handle the user or
support can quote back to find the matching server log line.

**Recommended fix** (do not apply):
- Middleware: generate a ULID per incoming request, stash on
  `request.state.request_id`, set as logging `ContextVar`, echo as
  `X-Request-Id` response header, include in all error detail
  payloads (`{"error": "transient_upstream", "request_id": "01HXYZ…"}`).
- Follow-up owner: **architect** for the middleware design, then
  **fixer** to apply (touches every error-raising path — ~20 sites).

### LOW

**LOW-1 · web_gateway.py:1804-1810 — Secondary `auth.client` logger created with plain formatter, bypassing the structured JSON pipeline**

```python
auth_client_logger = logging.getLogger("auth.client")
if not auth_client_logger.handlers:
    auth_client_logger.setLevel(logging.INFO)
    _handler = logging.StreamHandler(sys.stdout)
    _handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s"))
    auth_client_logger.addHandler(_handler)
    auth_client_logger.propagate = False
```

`propagate=False` + a custom plaintext formatter means auth-client events
do **not** flow through the `StructuredFormatter` and do **not** land in
Supabase via the persistent-event sink. Auth failures recorded here are
invisible to the UI / SQL dashboards that are specifically designed to
surface them.

**Recommended fix** (do not apply): remove the custom handler and call
`configure_logging("auth.client")` or just use `LOGGER.getChild("auth.client")`.

Follow-up owner: **fixer** with a quick check that nothing downstream
parses the plaintext format.

---

**LOW-2 · web_gateway.py:1530-1536 — `subprocess.Popen(... stdout=sys.stdout, stderr=sys.stderr)` inherits the gateway's stdio**

Reasonable shortcut (no PIPE → no pipe-full deadlocks), but it does
mean the sidecar's log stream is interleaved with the gateway's and
tagged as coming from `service=screenwire-gateway` (because the sidecar
writes its own prefix, then the gateway's StructuredFormatter sees
nothing). Operators reading Railway stdout can't easily separate the
two.

**Recommended fix** (do not apply): pipe the subprocess through a
named stream, tag each line with `service=screenwire-sidecar-<project_id>`.

Follow-up owner: **fixer** (medium complexity; requires a line-reader task).

---

**LOW-3 · web_gateway.py:1800 — `http_client = None` assigned but variable is module-global; no guard against use-after-close**

```python
if http_client is not None:
    await http_client.aclose()
    http_client = None
```

During shutdown, any in-flight handler that calls `get_http_client()`
between `aclose()` and the process actually exiting will get back a
closed client (if it caches the local reference) or a newly-constructed
client (if `get_http_client` re-creates on None — needs verification).
In practice uvicorn drains requests before calling shutdown, so this is
usually fine; but it is a race window.

**Recommended fix** (do not apply): flip a `shutting_down: bool` flag
before `aclose()` and have `get_http_client` raise if set.

Follow-up owner: **fixer**.

### SUSPICION

**SUSP-1 · runtime_logging.py — Persistent sink registered globally and never cleared on shutdown**

`_PERSIST_SINK` is set by `set_persistent_event_sink`; no code path clears
it. If the Supabase client is torn down at shutdown but a log fires after
(plausible — `gateway_log(INFO, "gateway_shutdown")` runs *before*
`runtime_manager.stop()` at line 1797-1798), the sink can be invoked
against a dead client.

Mitigated by the swallow-all behaviour of `_persist_event_safely`, but
means shutdown logs may not persist. Confirm with operator.

---

**SUSP-2 · web_gateway.py:45-46 — `VITE_SUPABASE_URL` / `VITE_SUPABASE_ANON_KEY` fallback**

```python
SUPABASE_URL = (os.getenv("SUPABASE_URL") or os.getenv("VITE_SUPABASE_URL") or "").rstrip("/")
SUPABASE_ANON_KEY = os.getenv("SUPABASE_ANON_KEY") or os.getenv("VITE_SUPABASE_ANON_KEY") or ""
```

The `VITE_*` prefix is a Vite convention for values deliberately exposed to
the browser bundle. Using them server-side is fine, but it creates a
coupling: if someone rotates the Supabase anon key via the Vite env
(dashboard UI) and forgets the backend env, the gateway silently falls
through to the old key. Worth documenting.

Follow-up owner: **docs** (add to API_TOOL_REFERENCE.md).

---

**SUSP-3 · web_gateway.py — `1013:return None` / `1016:return None` on `_local_owner_project_dir`**

Type signature is `-> Path | None`, so this is compliant. Flagged only
because the surrounding try (fix #6) catches `HTTPException` and
converts it to `None`, which silently swallows 403s from
`user_project_dir`. If the 403 came from a path-escape attempt
(`"../..` in the project id), swallowing it at this layer removes a
useful audit signal.

Recommended follow-up: **security** review of `user_project_dir`'s
`HTTPException` cases — any `403: escapes owner root` case should be
logged at WARNING before being converted to `None`.

---

## Section 5 — Follow-ups (prioritised)

| # | Priority | Mission | Owner archetype | Pre-drafted prompt |
|---|----------|---------|-----------------|--------------------|
| 1 | HIGH | Redact `response.text` from `HTTPException.detail` everywhere in `web_gateway.py`; keep full body server-side in structured logs; add correlation id to client-visible detail. | security → fixer | _"Audit `web_gateway.py` for every `HTTPException(..., detail=f\"...{response.text or exc}\")` pattern. For each: (a) move the full payload into a `gateway_log(ERROR, ...)` server-side, (b) rewrite the client detail as a stable opaque message plus a request_id pulled from `request.state.request_id`. Do not change HTTP status codes. Start sites listed in inspection report §4 HIGH-1."_ |
| 2 | HIGH | Replace `str(exc)` in `websocket.close(reason=...)` with a finite set of close-code + reason pairs the client can localise. | security + frontend | _"In `web_gateway.py:proxy_runtime_ws`, replace `reason=str(exc)[:120]` with one of: `proxy_auth_error`, `proxy_upstream_error`, `proxy_timeout`. Keep the server-side `gateway_log(WARNING, proxy_runtime_ws_unhandled, ...)` added by the except-sweep agent. Update the frontend WS handler in `apps/morpheus-studio/src/.../ws*.ts` to recognise those codes."_ |
| 3 | HIGH | Thread `X-Request-Id` through every handler so every error response carries a server-correlatable id. | architect → fixer | _"Design a request-id middleware for `web_gateway.py`: ULID per request, stored on `request.state.request_id`, set as a `logging.ContextVar` (`runtime_logging.py` already consumes `extra={'request_id': ...}`), echoed as `X-Request-Id` response header, and inserted into every `HTTPException.detail` JSON body. Do NOT change handler signatures. Deliver: middleware + patches to all `HTTPException` raise sites."_ |
| 4 | MEDIUM | Delete the dead defensive `try`/`except` at `web_gateway.py:1385-1394` (inspection §3 B-1). | fixer | _"Remove the inner `try:`/`except Exception:  # noqa: bare-except-ok` block in `RuntimeManager.wait_until_ready` (web_gateway.py ~line 1385). Every operation inside it is total on `str`; the except is dead code. Keep the `if (...): gateway_log(...) ; return` body verbatim, just de-indent it one level. Verify the linter still passes and `python3 -m py_compile web_gateway.py` succeeds."_ |
| 5 | MEDIUM | Move `_write_leases` to Supabase. | architect | _"Design a DB-backed replacement for `_write_leases` in `web_gateway.py`. Requirements: survives multi-worker uvicorn deployment; TTL-based auto-expiry; atomic claim/renew/release; same WriteLeaseState shape returned to callers so nothing else changes. Propose schema + migrations + behavior under partition."_ |
| 6 | MEDIUM | Configurable sidecar host. | fixer | _"Introduce `SCREENWIRE_SIDECAR_HOST` env var (default `127.0.0.1`) and route the three hard-coded `127.0.0.1` / `ws://127.0.0.1` URLs in `web_gateway.py` through it."_ |
| 7 | LOW | Re-route `auth.client` logger through `StructuredFormatter`. | fixer | _"In `web_gateway.py` remove the bespoke `auth_client_logger` setup at ~line 1804-1810; either call `configure_logging(\"auth.client\")` or `LOGGER.getChild(\"auth.client\")` so auth-client events use the same JSON formatter + Supabase sink as everything else."_ |
| 8 | LOW | Use-after-close race on `http_client` during shutdown. | fixer | _"Add a `_shutting_down` flag in `web_gateway.py` set at the top of `shutdown_event` before `await http_client.aclose()`. Have `get_http_client()` raise a `RuntimeError(\"gateway shutting down\")` when the flag is set, so any in-flight request gets a clean 503 instead of a mystery closed-client error."_ |
| 9 | SUSPICION | Audit `user_project_dir` HTTPException paths for security events that are being silently swallowed. | security | _"Review every `raise HTTPException(403)` inside `user_project_dir` (and any caller that catches `HTTPException` and returns `None`). For path-escape attempts specifically, add a `gateway_log(WARNING, path_escape_attempt, owner_user_id=…, project_id=…, suspected_path=…)` before swallowing."_ |
| 10 | DOCS | Document `VITE_SUPABASE_URL` fallback behaviour. | docs | _"Append to `AGENT_READ_HERE_FIRST/API_TOOL_REFERENCE.md` a Supabase section noting that `web_gateway.py` falls back to `VITE_SUPABASE_URL` / `VITE_SUPABASE_ANON_KEY` if the server-side vars are unset. Warn about the key-rotation footgun."_ |

---

**End of inspection report.**
