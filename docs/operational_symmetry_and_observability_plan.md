# Operational Symmetry & Observability Enhancement Plan
## Consolidated Implementation Roadmap from Architecture & Alerting Reviews

**Status:** Active — Pending Implementation  
**Created:** 2026-04-23  
**Source Reviews:**
- `Web_and_Worker_Service_Operational_Symmetry`
- `Automating_ScreenWire_Exception_Audits_and_Alerts`
- `Test Report: PR #16 — Live Site E2E Demo` (pre-existing worker failure observation)

---

## Overview

This document consolidates two independent technical reviews into a single execution plan. The first review focuses on architectural documentation and cross-service operational symmetry between the web gateway and worker sidecar. The second review targets observability, error handling, and boot-sequence reliability.

**Guiding Principle:** All changes are structural or documentation-level enhancements. No core pipeline logic (graph construction, asset generation, composition) is modified.

---

## Pillar 1: Web / Worker Operational Symmetry
*Source: Web_and_Worker_Service_Operational_Symmetry review*

### 1.1 Side-by-Side Architectural Comparison

**Goal:** Restructure the architectural overview to explicitly compare web and worker storage lifecycles side by side, demonstrating that both services operate symmetrically under the hood despite different outward-facing roles.

**Current Problem:**
- Documentation fragments the core logic of the two services
- Shared resource lifecycles are treated as isolated steps
- The cohesive design of the ephemeral storage model is obscured

**Required Changes:**

| Section | Web Service | Worker Service |
|---------|-------------|----------------|
| Role | Gateway: auth, API requests, user-facing | Heavy-lifter: pipeline runs, video generation |
| Storage Threat | Massive temp files fill disk → container crash | Massive temp files fill disk → container crash |
| Ephemeral Strategy | Move data directory to ephemeral overlay | `unlink` after Supabase write confirms |
| Bounded Local Usage | Detach Railway volume on web | Delete-after-sync worker mechanism |
| Network Dependency | CDN brings assets back on demand | CDN brings assets back on demand |

**Documentation Actions:**
1. Rewrite the architecture overview section to present both services in a unified comparison table
2. Group the instructions for the **delete-after-sync worker mechanism** directly alongside the **detach Railway volume on web** steps
3. Explicitly state the shared engineering philosophy: "one rule applied in two different contexts"
4. Use the restaurant analogy (front of house / back of house / shared cleanup protocols) as the framing narrative

**Files Modified:** `docs/Architecture/00_architecture_summary.md`, `AGENT_READ_HERE_FIRST/MEDIA_DELIVERY.md`, `AGENT_READ_HERE_FIRST/OBSERVABILITY.md`

**Risk:** Very Low — documentation restructure only

---

### 1.2 CDN Asset Delivery — Fallback Paths & Edge Cases

**Goal:** Broaden the asset delivery and communication section to include specific fallback paths and observability checks for when primary CDN serving strategies encounter edge cases or network anomalies.

**Current Problem:**
- Documentation thoroughly details the happy path (CF cache HIT)
- Silent on what happens when signed URLs expire mid-session
- No documented behavior for cache-control header failures during upload
- No handling defined for corrupted partial downloads in local Supabase mirror cache

**Required Changes:**

#### A. Cache-Control Failure Fallback
- Document the expected behavior if the immutable cache-control flag fails to apply during upload of composed frames or video clips
- Define the fallback metric to watch: unexpected spike in Supabase egress for a specific asset pattern
- Explicitly state whether the system falls back to origin-server fetching or halts

#### B. Universal 404 Placeholder Standard
- Expand the existing bridge project cover 404 handler logic into a **universal fallback standard** for all assets loaded on demand via `mirror_remote_asset_to_cache`
- Make it clear: missing asset → 404 → UI gracefully shows placeholder
- This applies to thumbnails, frames, video clips, and reference images

