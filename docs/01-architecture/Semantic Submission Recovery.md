---
tags: [type/contract, area/story-atom, area/reliability]
updated: 2026-09-15
---
# Semantic Submission Recovery

Viewer attempt 76 in Orchid exhausted its 180-second synchronous transport
window without saving a provider request ID or response. The terminal job is
`storyatom_outcome_unknown`; its started authoring row does not mean the provider
is still running. Unknown usage and cost remain unknown. Neither a timeout nor
expiry alone authorizes another purchase.

## Submission boundary

Story Atom retains ownership of the prompt, model, semantic validation and graph.
Morpheus supplies a durable submission journal through its ordinary hosted CLI.
The protocol does not change semantic topology, prompts or provider selection.

Before a POST, the journal uploads the exact credential-free request and a
consistent SQLite checkpoint containing the attempt UUID and started authoring
row. A Supabase transaction verifies the owner, running job, execution fence,
immutable artifacts and previous checkpoint pointer. It publishes the new
checkpoint pointer and prepared attempt together. A compare-and-set transition
from prepared to submission_started is the only POST authority.

For a fresh sandbox, the first semantic intent may create `store.db` inside the
running Story Atom child before any worker terminal sync exists. The journal
therefore takes the same locked SQLite backup, publishes it at the sandbox's
exact canonical path (`story_atom/<Story Atom project identity>/store.db`), and
re-reads that pointer before the prepare transaction. It does not wait for a
timer or for the child to exit; later attempts retain the ordinary pointer CAS.

The durable sequence is prepared → submission_started → provider_acknowledged
→ response_received → validated → accepted. Transport evidence and timestamps
are retained separately from semantic and financial outcomes. Raw response bytes
are uploaded before JSON parsing or graph validation. Validation failure cannot
delete them or turn an unknown cost into zero. An accepted transport annotation
does not independently authorize graph reuse: the current semantic receipt and
dependency checks still decide that.

The original transport owner can save a paid response after Stop or lease loss.
It cannot initiate more provider work, validate acceptance or advance graph
authority without a live fence. New submissions, retrieval claims and acceptance
all use the current fence. The database journal is service-only with RLS; callers
cannot directly overwrite its rows or event history.

## Semantic validation replay evidence

`morpheuswire_semantic_submissions.semantic_validation_envelope_reference`
points to an immutable Storage artifact for the semantic validation result.
The envelope links back to that submission row; request fingerprints and
request/response artifact references remain authoritative only on the row. The
envelope does not copy those values or create a second source of truth. The
reference is write-once and service-only. Append-only
`morpheuswire_semantic_validation_evidence` records the exact returned result,
a `call_agent` exception observed after its response is durable, and each
envelope-write failure phase plus exception type. It does not infer that a
response caused an error or turn a missing result into rejection. If evidence
cannot be persisted, existing lifecycle and execution semantics continue
unchanged; evidence persistence does not gate lifecycle transitions, and an
observability error does not replace an execution result or exception. This
evidence table and its write RPC are the durable observability authority for
these observations. If the write path fails, no durable observation is claimed;
there is no secondary fallback.

This is explicitly limited to the semantic submission journal. Its schema label
identifies the generic Story Atom semantic-agent output boundary, and its
validator label/version identifies the pinned Story Atom runner. It does not
claim per-agent JSON Schema identity, payment ledger coverage, or paid provider
attempt semantics. Those boundaries remain outside this contract. Validation
outcomes preserve the Story Atom call result (`complete`, `incomplete`, or
`unparsed`) without changing graph acceptance or payment behavior. A thrown
exception after response receipt is recorded as an exception at the call-agent
boundary; it is not relabelled as a validation rejection.

## Provider capabilities and ambiguous outcomes

For xAI Chat Completions, `deferred: true` returns a request ID. That ID is saved
before polling the deferred-completion endpoint. A confirmed 202 permits another
poll. xAI documents that a completed deferred response is retrievable **once**
within 24 hours. Consequently retrieval_started is not replayable after a lost
GET: the response might already have been consumed. A lost POST acknowledgement
also remains blocked because submission is not declared idempotent.

