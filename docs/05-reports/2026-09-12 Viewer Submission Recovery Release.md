---
tags: [type/report, area/reliability, area/ops]
updated: 2026-09-12
---
# Viewer submission recovery release

Story Atom [#130](https://github.com/House-Epoch/story-atom/pull/130) merged as
`5dfacb8cd4a848d08f1e06c8ad1db454f0e28b29`. Morpheus
[#775](https://github.com/House-Epoch/morpheus-wire/pull/775) merged and deployed
as `1de8515858d91480cfc651fac41527d526db2696`. Both tested-head trees exactly
match their respective merge trees. See [[Semantic Submission Recovery]] for
the runtime contract. No semantic prompts, model choices or topology changed.

## Released verification

- Both Railway services run the exact Morpheus merge; SSH independently verified
  actual Story Atom equals the pin above on web and worker.
- Web deployment `a0d9f403-cfb2-4d9f-b036-91d9025a4128`; worker deployment
  `582d329b-ca78-43d4-8977-4adfaf7972cb`; both succeeded.
- Migration `20260912215025_ms_semantic_submissions` applied and recorded.
  RLS is enabled; anonymous/authenticated roles cannot read journal tables or
  execute the journal RPC. Service execution is fenced by the RPC.
- [CI 34723241772](https://github.com/House-Epoch/morpheus-wire/actions/runs/34723241772):
  all four jobs green. Backend 4,721 passed, five skipped, one deselected;
  frozen package/Studio contract suite 10 passed; dependency audit clean.
  Full local PostgreSQL suite: 535 passed.
- Upstream full suite: 1,862 tests and 3,263 subtests passed, with the exact same
  189 failing identities as its main baseline and no new failing identity.
- [Live probe 34724118706](https://github.com/House-Epoch/morpheus-wire/actions/runs/34724118706):
  three signed-in smoke checks passed, zero gateway stalls in 180 log lines.
  Gateway p95: ready 355 ms, version 214 ms, auth configuration 216 ms,
  auth lookup 410 ms, all below the 1,500 ms budget.
- Viewer provider window 1,800 seconds; preparation and persistence each have
  a separate 120-second allowance. Adapter idle window 2,040 seconds;
  semantic watchdog 2,160 seconds. Verified on both deployed services.

## Orchid remains blocked without another purchase

Project: `orchid__fresh_director_v2__20260912_1789198112557_48wptyg0gy2nzfer91f8n7832a`.
Job `8c5009e8-19f1-4465-a578-ce2b0b4e3ddc` remains terminal error with
`storyatom_outcome_unknown`; its terminal timestamp is unchanged. The migration
created durable warning `semantic-outcome:8c5009e8-19f1-4465-a578-ce2b0b4e3ddc`,
marked `legacy_identity_missing=true`. No new submission-journal row exists
for this project.

Current cloud checkpoint SHA-256:
`0423c3f14e16a18826ffe48ee322b04509d250a480a42b4216e882c84e2989af`.
A local rehearsal from these hash-verified cloud bytes retained all 76 paid-call
rows byte-for-byte, verified the existing Chrono publication receipt and
484 chronology / 406 speech counts, and blocked legacy Viewer before any
provider request. This rehearsal is not a live paid transport experiment.

Signed-in Studio after deployment still showed 0 credits used and wallet 8,018.
Dialogue, Chrono and Viewer purchases during this release: zero. Arc's earlier
provider-reported cost is $0.4766593. Viewer #76 has no saved response, usage
or retrieval ID; its cost remains unknown, not zero. A `started` ledger row
does not override the terminal job.

## Capacity evidence and remaining decision

The Viewer input prefix is 601,686 bytes for 484 events. Its actual input/output
tokens, reasoning duration and provider charge are unavailable. Two complete
historical 24-event responses used 9,159 and 21,618 output tokens. Their observed
per-event rates scale to 184,707–435,963 tokens for 484 events, above the
131,072-token provider ceiling and 104,857-token safety threshold. This is a
planning estimate from a different graph, not a prediction of the missing
response. The malformed historical response was excluded.

Legacy synchronous chat has no declared retrieval operation. Future xAI
deferred requests save acknowledgement IDs for GET-only recovery; successful
retrieval is single-use within 24 hours. A lost POST acknowledgement or
interrupted one-shot retrieval remains blocked. No automatic expiry or
replacement-purchase policy was invented.

Orchid requires provider evidence or an explicitly approved bounded
reconciliation policy, followed by a capacity decision, before replacement
can be considered. Authored revision, generation package, references and v2
media remain blocked.

## Studio copy follow-up

The narrow follow-up makes the Project document and journey cue use existing
authoring execution authority over stale project stages. Stopped repair has
no working animation; active authoring belongs to Project, not World. Empty
dialogue reads “No dialogue in this moment.” Existing story content remains
available. No layout, dispatch or recovery permission changed.

Focused component/journey tests: 11 passed; TypeScript and targeted lint passed.
The in-app browser fixture showed the corrected repair labels, preserved silent
moment and blocked Frames/Video.

[#776](https://github.com/House-Epoch/morpheus-wire/pull/776) passed all four
checks ([CI 34724762969](https://github.com/House-Epoch/morpheus-wire/actions/runs/34724762969))
and deployed `bb4ff0767b8d3f7529cc70fbd9dc008e3d59d1fd` on both services with
matching pins. The [deployment probe](https://github.com/House-Epoch/morpheus-wire/actions/runs/34725597516)
passed. However, the owner-signed-in Orchid browser check found the silent-event
copy fixed while “Creating” remained. This was not accepted as a complete UI fix.

The follow-up extracts Navigation's existing worker-execution selection for all
three surfaces. The workspace snapshot can lag the worker row; the failed
`atom_outline` execution (`storyatom_outcome_unknown`, system recovery) must
outrank both that snapshot and old preproduction replanning. Component tests and
the browser fixture now reproduce this actual disagreement instead of supplying
identical workspace and worker states. No selection priority or dispatch behavior
changes. The activity strip also retains unresolved authoring failures instead
of treating them as superseded by an inferred reference phase. Its stopped
status is independently tested. This correction requires its own CI, deployment
and live Orchid check.

[#777](https://github.com/House-Epoch/morpheus-wire/pull/777) subsequently passed
all four PR checks and deployed `83c27c0fe6b327980b466550ce584b33af3cbc37` to
both web and worker. Both report actual Story Atom equal to the expected
`5dfacb8cd4a848d08f1e06c8ad1db454f0e28b29` pin. The
[post-deploy probe](https://github.com/House-Epoch/morpheus-wire/actions/runs/34726797142)
passed three signed-in checks with zero gateway stalls across 110 log lines;
the highest route p95 was 418 ms against a 1,500 ms budget.

The owner-signed-in browser reopened the same Orchid project on this exact
revision. Header, Project tab and document all showed “Story needs repair.”
World had no “Creating” cue; Frames and Video remained disabled. The silent
event showed “No dialogue in this moment.” Credits used remained 0 and the
wallet displayed 8,018. No recovery or provider action was invoked.
