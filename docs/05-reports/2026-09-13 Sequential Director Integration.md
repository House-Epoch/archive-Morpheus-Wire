---
tags: [type/report, project/morpheus-wire, sequential-director, integration]
updated: 2026-09-13
status: blocked
---
# Sequential Director integration: BLOCKED

This is a scoped implementation increment, not `READY_FOR_DIRECTOR_REVIEW` for
the complete product. The smallest blocking runtime requirement is a new-profile
production bootstrap that consumes the durable semantic handoff without legacy
scene/look/CoveragePlan prerequisites (handoff section 2 / Q05). The adapter and
vendor now support the opt-in profile, but the real Studio/API scheduler does not
select it. Enabling the opt-ins now would expose incomplete execution paths.
Rolling direction, verified material attachment, the new prompt release,
qualified provider routing, resumable finishing and progressive Studio remain
required. None is waived by this report.

## Exact revision boundary

| Identity | SHA / disposition |
| --- | --- |
| Consumer main, refreshed | `5cf1f70c5621ca9eed765035de5f22b6abc4340e` |
| Consumer integration base / #785 | `aa801f2fe8629fe0175bcede6397af80421b16bc` |
| Initial #787 reviewed head | `d86e66ad99649113481569b344bd8bc77ac9d590` |
| Updated #787 merged head | `5fe5d2ae1f0c3812df4ea58fdbfad204a6c00c40` |
| Final consumer executable candidate | `cc3053cf44d50e0e619ea3e82872d7e74cb5d9f2` |
| Vendor main / integration base | `d050322f5b1fcf96f141b0a1b4e1cd1e837e0251` |
| Vendor #134 merged head | `76e52ba99bccf2b75fdc7e36dbc86c7ea93b2c9d` |
| Vendor #135 merged head | `a858b9baf11da2058c42bddf554f98d6e41b1a15` |
| Final vendor head and consumer pin | `e96a60ec305d6df540ab86e9870c9b663d6de124` |