#### C. Corrupted Partial Download Handling
- Document the expected behavior when a network blip occurs mid-fetch into the local Supabase mirror cache
- Required behaviors:
  - Checksum validation on every cached file before use
  - Auto-retry with exponential backoff on checksum mismatch
  - Wipe corrupted partial files from cache immediately on detection
  - Log the failure with correlation ID (see Pillar 2)
- Example scenario: 19MB 4K frame drops a packet at 18MB — corrupted PNG must not be passed to the video pipeline

**Files Modified:** `AGENT_READ_HERE_FIRST/MEDIA_DELIVERY.md`, `handlers/frame.py`, `handlers/reference_pack.py`, `workers/supabase_pipeline_worker.py`

**Risk:** Low — mostly documentation; code changes are defensive additions

---

### 1.3 Cross-Service Tracing Protocol

**Goal:** Elevate the event sync instructions into a unified cross-service tracing protocol by establishing standardized data injection practices before hard character limits are hit.

**Current Problem:**
- Tracing methodology is buried in disconnected gotchas
- 2000-row limit and 4000-character JSONB truncation cap are difficult to navigate
- Truncated stack traces lose the most important part (the exact line of failure)
- Operators must manually align messy timestamps across different servers

**Required Changes:**

#### A. Mandatory Correlation ID Injection
- Introduce a **mandatory logging template** that injects a shared `correlation_id` (UUID4) into the JSONB `details` field for every single event
- The web service generates the correlation ID at the start of every request
- The ID is passed down through every function, every database call, and every log line
- The ID crosses service boundaries via payload when the web service dispatches to the worker

#### B. Operator Navigation Guide
- Document exactly how an operator uses the correlation ID to jump from a truncated SQL row to the raw Railway stdout logs
- The database event is an **index card**, not the full novel: "Something broke. Here is a brief summary and the correlation ID. Go to the raw logs to read the full story."
- Provide the exact command: `grep <correlation_id> <railway_stdout_log>`

#### C. Unified Event Sync Instructions
- Replace the disconnected gotchas with a cohesive investigation manual
- Document the **why** and **how** of the limits:
  - 2000-row limit = UI polling table performance constraint
  - 4000-char truncation = necessary to prevent database bloat and polling slowdown
- Establish the standard: truncated events must always include `correlation_id`, `service_origin` (`web` or `worker`), and `timestamp_utc`

**Files Modified:** `AGENT_READ_HERE_FIRST/OBSERVABILITY.md`, `graph/api.py`, `server.py`, `workers/supabase_pipeline_worker.py`

**Risk:** Low — additive logging fields; non-breaking

---

## Pillar 2: Automated Exception Audits & Alerts
*Source: Automating_ScreenWire_Exception_Audits_and_Alerts review*

### 2.1 AST-Based Exception Auditing

**Goal:** Shift the responsibility of exception auditing away from human memory and manual grep commands to automated pipeline constraints.

**Current Problem:**
- Developers are told to run `git grep -n "except Exception"` manually
- Text search is brittle: unusual line breaks, extra spaces, nested exceptions all evade grep
- Bare `except Exception` blocks swallow errors silently, never reaching the UI's recent failures strip

**Required Changes:**

#### A. AST Linter Rule (CI/CD)
- Integrate an AST-based lint rule using **flake8** or **pylint** into the CI/CD pipeline
- The rule must parse Python code structurally, not textually
- Block any PR that contains a bare `except Exception` block lacking a logging call inside it
- Allow a specific suppression comment (e.g., `# noqa: bare-except-ok`) for intentional error swallowing
  - Forces explicit acknowledgment rather than accidental omission

#### B. Pre-Commit Hooks (Local)
- Deploy the same AST linter as a **pre-commit hook** locally
- Prevents developers from committing swallowed exceptions to their branch in the first place

**Configuration Sketch:**
```python
# .flake8 or pyproject.toml entry
[flake8.plugins]
morpheus-except-check = morpheus_lint:BareExceptVisitor

# Rule behavior:
# FAIL: except Exception: pass
# FAIL: except Exception: return None
# PASS: except Exception: log_exception(e)
# PASS: except Exception: pass  # noqa: bare-except-ok
```

