> **Historical reference (before graph authority v2).** Viewer protocols described here are retired and do not govern current execution. Current authority is `storyatom/contracts/graph_authority.py`; optional text context is `storyatom/context/audience.py`.

# Whole-chronology Viewer and legacy unknown recovery

Viewer still receives the complete chronology in one semantic call. Its
`viewer.delta.v1` wire format interns exact semantic strings and carries ordered
state through explicit prefix edits. The runtime derives event identity and
fixed provenance tags, then expands canonical `vw_` nodes. It does not infer
audience knowledge from disclosure, summarize prose, or discard uncertainty.
Existing canonical artifacts remain readable. Malformed compact envelopes are
rejected before canonical writes, and paid raw response bytes stay unchanged.

An offline lossless conversion of two historical 24-event outputs was measured
with xAI's `grok-4.3` tokenizer: 9,159 → 2,079 and 21,618 → 3,772 tokens. Scaling
those compact rates to 484 events gives 41,926–76,069 tokens. The configured
131,072 output ceiling has a 104,857-token safety threshold. These are observed
rates from historical samples, not an actual full-response measurement or a
guarantee. Decoding byte limits protect resources; they are not token estimates.

The hosting system can optionally supply an authenticated legacy reconciliation
receipt. No resolver is configured by default. The exception is restricted to
one unchanged, unresolved whole-chronology Viewer row without a submission
intent or response/cost evidence. It requires explicit authorization, at least
24 hours of cooling, the original paid-row hash, unchanged source identity and
the exact replacement request. Naive timestamps are refused. The host may use
a proven later timestamp as a conservative cooling basis if the original
submission time is unavailable; it must never guess an earlier submission time.

The runner additionally binds reviewed compact tokenizer measurements to the
current event count, request, semantic prefix, provider/model and configured
output ceiling. Unsafe or mismatched estimates cannot allocate a replacement.
The SDK creates one separate replacement row, mapping and submission intent in
the same checkpoint transaction. A repeated interrupted run reuses that same
intent. A terminal replacement never permits another purchase. Historical rows,
including old partitions and the unknown original, remain unchanged on success.
Current accepted Viewer authority can retire old partition obligations without
rewriting those paid rows.

These SDK checks do not authenticate an operator or constitute cloud approval.
The host must atomically reserve the grant with durable journal preparation,
consume it with the first POST claim, verify the current fence and exact
checkpoint/source/dependency/build evidence, and prevent concurrent or repeated
use. No local grant file is durable authority. Restored workers must obtain the
same receipt from the cloud and reuse the saved submission identity. Ordinary
Retry remains blocked without that host authorization.

The old synchronous unknown outcome and cost remain unknown indefinitely unless
the provider supplies evidence. Cooling expiry does not reclassify that outcome,
authorize a replacement, or imply that its cost was zero.