Both repositories use owned `integration/sequential-director-20260913` branches.
The consumer PR is stacked on #785; the vendor draft is
[StoryAtom #136](https://github.com/House-Epoch/story-atom/pull/136), based on main.
The final consumer review commit adds this report/evidence after the executable
candidate above; its exact SHA is recorded in the delivery message and PR.
The existing developer workspace and other owners' branches were not modified.

`sequential-integration-evidence/revision-manifest.json` records changed paths,
Git object identities, prompt/migration paths and overlap dispositions. It is an
index, not a concatenated repository snapshot. Historical reports and releases
remain dated evidence. #783 is already an ancestor of #785 and was not merged
again. #760, #762, #692 and #708 were inspected, not blindly replayed. In
particular #762's authenticated/streaming export fix remains unported.

## Implemented in this increment

The vendor exports an executable semantic roster through its JSON subprocess
contract and saves `storyatom.semantic_only/v1` with a complete-output contract
at intake. Explicit expansion false remains false for new creative runs; old
creative-film behavior remains unchanged. New-profile re-intake cannot alter
saved freedom, scope, expansion, target or profile. Actual runner entry points
reject excluded, repeated and reversed waves before dispatch. Default CLI run
stops at Wave 3.5. Actual fake-provider dispatch counts cover strict and creative
selection; they do not prove complete authored narrative quality.

The consumer obtains this roster from the exact installed vendor, checks it
against the consumer contract, passes the profile to intake, and rejects
checkpoint policy downgrade. It suppresses the legacy automatic wrapping retry
for the new profile so failed response evidence is not silently replaced. The
synchronous subprocess boundary is for workers only and has a credential
allowlist and timeout; it must never run on the gateway event loop. This does
not activate the profile in Studio or create a new durable bootstrap.

The graph appearance resolver uses actual vendor projection records and exact
IDs: cast ages/ownership edges, event and lane, wardrobe base, all applicable
condition overlays and explicitly declared sides of mid-event state triggers.
It rejects stale/duplicate identities, ambiguous base states and incompatible
overlapping appearances. Late entrants, two ages, repeated appearances and
voice-only intervals have tests. It accepts only same-kind exact from/to
transitions with both endpoints applicable; ambiguous add/remove or cross-kind
transitions require input. No timing, scene, state or dialogue is invented.
The resolver cannot establish that the Director declared every entrant or that
an artifact actually depicts a state. Material creation and actual selected
provider attachment are not wired.

`ProductionRuns.create` can freeze the sequential policy into its cloud context
with matching source story revision and initialization frame target. Its
existing coverage prerequisite deliberately still fails until Q05 is replaced
through the new contract. A Storage double proves manifest round-trip without
scratch dependence; it is not a hosted Supabase integration test.

The unapplied additive migration
`20260913105750_ms_sequential_frame_position_guard.sql` makes the new run policy
immutable and enforces selected positions at the existing frame-slot table.
It locks the existing budget row first and performs a no-op row update so a
repeatable-read stale snapshot cannot admit a second last slot. Count is by
selected frame position: replay/retake needs no extra position, reuse in a new
position does. It changes no amount, receipt, retained request or artifact.
Nine real PostgreSQL tests exercise concurrency, repeatable read, replay/retake,
reuse, rollback, policy immutability, invalid initialization, historical behavior
and restricted function grants. These use minimal relational fixtures; full
acceptance RPC, fencing, stop and ledger integration with this trigger remain
unproved. See PostgreSQL's [locking](https://www.postgresql.org/docs/current/explicit-locking.html)
and [transaction isolation](https://www.postgresql.org/docs/18/transaction-iso.html)
contracts for the distinction between waiting for a lock and refreshing a
transaction snapshot.

The latest #787 Q01-Q03 corrections are included: verified depiction is distinct
from source ancestry; PROJECT and CATALOG are outside the opt-in stable prefix;
incompatible overlapping appearances fail. The actual decision callers still do
not provide trusted `depicted_states_by_artifact`, so the new reference policy
correctly fails closed and must not be enabled. Historical no-policy behavior
and retained paid request bytes remain authoritative.

## Requirement completion matrix

I = implemented code; W = real runtime wiring; T = executed proof; O = observed
hosted behavior. Partial means the specified sub-boundary only. A dash is missing,
not implicitly passed.

| Handoff requirement | I | W | T | O | Evidence / remaining requirement |
| --- | --- | --- | --- | --- | --- |
| 1: refresh, overlap, owned histories and exact pin | yes | yes | Git ancestry and pin fixtures | n/a | Manifest and separate baseline/candidate logs; full suites are not green. |
| 1: vendor body visibility / single summary | yes | vendor subprocess | SQLite/context and focused vendor suite | â€” | Actual downstream context and same-wave isolation; not provider quality. |
| 2: saved semantic profile and enabled roster | yes | vendor CLI, runner, consumer adapter | actual roster subprocess and dispatch fixtures | â€” | Studio/API activation and complete cloud handoff publication missing. |
| 2: scene-independent production | â€” | â€” | â€” | â€” | Legacy coverage/look prerequisites remain. No fake scenes introduced. |
| 2: exact source/grid/dialogue and cold restore | partial inherited | partial | broader existing tests, not full new journey | â€” | Complete hash/closure and Supabase scratch-discard journey missing. |
| 3: rolling treatment and one-next-decision cursor | â€” | â€” | â€” | â€” | Durable whole-story treatment, trusted coverage and scheduler missing. |
| 3: atomic frame positions | yes | database trigger, unapplied | 9 isolated PostgreSQL checks | â€” | Full run fence/stop/acceptance RPC integration missing. |
| 3: coverage, speech and final completeness | pure declarations | â€” | helper only | â€” | Trusted requirements and actual delivered speech/export missing. |
| 4: graph-to-appearance resolution | yes | vendor contract API | real graph projection cases | â€” | Consumer preparation and material lifecycle missing. |
| 4: actual clip-wide state references | partial validator | â€” | adversarial selected/depicted helper tests | â€” | Trusted catalog/attachment context, required-reference freezing and actual attachment missing. |
| 5: exact Director renderer prompt release | â€” | â€” | old package checks only | â€” | New immutable release/schema/assembler/parser/compiler required. |
| 5: provider-aware tools, routing and total cost | â€” | â€” | â€” | â€” | Eligibility/account qualification and combined-input adapter missing. |
| 5: geometry and resumable finishing | â€” | â€” | â€” | â€” | Selected-take upscale/assembly persistence and media proof missing. |
| 6: durable progressive publication and Studio | â€” | â€” | â€” | â€” | Atomic outbox/revision authority and central UI ordering missing. |
| 6: trace lineage and cache metrics | inherited partial | partial | no complete new trace proof | read-only snapshot only | No invented cache hit/latency values. |
| Failure proof across every paid boundary | inherited partial | partial | existing recovery suite plus narrow new fixtures | â€” | Full scratch-discard cloud journey and reconciliation missing. |
| Strict/creative long-form source-to-delivery | â€” | â€” | â€” | â€” | No provider calls or manual final playback performed. |

## Required quality addendum Q01-Q22

| Gate | Status and evidence |
| --- | --- |
| Q01 depiction vs ancestry | Latest existing-plate/catalog contract included; exact catalog/byte checks tested. Actual decision caller wiring is missing. No new certification stage. |
| Q02 stable cache prefix | Updated foundation tested; no live caching claim; experimental paid calls must restore retained bytes. |
| Q03 overlapping appearances | Both foundation and graph resolver reject conflicts; actual media continuity remains unobserved. |
| Q04 exact renderer prompt | Missing new immutable release and actual submission pass-through. Old releases preserved. |
| Q05 scene-independent bootstrap | BLOCKING: new profile reaches adapter/runner but real scene-free run admission does not exist. |
| Q06 frame and coverage authority | Additive trigger plus nine PostgreSQL tests; full fence/stop/RPC and trusted coverage remain missing. |
| Q07 operational tools and routing | Missing new tool loop and eligible route/cost proof. No research-only route activated. |
| Q08 combined opening and identities | Missing qualified profile/adapter. No claim that account supports documented xAI capability. |
| Q09 stacked CI | Added the exact stacked PR target to the existing CI trigger; push/deploy triggers and protections unchanged. Actual hosted check outcome must still be inspected. Local logs are not a green CI claim. |
| Q10 dependency audit | Existing nonblocking audit policy unchanged; vulnerabilities not evaluated or waived here. |
| Q11 prompt/emit drift | Vendor complete-call boundary added and focused tests run; all enabled assembled prompts not audited end-to-end. |
| Q12 visual narrative quality | Missing representative output and independent visual rubric/proof. No toy-clip completion claim. |
| Q13 dialogue/audio/time | Missing actual listening, timing, voice and lip-sync proof. Resolver distinguishes visual intervals only. |
| Q14 finishing/delivery | Missing resumable finishing, final media geometry/playback and authenticated export proof; #762 still deferred. |
| Q15 progressive UI/accessibility | Missing implementation and browser proof. Required Browser skill and node execution tool absent in this session. |
| Q16 editing/invalidation | New saved-policy downgrade guards tested; descendant invalidation and revision-safe edits remain missing. |
| Q17 security | Trigger grants tested on synthetic roles; two-tenant API/Storage and untrusted-input tool-spend/security acceptance missing. |
| Q18 scaling/cost | Missing measured limits, long-form admission, total-cost route selection and cancellation proof. No thresholds invented. |
| Q19 durable recovery | Existing recovery tests and cloud-manifest double are narrow evidence; real new-profile Storage scratch-discard recovery missing. |
| Q20 observability | Railway/Supabase read-only snapshot retained; no new alerting, monitoring or complete lineage proof. |
| Q21 scope/criteria | Profile opt-in preserves other consumers. Comic/mixed completion not claimed. Numeric launch criteria remain undefined and unapproved. |
| Q22 provenance/independence | Exact pins, isolated Python and PostgreSQL evidence recorded; independent review, browser and finite authorized provider proof still required. |

## Test environment and interpretation

Python application tests run on Linux ARM64 / Python 3.12 in
`mw-sequential-tests:20260913`, with installed consumer/vendor requirements and
FFmpeg. `platform.txt`, `python-packages.txt`, `ffmpeg.txt` and image build log
record actual versions. Python requirements contain ranges, so this is a
resolved environment manifest, not an invented lockfile. Test containers use
`--network none`, no host credential environment and only owned fixture mounts.
Dependency/image downloads happen before offline test execution.

The original Windows ARM64 dependency attempt could not build native packages.
Linux tests replaced it. Windows worktree `.git` pointers are not usable inside
Linux. Initial pin-fixture failures are retained separately; full portable clones
fixed Git metadata. A later stale disposable deployment stamp caused six failures
at the final head; regenerating it from the actual vendor checkout yielded 71
passing tests. Production code was not weakened to accommodate these fixtures.

The command/result table and hashes are in `test-results.md` and
`revision-manifest.json`; raw selected logs are compressed under
`sequential-integration-evidence/`. Counts from separate suites overlap and must
not be added into a single acceptance total. Full suite failures remain failures.
The broad consumer suite was frozen before the latest #787 merge; the final
108-test suite covers the later foundation correction and vendor pin, not every
application path. Browser, hosted signed-in smoke and provider proof are
unexecuted. No HTTP check is substituted for browser verification.

## Recovery evidence and its limits

The existing recovery suite passed separately on baseline and candidate. The
new Storage-double run-context test restores the exact saved policy without
local scratch. Vendor SQLite reopen/frozen-context tests establish vendor store
behavior only. PostgreSQL transactions prove the narrow position guard survives
rollback and competing last-slot admission. None proves cloud restoration after
reservation, ambiguous submission, raw response receipt, upload, publication,
acceptance and assembly in the new source-to-delivery flow. Those interruption
fixtures must still use Supabase/Storage interfaces and discard worker scratch.

No paid canary occurred. There is no canary accounting reconciliation or new
provider receipt lineage to report. Historical requests, prompts, raw responses,
paid receipts and artifacts were not rewritten. The migration is additive and
unapplied; no money balance or production row was mutated.

## Read-only runtime observation

At 2026-09-13 10:38:36 UTC, the bounded Supabase snapshot still counted 27 complete
and 9 error jobs over 72 hours, including maintenance/mixed jobs. This is not a
customer success rate. Latest frame diagnostics remained
`production_input_required`. The new migration was absent. Railway reported
web deployment `d80ef049-85f2-43d8-af9d-d50e9ff30e56` and worker deployment
`fa9d4001-6508-4da2-a51a-2695b3af6ae3` SUCCESS. The fresh response did not expose
an executable commit, so the historical `3e69a425bb92` startup value is not
promoted to a newly verified runtime SHA.

The bounded `event_loop_stall` query returned no rows in its available range;
this does not prove zero stalls across the deployment. CPU/memory observations
do not establish gateway p95. No post-deploy probe was run because no deploy
occurred. Sanitized read-only evidence is `runtime-readonly.json`; variable
values, signed URLs, tokens and private story text are excluded.

## Release risks, rollout and rollback

Do not activate the opt-ins or request a paid canary from this increment. The
first next implementation is the scene-free run contract/bootstrap, followed
by durable rolling decisions, trusted appearance/material wiring, the immutable
prompt release, provider qualification, finishing and revision-safe Studio.
Complete offline acceptance, full migration/RPC/fence tests and security/browser
proof before proposing a finite canary. Independent review must assess the
same final consumer/vendor heads and base SHAs.

Issue #786 keeps protected-main merge, production migration, deployment and
paid generation as separate exact-operation clearances. No release operation
is requested or self-approved here. A future proposal must identify the exact
vendor and consumer revisions, migration hashes, prompt releases, executor
image, rollback image, run cohort and finite spend envelope. Changed heads or
bases invalidate prior clearance. No new user budget/approval UI is introduced.

After separate clearance, preserve compatibility in order: publish the exact
vendor dependency, install additive database guards, deploy compatible consumer
web/worker images, then enable only the tested new saved contract. Follow the
existing deployment runbook and require `python scripts/post_deploy_probe.py`
against the live URL with signed-in workspace smoke, gateway p95 and stall
evidence. Deployment SUCCESS alone is insufficient.

Rollback must first stop new-profile dispatch while retaining in-flight/unknown
provider work for reconciliation. Restore only an image that understands every
already-saved contract; do not send new-profile runs through legacy scenes or
rebuild retained paid input. Keep the additive guard and durable records until
all affected runs are reconciled. Pin/prompt rollback must preserve per-request
historical releases. Do not delete artifacts or reverse ledger history to make
the old image appear healthy. Exact rollback operations also require clearance.
