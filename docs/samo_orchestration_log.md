# SAMO orchestration log

Authoritative design: docs/samo/00-README.md through 11-board-detail-verbatim.md in Story Atom.
This is an execution record, not a spec amendment. Nik authorized supplemental Fieldy/FigJam review on 2026-10-19; evidence is in samo_review_evidence.md.

## Baseline verified 2026-10-19 UTC

- All twelve master documents read in full before builders were assigned; both copies match byte for byte (SHA-256).
- Story Atom began clean on samo at 684af099690508f8b26d685c9355b40bff429f2f.
- Morpheus Wire began clean on samo at 3b834ed.
- No archive/pre-samo merge, paid provider call, deployment, database migration or pregraph service deletion.
- Current user instructions and DECIDED WITH NIK override older prose.
- Passing a bounded package does not establish full pipeline acceptance.

## Current verified checkpoint — realignment review, 2026-10-19 UTC

This table supersedes the historical checkpoints below. Root reread the settled README, contract, pipeline and deployment requirements and reconciled actual code reviews, local test evidence, Git heads, builder boundaries and independent host observations. Full audit: samo_realignment_review.md.

| Package | Repo / approved commit | Root evidence and limit |
| --- | --- | --- |
| Source conversion / entrypoint | SA 8d3d6b6 | Source/diff/lockfile reviewed; 21 tests. Conversion is not a live-host ingestion pass. |
| Media geometry | MW e611ae7 | Actual geometry/tests reviewed; 10 tests. Complete compositors remain missing. |
| Media routes / estimates | MW cc1a502 | Actual diff reviewed; 12 tests. No live provider generation. |
| Contract v0.3 / forty-kind registry / immediate source preparation | SA 00625d9, 3ebfa03; MW mirror cd33ebb | Full-word IDs and exact forty kinds reviewed; 35 tests at checkpoint. Current durable integration is below. |
| Frozen four-input video compiler | MW acaedec | Actual prompt/diff/tests reviewed; 25 tests. Real reference assets/providers still unwired. |
| Code-issued node forms / validator | SA 8bd2e56 | Actual implementation and tests reviewed; 36 tests. HOST-SIZE BOUNCE OPEN: original 16–64 MB forms unusable. |
| Atomic authority storage | SA 75ebdc1 | Actual SQL/repository/tests reviewed; 21 real PostgreSQL tests. No hosted migration. |
| Exact host-filled stage pipeline / owner-scoped tools | SA 2f30b98 | Actual code and six skill bodies reviewed; 49 combined forms/registry/pipeline tests. No backend inference added. |
| Rehydration timeline placement foundation | SA b312939 | Actual SQL/helper/tests reviewed; 10 real PostgreSQL tests. Form wiring pending review. |
| Shared OAuth authority / MW private verifier | SA 1dc8c15; MW b75424c | Actual source/SQL/tests reviewed; 20 focused checks. Both remote samo heads independently verified. Transport mounts remain uncommitted. |

Test counts overlap across checkpoints and must not be summed as a unique coverage total.

## Current work and review queue

| Packet | Owner | Status / next acceptance line |
| --- | --- | --- |
| Compact forms + placement wiring | contract_audit | Bounced size; shared catalogs correction authorized. Preserve text-only forms and code-owned identity/edges. Benchmark actual MCP response and submission at 100/200 nodes and 30 moments; no speculative pagination or cap increase. |
| OAuth / two-MCP / web-home gateway mounts | host_proof_readiness | Root read initial mount code and bounced missing error reinforcement and SA host detection. Fixes reported 9/9 HTTP checks + homepage build; final root review pending. Only compact-response serialization thawed. |
| Workspace lifecycle / captured-workspace source append | storyatom_ingest | 12 local tests reported; bounded lifecycle packet being frozen. Real media style-image integration explicitly incomplete. |
| Canonical MW queue/history/outbox | morpheus_runtime | Local 18 tests reported; root actual-code review pending. Precise bounce: generated flag_id belongs in private envelope, not the exact five-field payload. Media asset families and request watermark integration missing. |
| SA media identity/history/current pointers | deployment_inventory | Proposal only; held to reduce review backlog and pending request-boundary decision. No implementation/deployment claimed. |
| Independent host verification | independent_host_validation | Active separate read-only lane. Old deployment/plugin baseline confirmed; first auth/source proof gate identified. No installation or live SAMO pass. |
| Widgets / remaining compositors | root / future bounded packet | Editable Figma review drafts exist but are unapproved. Visual expansion paused until first host slice. Missing geometry/behavior decisions remain logged. |

