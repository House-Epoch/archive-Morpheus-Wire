
> Historical evidence recorded before the audience-context migration. Viewer behavior below is retired and does not define current execution; see [[Audience Context]].

# Fresh Orchid regression

## Release and intake

Morpheus #778 merged as `8e2cabc7dbe8248b34a41cbc83ec672388165b36` with
Story Atom #131 pin `f609fbcd5a1379746f35a9912668bff075060bf5`.
Both deployed services independently reported those exact revisions and the
fresh Viewer purchase capacity guard. Post-deploy probe run 34729670785 passed:
three signed-in smoke checks, gateway p95 at most 298 ms against 1500 ms budget,
zero gateway event-loop stalls. PR CI passed all four jobs, including 4731
backend tests and 10 frozen-package tests.

Created through signed-in Studio on 2026-09-13 at 01:10 UTC:
`orchid__clean_pipeline_v2__20260913_1789261813343_2jma43b3e0k4ryh7ca8m557vwa`.
Manuscript SHA-256 is
`9a1b7f434c4a41a6ca28785469033c8a8dece73dd8332bbb0f1c58d998dc9b5b`.
Film, strict fidelity, 24-frame budget, clear live-action style, expansion off.
Cloud intake has one canonical source and one derived pitch; pitch does not
contain the manuscript. Browser submission returned 200 with no captured
page errors or failing HTTP responses.

## First live boundary failure

Job `7a24b056-e0f3-4415-95bc-b743e2ed6995` stopped before provider submission:
`AttributeError: 'SupabaseClient' object has no attribute 'download_storage_object'`.
The semantic subprocess constructed the base HTTP client, while CloudArtifacts
requires the existing Assets domain for verified Storage reads. Injected
storage doubles in earlier tests masked this production composition error.

The isolated fix constructs Assets using the same configured credentials and
fence context. No provider protocol, retry policy, schema, or pin changes.
The new configured-host regression reproduces the exact failure before the fix
and passes afterward. It uses the real persistence client against HTTP Storage
and REST fixtures, deletes scratch, then verifies the same immutable artifact
through a newly configured host. Together with existing journal, capacity, and
artifact tests, 21 focused tests pass.

At 01:11 UTC: zero semantic submissions, no authored Dialogue or Chrono,
zero customer credit delta, wallet 8018. Old Orchid checkpoint remains exactly
`0423c3f14e16a18826ffe48ee322b04509d250a480a42b4216e882c84e2989af`.
The fresh project is retained for continuation after the fix is released.
No old Orchid retry or legacy replacement is authorized by this regression.

## Storage-client release and continuation

Morpheus #779 merged the exact tested tree as
`e1351953e29e6c6bce6c6350c41782829f359eba`. CI run 34729991060 passed all
four jobs: 4732 backend tests, 10 frozen-package tests, browser smoke, frontend,
SQL, and a clean dependency audit. Web and worker independently reported the
merged commit and unchanged #131 pin. Post-deploy probe 34730751217 passed
three signed-in checks, maximum gateway p95 362 ms, and zero gateway stalls.

At 01:35 UTC the owner resumed the retained fresh project through Studio's
Retry control. Its existing job became running with `Authoring your story...`
and matching dispatch/worker revision `e1351953e29e`. No old project action
was performed.

## Initial authoring and bounded choreography repair

The first pending synopsis request resumed as sequence 1, then was accepted;
no duplicate purchase was created. All xAI requests used durable deferred IDs.
Dialogue completed once as sequence 10: 200 Dialogue records, 375 mechanical
speech units, 14593 output tokens, finish `stop`, zero blocking problems,
recorded provider cost $0.448032.

Choreography sequence 12 returned four out-of-range source extents beyond the
1382-row canonical grid. Its complete raw response and $0.133202 cost remain
preserved as incomplete; no automatic replacement was purchased. The exact
request contains the complete source and explicitly identifies its row count.
Studio correctly disabled ordinary Retry for system repair.

A cold cloud read proved the incomplete frontier was waves 2.7, 3, 3.2, 3.4,
3.5, with all preceding submissions accepted and the old Orchid unchanged.
After that audit the existing authenticated operator resume route was invoked
once, scoped to the fresh project, expected checkpoint, exactly 12 submissions,
and no prior choreography replacement. The API accepted it at 01:48 UTC.
Choreography sequence 13 passed with 1840 output tokens and cost $0.178132.
Dialogue remained one call with unchanged counts. Chrono sequence 14 then
started as the first whole-graph chronology call.

## Chrono measurement

Chrono sequence 14 completed on its first call: 375 current chronology events,
375 speech-bearing events, 375/375 active speech units placed exactly once,
zero missing, duplicate, malformed, or unknown speech claims. Its 31508 output
tokens used 24.615625% of the 128000 ceiling. Finish reason was `stop`, blocking
problems zero, recorded provider cost $1.255982. The response is saved and its
submission accepted. This proves structural speech ownership; it does not by
itself prove that every silent narrative action is represented faithfully.
Relation, faction, and lore were subsequently accepted; Arc sequence 18 was
running at the next readback. Viewer had not yet submitted.

## Viewer preflight and deferred submission

After Arc acceptance, Viewer sequence 19 passed the live pre-purchase guard
for all 375 events: estimated 58938 output tokens against safety threshold
104857 and provider ceiling 131072. This is measured-sample extrapolation, not
a guarantee of response size. The proof is preserved in its immutable request
manifest with exact source/dependency and ordered-event identities.