**Files Modified:** `pyproject.toml` (or `.flake8`), new `tools/morpheus_lint.py`, `.pre-commit-config.yaml`

**Risk:** Low — developer-experience improvement; can be rolled out gradually

---

### 2.2 Decouple Alerting from Personal Accounts

**Goal:** Remove the fragile dependency on a single project owner's personal Gmail inbox for critical infrastructure alerts.

**Current Problem:**
- Railway build-failed emails land in one person's Gmail
- Recommended fix in docs is a Gmail filter → Zapier webhook → Slack/Discord
- Single point of failure: owner leaves, changes filters, sets auto-responder, or goes on vacation

**Required Changes:**

#### A. Generic Shared Alias (Baseline Fix)
- Change the Railway project owner email to a **generic shared alias** (e.g., `devops@houseepoch.com`)
- Inherently broadcasts to the entire team, bypassing the single-employee bottleneck

#### B. Application-Level Webhook Alerts (Preferred Fix)
- Build a **Discord or Slack webhook integration directly into the Python codebase**
- Integration points:
  - `web_gateway.py` — gateway-level circuit breaker open events
  - `tierguard` modules — tierguard-level protection triggers
  - `workers/supabase_pipeline_worker.py` — worker continuous failure events
- The application itself pings the team instantly, entirely bypassing the email layer
- Sub-second alerting built into core logic

**Files Modified:** `web_gateway.py`, `tierguard` modules, `workers/supabase_pipeline_worker.py`, `.env.example` (for webhook URLs)

**Risk:** Medium — requires external webhook URLs and secrets management; must not block deploys if webhook is unreachable

---

### 2.3 Deep Readiness Probes & Boot Sequence Signaling

**Goal:** Eliminate false confidence in health checks and catch silent initialization failures before the structured logging infrastructure is online.

**Current Problem:**
- `GET /health` only confirms the gateway responds to HTTP — it says "I am turned on"
- Worker sidecar could be stuck in a silent crash loop; dashboard looks perfectly green
- Boot-stage errors (`worker_sidecar_spawn` or `worker_main_spawn` failures in `bin/start-service.sh`) never reach the structured SQL log sink
- Operators must manually read Railway raw stdout logs to diagnose restart loops

**Required Changes:**

#### A. Deep Health Check (`GET /health`)
- Upgrade the endpoint to perform a lightweight `SELECT 1` query to Supabase
- Returns:
  - `200 OK` only if the server **and** the Supabase connection are healthy
  - `503 Service Unavailable` if the Supabase connection is broken
- Document that this is a **readiness probe**, not just a liveness probe

#### B. Boot-Sequence Watchdog (`bin/start-service.sh`)
- Modify the bash script to fire a **one-shot curl webhook** on initialization failure
- Set a **watchdog timer**: if the script fails to emit the `worker_main_spawn` marker within a 30-second timeout, automatically fire the curl command
- The webhook sends a "flare gun" message to an external status monitor or chat channel:
  ```
  {"level":"CRITICAL","service":"worker","event":"boot_failure",
   "marker":"worker_main_spawn","timeout_sec":30,"host":"$HOSTNAME"}
  ```
- This catches the error in the exact gap where the system is usually blindest

**Files Modified:** `server.py` (health endpoint), `bin/start-service.sh`, `AGENT_READ_HERE_FIRST/OBSERVABILITY.md`

**Risk:** Low — additive health checks; boot watchdog is OS-level curl with timeout

---

### 2.4 Silent Worker Failure Detection & UI Correlation

**Goal:** Ensure backend worker job failures are never invisible to the UI or operators. A failed pipeline job must surface in the user workspace and in team alerts, not hide behind a progress bar that never advances.

