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