Immediate convergence target: compact forms + reviewed auth/source mounts -> deploy a bounded auth/source slice -> connect both services and prove shared auth, tool discovery, immediate run and source-to-graph behavior. This is partial proof only; widgets, full registry and media acceptance stay open.

## Bounces and corrections

1. Geometry grouping initially filled a split batch with points from the next batch. Bounced under 03 section8: take six consecutive workspace points, then split at top-level location changes. Builder corrected; tests cover the boundary.
2. Seedream route initially lacked a deterministic estimate entry. Bounced under 01 section4 and 04 cost wiring: APPROVE must show a real estimate, never silently zero. Builder added specified estimate plus unknown-model rejection test.
3. Cast edit output resolution needed explicit2k to satisfy 04/11 sheet geometry; builder scoped2k to those routes and verified live read-only provider quotes. Other edits retain existing resolution behavior.
4. Source package staged diff check caught a trailing empty line. Returned to same builder; corrected before commit.

## Questions for Nik

1. RESOLVED with Nik2026-10-19: retain Culture→World, Existence→World, Advancements→World, Events→World as explicit same-level exceptions.
2. RESOLVED with Nik2026-10-19: Time of Day→Setting is the fifth explicit same-level exception.
3. RESOLVED with Nik2026-10-19: only applicable specific parents required. Singular prefixes confirmed for the nine previously ambiguous plural level labels. Both spec copies updated to contractv0.3 with the complete40row table.
4. State scoring:11 says deterministic hints sum to confidence and flag at50%; exact weights, normalization and temporal-gap rule are absent. What formula is intended?
5. Visual contract:06 requires agreed Figma mockups and marks the prototype unreviewed. Which approved snapshot governs widgets and remaining compositor placement/typography?
6. Geometry:04 cast crop heights total1146 inside1152 without origins/gap placement;11 single-cast sidebar differs by2px;3–5-cast internal layout and reference sheet item dimensions/drop threshold are undefined. Tags and text bands lack placement/typography/overflow details.
7. Partial storyboard: splitting a six-point batch by location can leave fewer than6 frames, while generation still specifies a six-frame grid. What occupies unused cells, and how is clip duration/prompt adjusted?
8. Cover prompt: Fieldy confirms the cover workflow was approved, but10 still lacks the frozen GATHER PROJECT COVER prompt. Need the exact prompt text or approval of a concrete draft before freezing it.
9. Interrupted ingestion: after process restart during source preparation, should a persisted run resume automatically or become failed/interrupted? Existing loop has no recovery lease policy. No new policy chosen.

Resolved by supplemental evidence: the dependency table was recovered (no longer a missing-file question). Fieldy confirms the host or host sub-agent fills forms and repeats the loop; no server-side model should be invented. Already approved L5/workflow decisions do not need reapproval. Immediate source preparation is being ported independently of reasoning.

## Deployment observations

- Railway project20c05602-a62b-42ce-88a0-dddac63a07a2, environment8a9f7113-32e4-427e-b0cb-b4e25b7a6cef.
- Story Atom latest main deployment3cf6d734-05c9-45cf-b344-f5c81c1bfd0e failed: No start command detected. Entrypoint is fixed on samo, not deployed.
- Ordinary services still follow main; pregraph test follows test/cloud-pregraph-loop and is successful.
- No shared variables currently present. Supabase kvxxkubbdhexasypmvil healthy; no sa_* or sh_observations yet.
- Old media/job foreign keys depend on mwcp projects/story nodes; ownership must be inverted before dropping their targets.
- New storyatom-cloud-sdk repository absent. Existing unrelated dirty SDK files were left untouched.
- Existing connectors expose legacy tools, not the required new SAMO set.
- Required remaining gates: integration tests, deploy, acceptance on Julie, test-project reset, two-connector ChatGPT OAuth/tool/widget/live APPROVE proof. Then flag Claude testing for Nik with API-key fallback.

## Preserved pregraph provenance

- Branch test/cloud-pregraph-loop:8f3181bd00f7f25f163cf10e0bc78ca9747dc417.
- Baseline service/core.mjs, server.mjs, file-start.mjs, upload.mjs match that branch.
- Proven behavior is start → issue form → host submit → next, with status/SSE; it is not an autonomous inference worker.
- Pregraph service and volume remain until the required behavior is demonstrably ported and validated.

## Historical review gate — superseded by current checkpoint

