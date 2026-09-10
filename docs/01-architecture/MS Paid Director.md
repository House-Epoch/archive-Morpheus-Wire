# MS Paid Director

`pipeline/directing/paid.py` connects the exact cloud input in [[MS Director Media Input]]
to one xAI Responses request. The opt-in Studio production flow invokes it from
the fenced Railway worker for source-owner preparation, per-frame image
direction, video direction and observation. The opening frame and reuse choices
also pass through the director. [[MS Production Run Approval]] describes the
authenticated entry points and [[MS Production Workflow Proof]] records the
installed release and continuing live results. The native preparation request
has reached xAI; a complete accepted story and film remain unproved.

## Reservation and dispatch

The authenticated owner authorizes numerical run limits and each stage. A
server executor registry supplies the explicit model capability and immutable tariff. The
adapter reserves the entire documented input context window plus its output
ceiling, including reasoning. This is conservative until a reliable input-token
counter is integrated. Image input tokens share that window. Tools and context
truncation are disabled; no prices or paid limits come from model output.

The exact instruction, task and selected full images become a Responses request.
Its digest includes model, endpoint parameters and output ceiling. Image and
video director user content is split so the Story Atom graph and scene look
form a stable prefix across sequential frames; only the live slice, intent and
accepted-media tail change. The cloud request manifest contains references and hashes, not embedded image data URLs.
The cloud-URL transport retains an explicit ordered image-access
manifest, exact URLs and expiry in the private request manifest. It preserves
the original immutable objects and complete text; replay never renews those
URLs or changes a historical data-URI request. A new submission checks remaining
URL validity before taking its one-time permit. The next release enables this
policy for new Grok 4.6 attempts after the complete fourteen-image stored-response
and cold-recovery proof in [[MS Reasoning Cloud Image Transport]]. Existing
requests retain their recorded transport; the executor registry is unchanged.
[[MS Production Workflow Proof]] records deployment and native continuation.

One Supabase transaction reserves the attempt and binds both that manifest and
an owned usage job. A second transaction checks the current revision, execution
fence and running usage job before returning the one-time submission permit.
Evaluation-mode inputs cannot authorize paid calls.

The transport has no automatic POST retries, redirect following, empty-output
repairs or provider fallback. It has explicit timeout and response-size bounds.
New requests enable Responses streaming. A lifecycle response ID is committed
to Supabase before consuming later events. A disconnect, invalid event, changed
ID or total deadline after that commit retains the same ID for recovery.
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
`20260905200000_ms_reasoning_request_families.sql` admits the installed
`:owner`, `:observer` and `:director` request families at both reservation and
settlement while preserving those checks. These migrations are installed in
production; their earlier rollback-only tests remain historical evidence.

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

This service does not directly debit wallet credits. It supplies the existing
stage billing path with an awaited, durable `responses` usage row. The worker
reconciles actual usage incrementally, excludes separately settled media-item
leases, and preserves original usage attribution across provider waits and
worker recovery. Usage closes only after its attempts and invoices are terminal;
an unresolved provider cost prevents that closure. Current run and stage
authorization still gate new work. See [[MS Production Run Approval]] and
[[MS Paid Media and Output]].

## Provider storage failure and explicit continuation

The native Brass Key owner request retained a response ID and streamed output,
then xAI reported that the response was too large to store. Its later GET
returned 404. There was no terminal response or authoritative usage; the
original attempt remains submitted with a $2.598304 run-budget hold. The exact
error arrived before the local timeout. Partial output is not a VisualBible,
direction or accepted take. [[MS Production Workflow Proof]] retains the
request, diagnostic and source-image size evidence.

The follow-up classifier recognizes only the checksummed, nontruncated SSE
storage-limit error bound to that exact request digest and response ID. It
parks automatic recovery as `operator_reconciliation` with reason
`provider_storage_limit`; a generic 404 remains a same-ID recovery. An explicit
operator lookup override can only GET an existing provider ID and cannot POST.

Installed migration `20260906220000_ms_reasoning_replacements.sql` permits one
immutable replacement authorization per original attempt. It checks the owner,
active run/version, current budget/board revision, idle queue/fence, exact
receipt, diagnostic bytes and remaining repair capacity. The mapping does not
reserve or spend money. A separately approved stage may then reserve the new
attempt with `repair=true` and `purpose=contract_repair` under the existing caps.
The original receipt, usage and unknown liability remain intact and independently
reconcilable. Application activation and native continuation are recorded in
the living workflow proof; installing the SQL alone authorizes no replacement.

## Evidence and limits

The observer may cite its generated target and the exact full images attached
to its preserved paid request. Source-image citations have no video timestamp;
target video citations remain limited to the supplied sample times. A result
must contain target evidence, and prose-only or unknown image identities are
rejected. Reference comparisons do not turn sampled video into full temporal
or audio review, or make a repair recommendation an acceptance.

The first Brass Key observer response exposed an overly narrow target-only
validator: it correctly cited three supplied cast state plates, but the worker
stopped before publishing owner review. The fixed validator accepts the same
checksummed response under the unchanged original input; read-only cloud
revalidation passed without provider calls or writes. Native owner-review
recovery after deployment remains a separate acceptance gate.

The initial isolated service evidence remains useful at its original scope:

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
- At that initial checkpoint, five migrations compiled against the public
  Supabase schema in a transaction that was rolled back. They subsequently
  shipped with the production integration; [[MS Director Integration Continuation]]
  and [[MS Production Workflow Proof]] record application and deployment.

The original recovery probe intercepted xAI HTTP with explicit synthetic replies.
Its separate real-provider canary remains unsuccessful: one non-200 outcome lacked
diagnostics, a second was the recorded `invalid_image` rejection, and the
corrected input timed out after 180 seconds without a response ID. Three
reservations remain unresolved; no actual provider charge is claimed. See
[[MS Live Director Canary]] for those historical identities. Later funded
canaries and the native production run are separate evidence; they do not erase
those reservations or retroactively make the first canary successful.

Morpheus #677 deployed as `4f2f40e3f6f65766e3a36e9861f4ca4d587ae9de`.
Both production services and the vendor pin matched, and the full authenticated
post-deploy probe passed without skips. Native Studio authorization, cloud
source/catalog preparation, one actual owner POST, early receipt persistence
and same-ID GET recovery are now observed. That request ended in the documented
storage failure, not usable preparation. The replacement SQL also passed an
isolated hosted concurrency/replay check before installation, with original
attempt, budget and usage unchanged.

Complete visual approval, canonical coverage, every ordered frame and clip
acceptance, full audio review and final accepted export still need live story
evidence. A ready direction alone does not accept a frame; [[MS Frame Acceptance]]
controls that transition and invalidates dependent takes when a predecessor
changes. Follow [[MS Production Workflow Proof]] for subsequent results rather
than inferring generated quality from component tests or deployment health.
