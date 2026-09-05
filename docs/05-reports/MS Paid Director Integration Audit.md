# MS Paid Director Integration Audit

The new [[MS Paid Director]] boundary preserves one durable attempt per paid
director invocation. The existing `pipeline/llm/xai_client.py` is unsuitable as
an unmodified dispatch boundary: `XAIClient._chat_create` performs an additional
provider call on an empty response, and its SDK client does not explicitly
disable SDK retries. The sync wrapper has additional guarded retry behavior.
These calls are not individually bound to the MS reservation/receipt service.

The new path links an immutable request manifest to the durable attempt
before submission. Its request digest covers the exact prepared input,
provider/model, transport parameters, output ceiling and output schema. The
director input digest alone is insufficient. Recovery must find that manifest
through Supabase, without a caller retaining an earlier worker's arguments.

Once submission has started, an uncertain outcome retains its hold and requires
recovery of the same request or explicit reconciliation. An empty, truncated or
structurally rejected paid response must be stored and metered before a bounded
new attempt is considered. It cannot trigger a hidden retry, disappear from cost
accounting, or become a successful direction. Wallet billing remains separate
from the run's micro-USD safety reservation.

## Provider facts checked on 2026-09-05

xAI documents deferred chat completion retrieval as available once within 24
hours. That limits recovery if a worker receives the result and dies before
persisting it. A persisted request ID alone does not prove repeated retrieval
is possible. [Deferred Chat Completions](https://docs.x.ai/developers/advanced-api-usage/deferred-chat-completions)

Its Responses endpoint documents stored responses and retrieval for 30 days,
but describes the background field as compatibility-only. Do not infer a
background-job guarantee merely from the presence of that field. Test the
selected endpoint's actual receipt/retrieval behavior in the funded canary.
[xAI REST chat/response reference](https://docs.x.ai/developers/rest-api-reference/inference/chat)

xAI documents `usage.cost_in_usd_ticks` as the actual request charge, including
token/tool costs and discounts, at 10 billion ticks per dollar. Retain the exact
integer ticks in provenance; convert conservatively to micro-USD without a float.
Missing actual-cost evidence must remain unresolved rather than become zero or
an invented final charge. [Cost Tracking](https://docs.x.ai/developers/cost-tracking)

The dispatch adapter and atomic usage accounting now pass intercepted-HTTP,
SQL and hosted cloud recovery tests. They have not yet established the real
provider's recovery behavior or completed worker/wallet integration. A bounded
real-provider check must preserve its raw response and exact billed ticks, then
retrieve the same response again without another POST. Its report must
distinguish transport/contract evidence from end-to-end frame quality. The
completed acceptance boundary remains described in [[MS Frame Acceptance]].

The first real canary is now documented in [[MS Live Director Canary]]. It
exposed an image minimum and the synchronous response-ID timing gap; it did not
pass. Further canary POSTs are stopped while those unresolved attempts retain
their reservations. Streaming receipt persistence is implemented and passes
eleven hosted recovery assertions with intercepted HTTP. The test crashes after
the early ID is committed, then recovers through one GET and a fresh process
using the persisted terminal response. It also retains a late rejection after
concurrent reconciliation. This does not prove the real provider exposes its ID
early or permits retrieval after an actual disconnect; those checks remain open.