- Immediate-source preparation package bounced: new preparation function still generated T_ ids, violating01/02. Same builder is migrating the generator and direct callers to time_point_* with the shared-registry builder.
- Video input package bounced: four-image order passed, but actual prompt retained superseded floor-plan/anchoring-moment directions and non-snake-case clip storage key. Same builder must implement04's frozen genre/verbatim-source template and canonical key.
- Additional open question: how should a required cast or prop reference sheet be represented when a board contains none of that category? No blank-sheet rule was invented.
- Registry builder is now implementing the confirmed v0.3 parent/prefix rules; storage builder is implementing the reviewed SA transaction foundation. Neither package has passed root review yet.

## Confirmed checkpoint

- Contractv0.3 and execution/evidence logs pushed: Story Atom00625d98a0667546d5fceca86f21b590dcf6a7c2; Morpheuscd33ebbeec0ebe8fd67f8c16af4a41d72c567d43. All12 doc pairs rehashed identical.
- Accepted shared40kind registry + immediate source preparation after identifier bounce: Story Atom3ebfa0369bc8ca09fb4d33dcaa4a3a17ea6dbf73. Root reviewed actualcode/diffs/newtests and ran all35 existing/current tests:35pass0fail. Remote verified. New timepoints canonical; run lookups reject traversal/legacyids; parent map matches02v0.3. Source readiness/errors remainFS-backed until storage integration.
- Next active packages: preloaded nodeforms/graphvalidator; exact stage pipeline; Supabase transaction repository; SAsharedtoken/private-service foundation; corrected frozenvideo prompt and trustedSA sourceDTO.
- Partial-board layout, empty reference categories and interrupted-source recovery were presented to Nik; no answers returned. They remain open, with no new policy selected.

## Root review checkpoint — video compiler and authentication foundation

- APPROVED / PUSHED: MW `acaedec6b06c7eada96be53d20dc0feaf92c2b50`, SAMO04 video and03 section9 exact input contract. Root read actual diff and new tests, independently ran25 focused/execution tests:25passed0failed. Exact frozen six-slot prompt, immutable source whitespace, four ordered inputs, canonical `clip_board_001`; no paid calls. Real private bridge and canonical media persistence remain next-package work; partial boards and empty category sheets remain unanswered.
- BOUNCE CLOSED: prior video compiler retained superseded floorplan/coverage/camera/performance prose and colon clip keys. Replaced with04 frozen template and01 canonical key.
- IN PROGRESS: SA storage transaction foundation, forms/validator and durable ingest integration. Root flagged concurrent source allocation; builder implemented graph-revision CAS and reported real PostgreSQL concurrent-source test passing. Root review of final integration remains pending.
- AUTH REVIEW: root read actual authority, repository, private handler, MW verifier, SQL migration and all new test code. Independent database/HTTP tests running. No hosted migration or connector proof yet.
- INTEGRATION FINDING: MW server auth swap alone is insufficient: existing database RPCs still use legacy MW token hashes. Media package must replace these with authenticated canonical SA owner/project scope. Web-home consent also currently allowlists only old plugin origins; mounting package will correct it.
- NEXT MW PACKAGE: canonical media/job persistence, widget approval gate, queued newest-request-wins, running-result history, SA outage holds and idempotent relinking; no hosted changes until root review.
- ENGINEERING SEAMS: code-owned continue/done text control allows unlimited form batches; advance=false commits without moving stage cursor. Merge/remove storage will preserve immutable history while excluding scrubbed truth from active graph and rewriting affected edges atomically under node-version CAS. Semantic decisions remain in spec-bound form compiler.

## Root review checkpoint — durable Story Atom foundations

