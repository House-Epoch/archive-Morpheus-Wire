# MS Paid Director

`pipeline/directing/paid.py` connects the exact cloud input in [[MS Director Media Input]]
to one xAI Responses request. Each logical frame will use this
boundary, including the opening frame and reuse decisions. The live scheduler
does not yet invoke it; this is a tested service boundary, not a deployed loop.

## Reservation and dispatch

An operator supplies an explicit model capability and immutable tariff. The
adapter reserves the entire documented input context window plus its output
ceiling, including reasoning. This is conservative until a reliable input-token
counter is integrated. Image input tokens share that window. Tools and context
truncation are disabled; no prices or paid limits come from model output.

The exact instruction, task and attached pixels become a Responses request.
Its digest includes model, endpoint parameters and output ceiling. The cloud
request manifest contains references and hashes, not embedded image data URLs.
One Supabase transaction reserves the attempt and binds both that manifest and
an owned usage job. A second transaction checks the current revision, execution
fence and running usage job before returning the one-time submission permit.
Evaluation-mode inputs cannot authorize paid calls.

The transport has no automatic POST retries, redirect following, empty-output
repairs or provider fallback. It has explicit timeout and response-size bounds.
New requests enable Responses streaming. A lifecycle response ID is committed
to Supabase before consuming later events. A disconnect, invalid event, changed
ID or total deadline after that commit leaves recovery on GET of the same ID.
Heartbeats cannot extend the total deadline. Partial deltas never substitute
for a terminal response or actual usage. Legacy immutable nonstreaming requests
retain their original parameters and digest during recovery.
The xAI input preflight requires PNG/JPEG, at most 20 MiB per attachment, and at
least 512 decoded pixels. The minimum was established by the real provider's
`invalid_image` rejection; generic cloud storage can still hold smaller images.
An uncertain submission without a receipt retains its run-budget hold and
requires reconciliation. Recovery cannot silently purchase a replacement.

## Recovery and accounting

The durable attempt provides every input needed to resume. A known response ID
is retrieved with GET. Once the exact terminal response is in Supabase Storage,
recovery needs no provider request. Response evidence is saved before parsing,
contract validation or settlement. Empty, truncated and rejected paid output
remains delivered evidence and is not promoted to a usable direction.

`20260905150000_ms_attempt_manifests.sql` adds immutable input/response pointers.
`20260905151000_ms_director_usage.sql` binds billing attribution before dispatch
and atomically commits the run-budget settlement with one token-usage row. Its
ID is the attempt ID. Replay compares immutable attribution, provider identity,
exact cost ticks, response hash and usage metadata before returning the prior
result. Invalid settlement rolls back the usage insert as well.

Raw `usage.cost_in_usd_ticks` stays in the response and usage ledger. The ledger
uses exact decimal dollars; the separate run budget rounds upward to integer
micro-USD. Responses' inclusive input/output counts are split into uncached
input, cached input, visible output and reasoning to avoid double counting.
Missing counts remain absent in raw usage. Missing actual cost retains the
response and unresolved hold; it does not become a zero-dollar settlement.

`20260905151500_ms_attempt_diagnostics.sql` appends exact cloud diagnostic
references without changing money or submission state. Non-200, malformed and
oversized response bodies are retained with status, digest and truncation flag.
Echoed API keys are redacted before storage, and body content never appears in
exception messages. Identical diagnostic replay adds no second reference.
Late diagnostics are retained even when another worker has already moved the
in-flight attempt into reconciliation.

This service does not debit wallet credits. It supplies the existing stage
billing path with an awaited, durable `responses` usage row. Worker integration
must ensure that stage settlement includes that row, handles recovery after a
stage ends, and applies current spend authorization before dispatch. No wallet
hold, direct debit bypass or second billing scheme is introduced here.

## Evidence and limits

- 60 focused director, media, prompt, acceptance and tariff Python tests passed;
  changed Python files passed Ruff. Streaming cases cover early receipt ordering,
  split events, malformed/oversized streams, changed IDs, EOF and total deadline.
- 25 SQL cases passed against the actual budget, board, request and usage
  migrations, including attribution fencing, failed-settlement rollback,
  immutable replay and exact decimal cost.
- Eleven hosted cloud assertions passed. After crashes following an early streamed receipt and
  response persistence, a fresh Python process restored the input, output and
  usage solely from Supabase/Storage. Replay left one usage row and one charge.
  See [MS Paid Director Evidence.json](../05-reports/MS%20Paid%20Director%20Evidence.json).
- All five migrations compiled against the current public Supabase schema in
  one transaction, which was rolled back. They are not applied to the app.

The recovery probe intercepted xAI HTTP with explicit synthetic replies. A
separate real-provider canary remains unsuccessful: one non-200 outcome lacked
diagnostics, a second was the recorded `invalid_image` rejection, and the
corrected input timed out after 180 seconds without a response ID. Three
reservations remain unresolved; no actual provider charge is claimed. See
[[MS Live Director Canary]] for exact identities. The streaming fix is tested
with intercepted HTTP; actual provider streaming and recovery remain unproved.
Neither probe proves wallet debit, cinematic quality, worker/Studio wiring or
deployment. Canonical context production, observer dispatch, adaptive image
rendering and the sequential scheduler remain release requirements. A direction
becoming ready alone does not accept a frame; [[MS Frame Acceptance]] controls
that transition and invalidates dependent takes when a predecessor changes.
