---
tags: [type/report, area/studio]
updated: 2026-09-11
---
# Persisted Project and Export Probe

## Baseline and decision before implementation

Inspected main `1eca74cdeb51913b12e4330866a770b2bd6f39c0` (merged #761), with Story Atom pin `41152a7b15c48ed90869e38e4c5235a7783d54b0`. Dedicated branch: `codex/persisted-project-export-probe-20260910`. Production observations in the brief are supplied evidence, not a fresh production reproduction. No production data or paid jobs have been changed.

**Go:** extend the existing server workspace/presentation read boundary with a deterministic narrative document, preserving Story Atom IDs and explicit lineage. **No-go:** a new universal event identity, schema rewrite, or guessed legacy merge. Story Atom already owns chronology and typed many-to-many production coverage. A picture and a narrative event are not interchangeable. No new durable schema is justified by these two symptoms.

## Diagnosis

The export wizard calls bare `fetch` while the existing `OutputAPI.download` already supports authenticated binary downloads, refresh, runtime rebinding, Content-Disposition and external signed URLs without leaking Studio credentials. The wizard bypass is a concrete transport contract violation. Playback uses a different asset normalization/signing path and therefore does not prove download authorization works.

`ProjectScriptSurface` constructs a map by exact ID from outline sockets, outline packets and script pictures. A picture's evt_id becomes another Project card alongside the original chr_id. It also uses lane_seq and picture delivery_order as one global sequence, although these are different ordinal namespaces. `ProjectEvent` unconditionally says dialogue is being written whenever its array is empty. Neither missing content nor a local ordinal proves lifecycle or identity.

`scriptsPackage.events=[]` is expected: vendor `package/scripts.py` explicitly leaves beats/events in the store and emits containers/pictures. `package/outline.py` emits chronicle events and applies explicit dialogue `rewords` replacement. The browser did not consume all the server's dialogue/lineage information. Existing component tests only cover matching chr IDs and do not reproduce mixed identity families.

## Architecture and sources of truth

Story Atom store/graph → durable cloud checkpoint and handoffs → disposable hydration → `v15_graph` / `StoryAtomGraph` → `workspace_sockets` plus `presentation` packets → `workspace_snapshot` → authenticated gateway/runtime proxy → normalized API/WS snapshot → Zustand `hydrateWorkspace` → Studio.

`build_workspace_snapshot` already shares a `story_atom_graph_read_scope`; its cache uses hydrated filesystem signatures. This is an existing read-model boundary, not a reason to create a second story authority. World combines authored entities with produced reference assets. Storyboard/timeline/dialogue builders share graph/socket inputs; comic requires storyboard frame linkage because timeline clips can be absent. `primaryVisualFrameId` and multi-frame beat sets are production presentation associations, not narrative identity.

Typed Director preparation preserves `chr_ids`, `evt_ids`, `beat_ids`, dialogue IDs and revision stamps. `pipeline/production/output.py` selects accepted frames/clips and rejects stale acceptances; exports check the current acceptance fingerprint before assembly. Legacy output paths coexist with this newer accepted-output projection. Do not bypass either by treating a raw finalExport URL as current authority.

## Identity namespaces

| Namespace | Meaning / creator | Stability and consumers |
|---|---|---|
| chr_ | Story Atom chronicle; outline authoring | Canonical within project, not globally unique or authorization; outline, dialogue, coverage, Director |
| cast_, age_, state_ | Identity and appearance variants | World, reference selection, picture participants |
| loc_/location_, prop_, mode_ | Places and props/variants | World, production bindings; preserve exact authored IDs |
| scene_, page_, cut_ | Delivery containers | Different medium/ordering semantics; scripts and production |
| beat_, evt_ | Delivery breakdown | May have source_events/source_event_id or owning beat edges; never equate local sequence to chronology |
| frame_, panel_ | Picture units | Multiple per narrative event; may cover multiple chr IDs |
| dlg_, spk_, dlgx_ | Extracted, spoken, authored dialogue | Explicit IDs and rewords determine replacement; identical text can be distinct utterances |
| accepted take / clip / artifact IDs | Morpheus production and storage | Project/user/revision-scoped; export identity exists in production output |

`graph/cut.py` creates evt_<beat>_<position> with source_event_id. `graph/derive.py` declares beat.source_events → chr, scene/page.events → chr, frame.evt_id → delivery unit, and dlgx.chr_id → chronology. `graph/spine.py` already distinguishes identity from order and exposes unattached nodes. These are evidence for explicit traversal, not for matching ID suffixes or similar prose.

## Reconciliation policy

Read exact chr identity first. Traverse explicit source_event_id, chr_id/chr_ids, evt_id/event_id and beat source_events; preserve source aliases. A scene containing several chronicle events does not assign every frame to every event. Multiple possible owners remain separate with an AMBIGUOUS_EVENT_MATCH diagnostic. Missing owners remain visible and diagnosed. No fuzzy matching, index ID invention, sequence-only merge, or destructive persistence. Dialogue uses explicit IDs, source ownership and rewords; text equality alone must not remove repeated speech.

Subsequent read-only production inspection retrieved the reported completed film's graph and presentation packets. It contains five chronicle events, five beats, seven delivery events and seven pictures. Explicit beat `source_events` and picture `evt_id` paths associate all seven delivery events with the five chronicle events. The old union renders 5 + 7 = 12 cards. The projection returns five events with seven frame associations and no reconciliation diagnostics. No prose, sequence or ID-suffix matching is involved.

The selected three `spk_` records have text in the graph, but the presentation packets omit that text while retaining speaker/delivery fields. Exact-ID graph enrichment restores it. Two chronicle nodes explicitly assign `dialogue=[]`; these are silent moments. The resulting dialogue counts are `[0, 1, 1, 0, 1]`. The much larger extracted dialogue catalog is not all selected story dialogue and must not be rendered or classified wholesale as orphaned. The sanitized fixture retains this structural evidence with generic IDs/text; private source files are excluded from commits and deliverables.

## Exact export failure path

Video → wizard source `API.video.downloadExportUrl` → normalized `/runtime/<project>/api/projects/<project>/video/export.mp4` → bare fetch without Authorization → `web/proxy.py::proxy_runtime_http` → `require_authenticated_user` → 401 before project authorization or assembly. Export paths are deliberately absent from the query-token media allowlist. Keep that restriction. Use `OutputAPI.download`, which strips legacy query credentials and sends the current bearer to trusted API origins only. Proxy authorization checks owner/project before routing to `frame_review`.

The existing solution buffers a Blob in the browser. It is a minimal compatible stabilization, not proof of unlimited-size mobile downloads. Audit proxy buffering and document large-file limits; a future first-class authorized delivery/signed artifact flow should build on accepted artifact identity. Do not invent a long-lived bearer download URL.

## Scale, revisions and edge risks

Gateway ownership checks matter because service-role database access bypasses RLS. IDs alone never authorize. Share links are read-only credentials. Runtime proxy resolves the authorized owner/project before creating the backend. Cached hydration is disposable and must be reproducible from cloud state. Worker leases, spend fences, retries and accepted-output revision checks must remain untouched by UI stabilization.

WS `seq` rejects out-of-order normalized messages within a connection. It is not a durable project revision shared with polling or other pods. Zustand replaces same-project snapshots without a common monotonic revision fence. Do not pretend a hash or timestamp solves this. Two-client consistency across polling/WS remains a separate release risk requiring an authoritative persisted revision contract.

Test matrix: exact aliases, distinct similar events, identical repeated speech, rewrites, orphan frames/dialogue, repeated lane ordinals, partial→complete, failed partial, empty script events, film/comic scope compatibility. Split/merge and multiple narrative owners must not be silently conflated. Worker restart, duplicate jobs, revoked access, simultaneous edits, reference replacement, expired URLs and large binaries require integration proof beyond component fixtures.

## Sprint and validation plan

1. Capture regression failures for completed empty-dialogue cards, mixed IDs and the wizard's missing bearer before implementation.
2. Reuse authenticated OutputAPI; extend server presentation projection and make Studio consume it. Retain older snapshot readability during rollout. Add identifiers-only diagnostics and explicit lifecycle.
3. Run focused frontend/backend tests, fixture UI proof, applicable full suites, type/lint/build and auth positive/negative contracts. Report baseline failures separately.
4. Cloud gateway/worker recovery and two-client tests require an explicitly identified staging/test Supabase configuration. The local runbook forbids pointing ordinary local work at production. Deterministic fixtures are regression proof, not cloud-parity proof.

Migration: additive read contract, no database mutation, no ID rewrite. If real legacy ambiguity requires repair, persist a reviewed high-confidence mapping in a separate idempotent migration with source/revision evidence. No broad phase-2/3 migration is authorized by current evidence.

Deployment judgement before fixes: **not safe to call complete or deploy-ready**. Both reported regressions and missing cloud/revision proof remain open.

## Implemented stabilization

- `presentation.project_document` extends the existing server boundary. It is stateless, additive and read-only. It preserves project-scoped chronicle identity, explicit aliases, frame associations, dialogue ownership and explicit rewrites. Ambiguous mappings retain a separate delivery record and emit identifiers-only diagnostics. It does not persist guesses or add a competing database.
- `workspace_snapshot` publishes `projectDocument` inside the existing graph read scope. Projection errors are logged and do not blank the rest of a legacy workspace. The store hydrates/resets the additive field; Studio consumes it only for the matching project and supported version. The prior reader remains a rolling-upgrade fallback in a pure legacy helper, not the new reconciliation authority.
- Project cards use one display ordinal across the document and retain the event ID as the React key. Pipeline `CHR` labels become `Moment`. Explicitly missing dialogue remains visible as missing; completed records never claim writing merely because text is absent. Silence is recognized from explicit authored assignments. Project status is still the available activity signal; worker/project lifecycle disagreement is not fully resolved by this patch.
- The export wizard uses the existing authenticated `API.output.download`. Gateway MP4/PDF/ZIP responses stream raw chunks after existing auth and ownership checks. Streaming preserves status and response headers, releases the runtime inflight claim on completion/close, and does not retry after bytes are sent. No query-token allowlist, ownership rule or credential scope is weakened.
- The existing upstream assembly and browser Blob still have memory costs. This is bounded gateway transport, not a claim that arbitrarily large mobile exports are solved. A first-class current accepted-artifact delivery endpoint remains the appropriate follow-up if measured file sizes require it.

## Dependency and edge-case assessment

| Area | Boundary and evidence | Result / remaining work |
|---|---|---|
| Snapshot hydration, sockets, polling, worker snapshots | `web/workspace_snapshot.py`, `workspace_sockets.py`, `workspace_graph_data.py`, Studio `ProjectWorkspace`, `services/api.ts`, store | Shared read scope retained; one-connection WS sequence tested. No persisted revision spanning polling, reconnect and other pods. |
| Outline/script consumers | `ProjectScriptSurface`, `ProjectEvent`, `OutlineReview`, `OutlineStoryBrief`, `OutlinePackageView`, `ScriptReviewSurface`, `ScriptsPackageView` | Only Project journey consumes the additive document. Existing package/production readers and Story Atom contracts remain. |
| Lineage and rewriting | Story Atom graph derive/cut/spine, package outline/scripts, typed Director coverage | Exact aliases, beat ownership, graph edges, repeated utterances, explicit rewrites and ambiguity tested. No new-project fuzzy path. |
| World and media | Entity IDs, variant/reference bindings, existing display-name lookup | Existing entity links use raw IDs; navigation tests remain green. State/reference replacement under concurrent regeneration is not newly proved. |
| Frames, clips, current exports | `primaryVisualFrameId`, accepted output revision/fingerprint, Director coverage | Existing production identities untouched. Intentional multi-event coverage stays conservative/diagnosed; split/merge and primary-frame drift need broader production fixtures. |
| Film/comic and scopes | Existing project-scope normalization/journey helpers, fixture journey rendering | Film Frames/Video and comic Pages verified; legacy/current scope tests retained. Comic fixture is representative, not a downloaded production comic. |
| Export auth | Wizard → existing API helper → gateway middleware → authorized owner/project → runtime | Positive owner, missing token, expired token and other-user contract checks cover MP4/PDF/ZIP. Runtime/artifact assembly is mocked; this is not a live Supabase end-to-end download. |
| Concurrency and horizontal deployment | Existing cloud leases/checkpoints/revision-stamped accepted output | No shared process-local authority added. Worker restart, duplicate job delivery, concurrent export generation, revocation during an open stream and two real clients remain unproved. |

Diagnostics added: `UNMATCHED_EVENT_SOURCE`, `AMBIGUOUS_EVENT_MATCH`, `ORPHAN_DIALOGUE`, `ORPHAN_FRAME`, `DUPLICATE_CANONICAL_SEQUENCE`, `INVALID_COMPLETE_STATE`, plus projection-failure logging. Diagnostic payloads contain project/source identifiers, not story text. These are read diagnostics, not a persisted reconciliation audit or globally revisioned telemetry system. `STALE_PROJECT_REVISION` would require a real shared revision contract; it is not fabricated here.

## Local evidence and suite attribution

Baseline reproduction used untouched main in a separate worktree with only regression-test/fixture overlays. The old wizard sends no bearer and receives the deterministic 401 response. The old Project reader renders twelve cards for the sanitized production structure instead of five, duplicates mixed-ID events, and displays a false writing placeholder for completed missing-dialogue content. A fifth failing assertion checks the intended display-label change rather than a separate production failure.

| Validation | Result |
|---|---|
| Full frontend unit suite | 88 files, 611 tests passed. |
| Type check and production build | Passed. |
| Lint | Zero errors; existing `TimelineBar` hook-dependency warning remains. |
| Targeted backend projection/auth/snapshot/proxy contracts | 32 passed in the final run. |
| Full backend suite | 4,452 passed, 30 failed, 10 skipped. All 30 failures reproduced on untouched baseline: 26 in the first comparison, four in Story Atom adapter/consume-only comparisons. |
| Focused workspace + new document Playwright checks | 17 passed. Includes actual DOM-card retention during partial→ready enrichment and mobile comic rendering. |
| Broad local Playwright, excluding cloud package smoke | 25 passed, five failed, nine skipped. All five failures reproduce on baseline: featured landing demo, restyle cost wording, three tablet legacy-tab assertions. |
| In-app browser inspection | Completed sanitized film shows five numbered moments and three lines; mobile representative comic shows Project/World/Pages. Fresh film tab console has no warnings/errors. |

The full backend run preceded the final projection-error isolation guard and canonical-ID precedence regression; the affected snapshot/projection/auth/proxy tests were rerun after both changes. Frontend unit results use separate locked dependency installs for both worktrees. Earlier shared-dependency cache failures were eliminated before final comparison; they are not attributed to product code.

Proof logs: `baseline-production-fixture-regressions.txt`, `production-shape.txt`, `full-frontend-final.txt`, `full-backend.txt`, `baseline-backend-selected.txt`, `baseline-backend-remaining.txt`, `workspace-e2e-isolated.txt`, `full-e2e.txt`, `baseline-e2e-remaining.txt`, `final-targeted-last.txt`, `lint-final.txt`, `types-final.txt`, `build-final.txt`. These are local artifacts supplied with the report, not runtime dependencies.

## Staging finding and final release judgement

Read-only inspection found Morpheus `dev` and `rebuild-staging` Supabase branches, both reporting `MIGRATIONS_FAILED`. Their migration histories differ (107 and 59 entries respectively). The similarly named `storyhouse-media-staging` project has a different application schema and is not evidence of a usable Morpheus target. The configured original local environment explicitly points at production. It was not used to launch a local gateway or worker. No credentials, migrations, cloud jobs, project state or paid generation were changed.

**Go for review of this bounded stabilization; no-go for claiming deployment readiness or the full definition of done.** The two reported defects are reproduced and corrected in deterministic local proof, including a sanitized copy of the actual film's structure. CI is not green by local equivalence because baseline suites already fail; cloud parity, true two-client revision consistency, recovery and large-file/end-to-end delivery proof remain outstanding. Nothing was merged or deployed.

Next sprint: establish a healthy non-production Morpheus branch at the required migrations; run the real gateway/worker with test accounts and storage; verify owner/nonowner and revoked/expired downloads, persisted film/comic exports, scratch-discard recovery, duplicate delivery and two-client reconnect. Separately design the smallest persisted revision fence shared by snapshot writers and clients. Do not retrofit sequence-derived universal IDs. Phase 2 identity replacement and Phase 3 guessed legacy migration remain **no-go** on current evidence.
