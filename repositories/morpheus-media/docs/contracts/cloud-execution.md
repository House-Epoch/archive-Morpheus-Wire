---
permalink: luna-portal/repos/morpheus-media/docs/contracts/cloud-execution
title: cloud-execution
type: note
---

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
8. Carry input media to the provider (`src/core/execution/provider-io.js`, migration v09). See "Input bridge" below.
9. Ingest provider outputs (`collect_provider_job`, `src/core/execution/provider-output.js`). See "Output ingestion" below.

`PROVIDER_DISPATCH_ENABLED` defaults to `false`, and only the MCP role can enable it. This branch is not the complete production conversion and should not enable dispatch in production yet.

## Temporary exact-request approval path

For integration verification there is a confirmed-session approval API, not an agent-callable approval tool:

- `GET /operations/jobs/:job`: review the exact frozen manifest.
- `POST /operations/jobs/:job/approve`: `{ manifest_hash, expected_version, approved_by_user: true, accept_unquoted_cost: true }`.

Both require an allowed Origin, a verified Supabase session belonging to the job owner, and configured current beta terms. A normal MCP access token cannot approve itself. Approval is bound to the exact manifest and source basis and expires after fifteen minutes. Duplicate approval does not extend its lifetime. This is an explicit single-request fallback, **not a replacement for the agreed pre-authorized spend budget**.

The SDK has not been changed to consume this API. No human consent or provider spending is fabricated by tests or deployment configuration.

## Input bridge

Higgsfield's `generate_*` tools take a Higgsfield media id (from its `media_import_url`) or a prior Higgsfield job id in `params.medias[].value`, never a Morpheus `asset_id`.