Other synchronous Chat Completions adapters declare no retrieval capability.
They save the response-header request ID when supplied, but that alone is not a
retrieval API. Existing legacy attempts without a prepared identity cannot be
converted into fresh prepared submissions. There is no automatic expiry-based
replacement policy in this change.

Reference: [xAI deferred Chat Completions](https://docs.x.ai/developers/advanced-api-usage/deferred-chat-completions).

## Bounded Viewer window and capacity

Global Viewer receives one 1,800-second provider window. Cloud preparation and
response persistence each have a separate 120-second bound. A response arriving
near the provider deadline therefore retains a bounded save window. No fallback
model, semantic fan-out or additional paid retry is introduced.

Orchid's current Viewer prefix artifact is 601,686 bytes. Exact attempt-76 input
tokens, output tokens, reasoning duration and cost are unavailable because no
usage response was saved. Historical valid 24-event Viewer outputs used 9,159
and 21,618 output tokens. Scaling those observed rates to 484 events gives
184,707–435,963 tokens against the configured 131,072 ceiling and 104,857 safety
threshold. This is planning evidence, not a prediction: the graph changed and
the contract includes cumulative disclosure holdings.

Before a new Viewer purchase, available complete historical usage/output
artifacts are checked for capacity. An observed estimate above the safety
threshold requires capacity review. Incomplete/malformed historical outputs are
excluded. Absence of measurements is reported as unknown, not measured proof of
fit. Retrieval of an already-paid attempt is not prevented by this purchase gate.

## Monitoring and recovery proof

A terminal job with an unresolved submission and no response creates a durable
`semantic_outcome_unknown` workflow warning. Legacy jobs classified with that
cause also warn even when no provider identity exists. A started row never
overrides a terminal parent job.

Verification must upload the prepared checkpoint and response to Storage,
discard original scratch, create a replacement host, restore the cloud pointer,
and recover the same intent and response without adding a paid-call row. SQL
contracts separately test stale fences, Stop, checkpoint conflicts, exclusive
POST claims, one-shot retrieval ambiguity and public access rejection.

Orchid attempt 76 remains blocked until provider evidence resolves it or an
explicit reconciliation policy authorizes a bounded replacement. This protocol
cannot manufacture a retrieval identity for a past synchronous request.

Related: [[Reliability Contract]] · [[Story Atom Runner]] · [[Media Layer]]

## Legacy unknown policy under implementation

Story Atom #131 is merged as `f609fbcd5a1379746f35a9912668bff075060bf5`.
The pending Morpheus branch pins this published commit in both authorities.
It introduces the compact whole-chronology Viewer wire contract and optional
SDK policy checks, but no host resolver is configured in production. The
operational authorization/dispatch transaction remains a prerequisite for the
legacy replacement, independent of a fresh-project regression.

Fresh Viewer purchases also pass a Morpheus journal preflight, even without
project-local historical usage files. It uses the two reviewed compact xAI
tokenizer samples against the actual current chronology and request output
ceiling. An unmeasured model/format, synchronous transport, empty chronology,
partitioned target or estimate above 80% of the ceiling stops before durable
submission preparation and before any provider POST. The exact event-order hash,
request fingerprint, source/receipt identity and estimate are saved in the
immutable request manifest. An existing paid submission retains its original
manifest and can be recovered without re-running a new-purchase capacity gate.

The operator selected a minimum cooling period of **24 hours after the original
submission**. Selecting this duration does not authorize a replacement. Expiry
alone never permits a provider call, and ordinary Retry remains blocked.

If the original submission timestamp cannot be proven, a durable timestamp
known to be later than that submission may provide a conservative cooling basis.
Do not infer a start time by subtracting a configured timeout. Reject missing,
malformed or timezone-free timestamps. For Orchid #76, the terminal job timestamp
is `2026-09-12T19:28:17.202519Z`; using that conservative basis gives an earliest
policy boundary of `2026-09-13T19:28:17.202519Z` (12:28 p.m. Phoenix).

This boundary is one prerequisite, not scheduled work or an approval. Capacity
review, unchanged source/dependencies, absence of response/cost/retrieval evidence,
no later Viewer submission, and explicit authorization of exactly one separate
replacement are still required. The original unknown outcome and unknown cost
must remain immutable. The policy is not yet exposed or enabled in production.
