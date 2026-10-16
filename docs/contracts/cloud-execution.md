# Cloud execution conversion: backend work in progress

## Authority and source

Only `House-Epoch/morpheus-cloud-mcp` is changed. `House-Epoch/morpheuswire-cloud-sdk` is the independently deployed frontend. The Electron repository is a read-only reference. Do not run `scripts/sync-core.mjs` as part of this work and do not cross-deploy either sibling service.

Execution source: `House-Epoch/morpheuswire-local-electron` at `49b5ca9d144d03674e7d73a6c379886c85d8e656`:

- `pipeline/local_runner.py`: stage ordering, authority, immutable handoff, reuse and failure semantics.
- `pipeline/media_style.py` (blob `2f2a2afbaf1a47eafa882501725b335a0e9b203f`): eleven exact style envelopes, resolution precedence and prompt construction.
- The 352 hash-verified snapshots retain agent/skill doctrine and Story Atom contracts, plus the Electron source being ported (context packs, media routes, board and clip prompts, stage runner). Re-pin with `node scripts/pin-reference.mjs <electron-repo> --add <path>`.

The approved October 15 cloud architecture keeps the native host as the conversational director and reasoning engine. MCP owns deterministic execution, validation, state, provider routing and persistence. It is not a second LLM director. Local CLI execution and cloud host-driven execution are distinct transports, not interchangeable credentials.

## Implemented in this branch

The provider execution substrate now does real work, with fake providers in tests:

1. Compile the persisted project style, lane preset and authored subject in canonical order. Do not apply the single-frame preset to a six-cell Director Board.
2. Discover the connected provider's complete input schema, with bounded pagination. Validate the frozen arguments against that schema. No guessed model/argument mapping.
3. Store an owner-scoped, revision-bound request and a SHA-256 manifest hash in Supabase. Preparation is idempotent and does not submit a provider job.
4. Admit an approved request through an atomic compare-and-swap. Recheck the source, stage dependencies and live provider contract before submission.
5. Invoke the provider once using its user's sealed OAuth connection and the official Streamable HTTP client. Do not forward a Morpheus bearer to a provider.
6. Persist the provider response separately from media and stage completion. Unknown outcomes retain a durable claim and must be reconciled, never automatically resubmitted.
7. Emit replayable, project-scoped execution events. The frontend owns polling/subscription lifecycle and rendering; no frontend watcher code is added here.

`PROVIDER_DISPATCH_ENABLED` defaults to `false`, and only the MCP role can enable it. This branch is not the complete production conversion and should not enable dispatch in production yet.

## Temporary exact-request approval path

For integration verification there is a confirmed-session approval API, not an agent-callable approval tool:

- `GET /operations/jobs/:job`: review the exact frozen manifest.
- `POST /operations/jobs/:job/approve`: `{ manifest_hash, expected_version, approved_by_user: true, accept_unquoted_cost: true }`.

Both require an allowed Origin, a verified Supabase session belonging to the job owner, and configured current beta terms. A normal MCP access token cannot approve itself. Approval is bound to the exact manifest and source basis and expires after fifteen minutes. Duplicate approval does not extend its lifetime. This is an explicit single-request fallback, **not a replacement for the agreed pre-authorized spend budget**.

The SDK has not been changed to consume this API. No human consent or provider spending is fabricated by tests or deployment configuration.

## State and recovery

`prepared -> approved -> dispatching -> response_received`

A response may be an asynchronous task receipt, a provider tool error or a result awaiting inspection. `response_received` does not mean succeeded, ingested, inspected or delivered. These jobs cannot mark a production stage complete or mint ready media.

A lost response or an expired sixty-second dispatch lease becomes `needs_reconciliation`. Do not resubmit automatically. Cancelling is allowed only before dispatch. The dispatch lease is backend-only, never included in tool output. Credentials never enter manifests or events.

`get_execution_updates` accepts `project_id`, `after_seq`, and a maximum 100-event page. Persist the returned `next_seq` only after applying that page. Fetch successive pages while `has_more` is true. Never use a process-local notification as the authoritative event record. Read the changed job for current details. Sequence gaps from unrelated projects are normal and reveal no other project's content.

## Remaining release gates

These are required by the approved architecture, not optional improvements:

- **Pre-authorized spend budgets:** owner/project/provider/credit-unit scoped limit, max-single-job cost, auto-approval setting and expiry; server-verified quote bound to the exact request; atomic reservation against concurrent submissions; actual-cost reconciliation. A model-provided estimate cannot mint spending authority. Jobs inside an approved ceiling must not interrupt the user for each render. Unknown-cost requests cannot consume a numeric budget as zero.
- **Durable async execution worker:** return a queued receipt immediately; claim and resume work inside the existing MCP service; verify provider-specific task IDs/status/result schemas; never retry ambiguous dispatch; do not rely on an HTTP request remaining open. The present bounded synchronous transport call is not that worker.
- **Provider output ingestion:** verify allowed output origins and DNS/address safety, bounded downloads, MIME/signature/size and SHA-256; persist actual bytes in private Supabase Storage; atomically finalize the media record and provenance; associate with exact `(project_id,cid,scope)` versions. A URL or provider-completed flag alone is not ingestion.
- **Production operation parity:** guided host-authored Story Atom through the CHR handoff, authoritative frame/video recipes, six-cell boards, inspections, continuity, targeted redo, reference reuse, current-cut assembly and audio. Do not replace the native host with an invented internal model API. Do not launch Story Atom scene/shot waves beyond the source handoff boundary.
- **Frontend delivery integration:** the existing SDK must consume committed job/media/stage contracts and revision updates. No claim is made that this branch changes its watchers or delivers its UI bundle.
- **End-to-end acceptance:** approved budget -> provider job -> async completion -> verified Storage bytes -> scoped node association -> cold-session reconstruction, plus crash/retry/revocation tests. Live paid acceptance requires explicit authorized spending; this branch performs none.

## Verification

`npm test` runs real SQL in PGlite, with confirmed-session identity and provider HTTP services as fixtures. New tests cover style composition, RLS/scope/audience/owner checks, idempotent preparation, separate approval, source/schema changes, single-use claims, response persistence, event replay and unknown-outcome recovery. Existing graph/OAuth/stage tests remain required. GitHub Actions uses Node 24, the production-supported runtime.

No Electron or SDK source is written, no second operational database is introduced, and no successful provider submission is represented as a completed film.