Request fingerprint:
`90f04194238a3ded3d88dc9c361ba882092c3a6ab7b29196d27d8e5fbe1e8168`.
Submission ID `b607ef0f-6432-4f45-8376-b0d52d1b424e` durably acknowledged
provider request `d5e8365a-123b-93f3-b643-7877fd76f339`. Deferred mode is enabled;
there has been one Viewer submission and no legacy Orchid replacement.

Viewer returned a complete, saved response with finish `stop`, 19993 output
tokens, and recorded provider cost $1.149865. Decoding rejected it: its table
has 87 strings, but 864 references across 288 event rows address nonexistent
indices through 374. All 375 event IDs are present, but these missing semantic
mappings cannot safely be invented. No Viewer nodes were published. The three
already-dispatched sibling agents finished and saved their results, then the
wave stopped. Dialogue and Chrono remain at one call each; customer credits
remain unchanged. Capacity and deferred retrieval succeeded; Viewer semantic
validity did not.

The cold checkpoint
`42d285d786cff26d22fc15f3e42f4c256ee3b80eb864f5527200535c7b6d76ab`
also exposed a recovery selection bug: the completeness reader required a paid
receipt for wave 3.2 even under STRICT, where the pinned SDK never dispatches
DLGX. It therefore returned no narrowed frontier and would revisit the whole
outline. The isolated correction accounts for that inactive wave only under
explicit STRICT policy. Other missing waves and existing incomplete DLGX calls
remain obligations. The caller passes the persisted onboarding freedom.

Six new checks cover cloud upload/discard/restore, STRICT and balanced policy,
unknown policy, another missing wave, an existing DLGX failure, and agreement
with the published SDK roster. Fifty focused checks pass. Applying the new
read-only reader to the exact production checkpoint selects only wave 3.5 and
does not change any cloud pointer or paid record. Release verification remains
required before one bounded Viewer replacement; no such replacement has yet
been submitted.

A further credential-free cold audit found Presence assignment fields leaking
into earlier and concurrent semantic inputs. Story Atom #132, merged as
`df2a148f4ed392f03664b559bf53633aac0eaf31`, excludes only those later-owned
fields from these request views. The real repaired reader reproduces all
original request and accepted-artifact hashes for Dialogue, Chrono, movement,
states, and Presence; Viewer alone remains incomplete. The graph and all 22
paid-call rows are unchanged. A replacement receives bounded text-index
validation feedback bound to the exact prior request, without synthesizing
missing semantics or resetting the repair budget.

SDK focused validation: 20 passed and 44 subtests passed. Frozen full suite:
189 failed, 1,897 passed, 3,277 subtests passed; no new or removed failure
identity against published f609fbcd. Both consumer pin authorities now target
the merged SDK commit. Full consumer CI and deployment gates remain pending.

## Verified recovery release and second Viewer result

Morpheus #781 merged as `2b0f8e822c99831e672e4ae32e0c533f589a1504` after all
four CI jobs passed (4,738 backend, 10 package). Both services deployed that
exact commit and SDK df2a148, with no pin override. Live probe 34733697221
passed three signed-in tests, worst gateway p95 394 ms and zero stalls.
A fresh actual-runner cold rehearsal reused all five accepted parent/sibling
agents without provider access and left every paid row unchanged.

The guarded operator resumed only wave 3.5. Viewer #23 durably acknowledged
`037fda72-a23c-98bc-9c32-79094e05e228`, submission
`13fb0581-9f2a-4cfd-ad9e-83d3ed26e341`. Both dispatch and worker revisions
were 2b0f8e822c99. The exact diagnostic and capacity gate were present.
It returned 17,814 output tokens, finish stop, recorded cost $1.216449.
The response has all 375 rows but only 170 text entries, with 410 invalid
references across 205 rows; it was rejected and preserved. No Viewer graph
was published. All original 22 paid records remain byte-for-byte identical;
Dialogue and Chrono remain one call each. Customer credits remain zero and
wallet 8,018. Old Orchid is unchanged. Cumulative recorded authoring cost is
$7.898606. No third Viewer call has been submitted at this checkpoint.

The signed-in workspace correctly changes from repair to Writing/Outlining
while work runs and returns to repair on failure. It now displays the moments,
but says "No dialogue in this moment" despite the verified speech bindings;
that display defect remains. No authored final revision, generation package,
references or Director media are accepted yet.

## Offline literal-string transport proof

To remove the repeated table-index failure without changing semantic topology,
Story Atom #133 adds literal strings to the same state edits and canonical
Viewer fields. Actual SDK encoding preserves every semantic field in two
complete historical samples and matches the measured tokenized bytes exactly.
The 375-event estimate is 68,157 tokens, with zero completion requests used for
measurement. Historical indexed responses remain supported; failed fresh
responses are not repaired or published mechanically.

SDK focused suite: 22 passed, 57 subtests. Full frozen suite: 189 failed,
1,899 passed, 3,290 subtests; no changed failing identity against df2a148.
The consumer pins merged main `d050322f5b1fcf96f141b0a1b4e1cd1e837e0251`
and selects exact per-format capacity evidence. Accepted parent/sibling
receipts still reuse under the actual cold runner. Consumer CI and deployment
must pass before any additional bounded Viewer submission.