- APPROVED / PUSHED: forms and validator `8bd2e56ccfbb7f6eb90cf185aeb520b0f11f0ded`; storage `75ebdc1fb72644c321af89f98d1be4af6bc8dc78`; exact pipeline and owner-scoped tools `2f30b98eee45c4f9dec8edb5cb6def088fd4d6f1`. Root read all actual new implementation and tests plus changed tracked diff. Independent runs:49/49 forms/registry/pipeline;21/21 storage, zero skips. Remote samo verified. These are bounded foundations, not full acceptance.
- BOUNCES CLOSED: living repairs lower-level parents; merge targets existing members; relationship and containing-location corrections replace old links; ordinary list edits replace wrong items; optional clearing keeps writes successful; audit outside active truth; reference-only dependent rewrites; multi-moment speaker/wardrobe scopes; on-screen empty speaker arrays; unchanged appearance/condition evidence cannot spread to other moments.
- NEW HOST-SIZE BOUNCE: realistic30-point forms measured16,360,152 bytes for100-node cleanup and63,937,800 bytes for200-node living, against256KB HTTP cap. Functional foundation tests do not establish practical host readiness. Same forms builder must compact catalogs/selection transport and preserve text-only immutable forms; raising cap alone is rejected. No deployment until repaired.
- AUTH FOUNDATION: independent20/20 database/HTTP tests passed. Gateway mounting review in progress; latest builder8/8 HTTP and homepage build reported. Root bounced missing role reinforcement in tool-error responses and absent Story Atom host detection. Provider credential-setup surface remains a cutover gate.
- IN PROGRESS: atomic timeline placement; workspace lifecycle/style library and active-workspace source append; canonical MW media queue/history/outbox; real SA media receiver; widget design drafts. Auth/migration/queue tests are local disposable PostgreSQL17 and fake providers only.
- NEW QUESTION FOR NIK:05 and10 build notes list cleanup RELATIONSHIP writes, but frozen10 cleanup explicitly says nothing fromL5. Development supports relationships; cleanup permission remains disabled pending resolution.
- NEW QUESTION FOR NIK: does newest media request mean persisted preparation/approval-card request, or only the request after APPROVE? Current candidate orders at preparation; this is not yet approved.
- SCOPE INTERPRETATION: sticky chat is exact host instruction. No trusted host chat ID is available; MCP/OAuth session is not treated as a chat or a user-global project lock. Explicit project selection is owner-checked each call. Expression agreement is host conversational judgment, not a newly invented backend confirmation widget; states and paid work retain their explicit widget gates.
- No hosted migration, deploy, connector installation, paid provider call, reset or live host proof has occurred. Pregraph service/volume preserved.
## Realignment actions and responsibility

- Root accepts that review packets grew too large and host integration came too late. Functional tests did not catch impractical form size; no production-readiness claim is permitted from isolated tests.
- Maximum target work in progress: two or three bounded builders, one independent host-validation lane, root reviewing each actual diff and retasking at each handoff. Avoid adding packages while completed work waits for review.
- Stronger reasoning remains appropriate for cross-repository authority, OAuth, transaction races, form invariants and final spec acceptance. Lighter models are recommended for scoped inventories, exact-name comparisons, repeatable regression checks and mechanical edits after a contract is frozen. No model switch or monetary saving is claimed yet; billing telemetry is unavailable.
- Root directly called the currently loaded Morpheus service_status: it identifies morpheus-cloud-sdk v0.4.0, role sdk. Registry shows76 legacy MW tools and5 test-loop tools; all five required new handoff names are absent. This is old-host evidence, not SAMO proof.
- Independent validator confirmed Railway remains on main for SA/MW/web-home. SA latest deployment failed; current MW/web-home successes are old builds. Full new services must be deployed and connected before host claims.
- First host slice may prove auth/source without workspace/media adapters. No ui:// widget resources or complete new media registry exist in the current mount; these remain later explicit gates.
- Remaining final gates: complete media/style/workspace integration, required tools, actual widgets and APPROVE, all spec media/compositors/editor/stale flows, observability, end-to-end Julie acceptance, test-project reset, ChatGPT live acceptance; Claude testing/API-key fallback afterward.
- No hosted migration, deployment, new connector installation, paid call, reset or live SAMO proof has occurred at this checkpoint.

## Additional host-conformity issue exposed by independent validation

- 08 DECIDED WITH NIK requires ONE shared token. Root reread authentication.exchange: each independent OAuth exchange creates a fresh access/refresh pair. Local tests establish one bearer accepted by both resources, not identical token reuse across two installed connector registrations. Literal shared-host-token conformity remains OPEN. Auth builder must establish a concrete technical proof/fix path; no silent reinterpretation or host-pass claim.

## Root transport recheck after the audit snapshot

Root read the actual response serializer, representative form fixture and HTTP/compiler test, then independently ran samo_form_http_tests.ps1:3 passed,0 failed,0 skipped. Actual cleanup response106445 bytes / filled submission90832; living response194820 / submission162989. No parser cap increase. Structured form is preserved, text contains exact stage instructions/reinforcement, and no private form context is exposed by these tests. Full compact-form implementation review and actual ChatGPT visibility remain pending; this closes the measured size failure for the benchmark, not full host acceptance.