**Real-World Evidence (Test Report PR #16):**
- Project `interknotted2_1776969776999` (Interknotted-2) has a **pre-existing** `worker_job_failed` event
- Error: pydantic validation error in `preproduction_build` job (return_code 1, stderr_signature `a1238c293e5143e7`)
- The workspace **still renders correctly** and shows "Building the narrative graph 44%"
- The failure is only visible in Railway raw stdout logs — the UI has no indication the job died
- This confirms a dangerous pattern: the UI polling mechanism shows progress state, but a failed job can stall indefinitely without escalating to the user or the on-call team

**Required Changes:**

#### A. Aggressive Worker Job Failure Propagation
- Every `worker_job_failed` event must write a corresponding `pipeline_events` row at `ERROR` level
- The event must include:
  - `correlation_id` (links to the original job claim)
  - `project_id` (so the UI knows which workspace to flag)
  - `job_type` (e.g., `preproduction_build`)
  - `return_code` and `stderr_signature` (first 8 chars of stderr hash for quick triage)
  - `failure_cause` — auto-classified bucket: `pydantic_validation`, `disk_full`, `supabase_timeout`, `unknown`

#### B. UI "Stalled Job" Detection
- The `WorkerNavStrip` / `SegmentedPhaseBar` must detect when the last `pipeline_events` row for a project is an `ERROR` and the project is still in a `BUILDING_*` status
- Visual treatment: replace the progress percentage with a **red failure badge** and a "Retry" CTA
- Copy example: `"Graph build failed — validation error. Click to retry or contact support."`

#### C. Alert on Stalled Projects
- Add a periodic sweep (every 5 minutes) in `web_gateway.py` or a lightweight worker heartbeat check
- Query: projects in `BUILDING_*` status whose most recent `pipeline_events` row is older than 10 minutes and is an `ERROR`
- Fire an application-level webhook alert (see 2.2B) with payload:
  ```json
  {"level":"ERROR","alert_type":"stalled_project","project_id":"...",
   "job_type":"preproduction_build","failure_cause":"pydantic_validation",
   "last_event_age_minutes":12,"correlation_id":"..."}
  ```

#### D. Pydantic Validation Error Hardening
- `preproduction_build` and other graph-building jobs must catch `pydantic.ValidationError` explicitly
- Log the **exact field path** and **invalid value** (not just the generic exception string)
- Write a structured event so the frontend can show a user-friendly message:
  - `"Project data format changed — please refresh the workspace."` (if schema drift)
  - `"Invalid character state detected in frame 23 — check the storyboard."` (if content error)

**Files Modified:** `workers/supabase_pipeline_worker.py`, `web_gateway.py`, `server.py`, UI components (`WorkerNavStrip`, `SegmentedPhaseBar`), `AGENT_READ_HERE_FIRST/OBSERVABILITY.md`

**Risk:** Medium — touches UI state rendering and job failure classification; must not false-positive on slow but healthy jobs

---

## Execution Order

```
Phase 0 — Documentation & Baseline:
  [ ] 1.1  Side-by-side web/worker architecture comparison (docs only)
  [ ] 1.2  CDN fallback documentation (docs + defensive code)
  [ ] 1.3  Cross-service tracing protocol (docs + logging fields)

Phase 1 — Developer Experience:
  [ ] 2.1  AST linter + pre-commit hooks for exception auditing
  [ ] 2.2A Generic shared alias for Railway alerts (ops change)

Phase 2 — Runtime Reliability:
  [ ] 2.2B Application-level webhook alerts (Slack/Discord)
  [ ] 2.3A Deep health check endpoint (Supabase SELECT 1)
  [ ] 2.3B Boot-sequence watchdog curl in start-service.sh
  [ ] 2.4A Aggressive worker job failure propagation to pipeline_events
  [ ] 2.4B UI stalled-job detection + failure badge
  [ ] 2.4C Alert on stalled projects (periodic sweep)
  [ ] 2.4D Pydantic validation error hardening
```

**Dependency Chain:**
```
1.1 ──→ 1.2 (fallback docs reference the unified architecture framing)
1.1 ──→ 1.3 (tracing protocol depends on understanding web/worker symmetry)
2.1 ──→ 2.2B (application-level alerts should follow structured logging standards)
2.3A ──→ 2.3B (deep readiness is the runtime counterpart to boot watchdog)
2.4A ──→ 2.4B (UI can't show failure badge until failure is written to pipeline_events)
2.4A ──→ 2.4C (alert sweep depends on failure events being in the database)
2.1 ──→ 2.4D (explicit pydantic exception handling should be enforced by AST linter)
```

---

## Testing Strategy

### Documentation Testing:
- [ ] New engineer onboarding simulation: can they understand the shared ephemeral storage philosophy without reading two separate manuals?
- [ ] Operator drill: given a truncated 4000-char event in the UI, can they locate the full stack trace in Railway logs using the correlation ID within 60 seconds?

### Code Testing:
- [ ] **AST Linter:** Create test files with valid/invalid `except Exception` patterns; verify CI blocks invalid ones and accepts suppression comments
- [ ] **Health Check:** Disconnect Supabase temporarily; verify `GET /health` returns 503
- [ ] **Boot Watchdog:** Introduce an intentional failure in `bin/start-service.sh`; verify curl webhook fires within 30s timeout
- [ ] **Webhook Alerts:** Trigger a circuit breaker open event; verify message appears in target Slack/Discord channel
- [ ] **Stalled Project Detection:** Reproduce the Interknotted-2 `preproduction_build` failure; verify the UI shows a failure badge instead of "44%" and the team channel receives a stalled-project alert within 5 minutes

### Integration Testing:
- [ ] Full deploy with all changes; verify no regression in pipeline event sync or UI polling
- [ ] Simulate mid-session signed URL expiration; verify graceful placeholder fallback
- [ ] Simulate corrupted cache file; verify checksum failure triggers retry + wipe + log event

---

## Risk Register

| Risk | Severity | Mitigation |
|------|----------|------------|
| Webhook alerts fail if chat service is down | Medium | Alerts are best-effort; deep health checks and Railway emails remain as backstop |
| Boot watchdog fires false positives during slow starts | Low | 30s timeout is generous; marker is emitted immediately before heavy work begins |
| AST linter blocks legitimate patterns | Low | Suppression comment `# noqa: bare-except-ok` allows explicit override |
| Correlation ID injection adds DB write overhead | Low | UUID is 36 bytes; JSONB column already exists; negligible vs. 4000-char limit |
| Signed URL expiration handling breaks caching | Low | 404 placeholder is already implemented for project covers; expand pattern is low-risk |
| Stalled-project alert false-positives on slow jobs | Medium | 10-minute age threshold + BUILDING_* status filter; tune threshold based on Phase 2 runtime telemetry |
| Pydantic validation error classification misses new error types | Low | Default bucket is `unknown`; classification table is append-only; operator can manually reclassify based on stderr_signature hash |

---

## Acceptance Criteria

- [ ] A new engineer can read the architecture overview and understand web/worker symmetry in under 10 minutes
- [ ] No bare `except Exception: pass` can be merged to main without explicit suppression or logging
- [ ] Critical alerts reach the team within 5 seconds of trigger, without passing through any personal inbox
- [ ] `GET /health` returns 503 if Supabase is unreachable; operators are never misled by a green dashboard
- [ ] Every event in `pipeline_events` table contains a `correlation_id` field
- [ ] Boot failures emit an external signal before the Python logging infrastructure is fully online
- [ ] All CDN asset fetches have documented fallback behavior for expiration, corruption, and cache-control failure
- [ ] A project with a failed `preproduction_build` job shows a failure badge in the UI within 30 seconds of the error, not a frozen progress percentage
- [ ] A stalled project triggers a team alert within 5 minutes of the job failure
- [ ] Pydantic validation errors in graph-building jobs log the exact field path and invalid value, not a generic stack trace

---

*End of Plan*