- `prepare_provider_job` takes `inputs` (a plan's `prepare.medias`: role and `asset_id`, in order) and `association` (the plan's association). Every input must be a ready asset of the same project and owner. The spec freezes `inputs`, `medias_field` (`params.medias`, beside the prompt field) and `association`; `params.medias` holds each `asset_id` as a placeholder, so the manifest hash and the approval cover every input and where the result lands. A host-filled `params.medias` together with `inputs` is refused (`provider_medias_conflict`).
- `execute_provider_job`, after the approval, source and live-contract checks and **before** the claim, binds each input to a provider value: the asset's recorded `provider_job_id` when Morpheus stored it from an earlier job on the same provider (reused, nothing imported); otherwise a five-minute signed URL, minted immediately before the call, is imported with the provider's fixed import tool (`media_import_url`). Bindings are written once per input to `mwcp_execution_inputs` (`bind_inputs`, approved and unexpired jobs only; a reused job id must match the asset's own). `claim` refuses a job with unbound inputs (`provider_inputs_unbound`). The dispatched arguments are the frozen arguments with each placeholder replaced by its binding, validated again against the live schema.
- **Approval decision:** import spends no credits and has no separate approval. It runs only inside `execute_provider_job` for an approved, unexpired job, so no asset leaves Morpheus unless the person approved the exact job that carries it, and it runs seconds before dispatch, inside the signed URL's lifetime. A failed import leaves the job `approved`, unclaimed and unsubmitted. Imports are not reused across jobs (provider media-id lifetime is not documented); provider job ids are.

## Output ingestion

`collect_provider_job` (state `response_received`) turns a provider receipt into stored media:

1. Read the provider job ids from the receipt (`job_id`, `jobs[].job_id`, `job_ids[]`). None and a tool error: `provider_failed` (`provider_reported_error`). None otherwise: `provider_receipt_unrecognized`, nothing changes.
2. Poll with the provider's fixed, read-only status tool (Higgsfield `jobs_wait`, at most 12 ids, at most 10 s). It is never the job's own tool, so polling cannot spend and needs no new approval, and it is not gated by `PROVIDER_DISPATCH_ENABLED`. Running jobs return `provider_status: "running"` and `poll_after_seconds`; nothing is stored.
3. All failed: `provider_failed` (`provider_job_failed`); finished without a result URL: `provider_failed` (`provider_output_missing`).
4. Each result URL: HTTPS on the default port to an allowlisted provider host (`OUTPUT_HOSTS`, extended with `PROVIDER_OUTPUT_HOSTS_JSON`; no IP literals, no credentials); every DNS answer must be a public unicast address (private, loopback, link-local/metadata, CGNAT, ULA, NAT64, 6to4, documentation and mapped-private ranges refused) and the connection is pinned to the vetted address, so there is no second lookup; no redirects; at most 50 MB (the bucket limit), by Content-Length and by streamed count; 60 s.
5. The MIME type comes from the bytes' signature (PNG, JPEG, WebP, MP4, WebM, MP3, WAV, Ogg) and must match the tool's kind and the declared Content-Type's top-level type. SHA-256 is computed by the service; PNG dimensions are read from IHDR.
6. `ingest_reserve` creates (or returns) one pending `mwcp_media` row per provider output (`unique(job_id, provider_job_id)`), `source: generation`, so concurrent collectors converge. The bytes are uploaded to the private `mwcp-media` bucket at that row's path with the service key.
7. `ingest_finalize` checks the stored object's size and type, marks the row ready with `sha256`, `input_revision` (the manifest hash) and provenance metadata (`morpheus.provider_output/v1`: job, manifest hash, provider, tool, model, stage, source host, input bindings), and in the same transaction links the frozen association through `mwcp_node_link` with `created_by_job_id`. A link failure is caught and reported as `association_error`; the stored asset stays ready. `link: false` defers linking for skills that inspect first; collecting an ingested job with `link: true` links it.
8. `ingest_complete` moves the job to `ingested`. A second result of the same provider job is stored with a suffixed `provider_job_id` and is not reusable as an input.

Higgsfield's completed-result shape and CDN host list were not observable without spending; the parser accepts `results[]`, `result_urls[]`, `url`-style fields and the allowlist names `.higgsfield.ai` and its CloudFront distribution. Both must be confirmed in the first authorized paid acceptance run.

## State and recovery

`prepared -> approved -> dispatching -> response_received -> ingested | provider_failed`

A response may be an asynchronous task receipt, a provider tool error or a result awaiting inspection. `response_received` does not mean succeeded, ingested, inspected or delivered. Only `collect_provider_job` mints ready media, and only from verified stored bytes. No job state marks a production stage complete; `ingested` media is still subject to inspection and the stage's own completion.

A lost response or an expired sixty-second dispatch lease becomes `needs_reconciliation`. Do not resubmit automatically. Cancelling is allowed only before dispatch. The dispatch lease is backend-only, never included in tool output. Credentials never enter manifests or events.

`get_execution_updates` accepts `project_id`, `after_seq`, and a maximum 100-event page. Persist the returned `next_seq` only after applying that page. Fetch successive pages while `has_more` is true. Never use a process-local notification as the authoritative event record. Read the changed job for current details. Sequence gaps from unrelated projects are normal and reveal no other project's content.

## Remaining release gates

These are required by the approved architecture, not optional improvements:

- **Pre-authorized spend budgets:** implemented as generation waves (v0.11, `migrations/20261016220000_mwcp_v11_generation_waves.sql`, `src/core/execution/waves.js`). The service counts one chunk of paid media from the graph (references with the media style samples, the cover, the Director Boards, the output clips or pages with voiceover lines), prices every item from the provider's own `get_cost` when connected or the dated price table, and freezes the itemized estimate with a ceiling of estimate plus 25%. The person approves the wave once in a confirmed browser session (`GET /operations/waves/:wave`, `POST /operations/waves/:wave/approve` with the manifest hash); for 24 hours, jobs prepared with its `wave_id` and an item key are admitted without a per-job approval, each atomically reserving its item's credits on its model (primary or fallback) against the ceiling. A cancelled or provider-failed job returns its reservation. The host never names a price: the SQL sums the items and computes the ceiling. Remaining: actual-cost reconciliation against the provider's billed credits, and a per-account standing budget across waves.
- **Durable async execution worker:** return a queued receipt immediately; claim and resume work inside the existing MCP service; verify provider-specific task IDs/status/result schemas; never retry ambiguous dispatch; do not rely on an HTTP request remaining open. The present bounded synchronous transport call is not that worker.
- **Provider output ingestion:** implemented as above (origin allowlist, DNS/address pinning, bounded download, signature/size/SHA-256, private Storage, atomic finalize with provenance and association). Remaining: confirm the live Higgsfield result shape and CDN hosts in paid acceptance, and move collection from host-driven calls into the durable worker below.
- **Production operation parity:** guided host-authored Story Atom through the CHR handoff, authoritative frame/video recipes, six-cell boards, inspections, continuity, targeted redo, reference reuse, current-cut assembly and audio. Do not replace the native host with an invented internal model API. Do not launch Story Atom scene/shot waves beyond the source handoff boundary.
- **Frontend delivery integration:** the existing SDK must consume committed job/media/stage contracts and revision updates. No claim is made that this branch changes its watchers or delivers its UI bundle.
- **End-to-end acceptance:** approved budget -> provider job -> async completion -> verified Storage bytes -> scoped node association -> cold-session reconstruction, plus crash/retry/revocation tests. Live paid acceptance requires explicit authorized spending; this branch performs none.

## Verification

`npm test` runs real SQL in PGlite, with confirmed-session identity and provider HTTP services as fixtures. New tests cover style composition, RLS/scope/audience/owner checks, idempotent preparation, separate approval, source/schema changes, single-use claims, response persistence, event replay and unknown-outcome recovery. `tests/provider-io.test.js` covers the input bridge (frozen inputs, no import before approval, signed-URL import, provider-job reuse, write-once bindings, unbound claims refused) and ingestion (address/origin/redirect/size/signature guards, running/failed/finished polls, idempotent reserve and finalize, provenance, association links and deferred linking) against a fake Higgsfield MCP server. Existing graph/OAuth/stage tests remain required. GitHub Actions uses Node 24, the production-supported runtime.

No Electron or SDK source is written, no second operational database is introduced, and no successful provider submission is represented as a completed film.