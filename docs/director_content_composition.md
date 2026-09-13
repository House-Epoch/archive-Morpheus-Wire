# Single-summary Director content

`storyatom.director_content/v1` is an explicit new-request extension for
`storyatom.director_semantics/v2`. The envelope `decision_summary` is the only
model-authored summary. The response schema excludes the nested compatibility
copy; code derives it and runs the unchanged ordinary frame/video validator.

`prepare_direction_content(kind, context, policy)` freezes the full validation
context, schema and instructions. `compose_direction_content(prepared,
raw_response)` accepts exact JSON text, rejects duplicate members, nonfinite
values, incomplete documents and historical dual-summary shapes, and returns a
separate `storyatom.composed_direction/v1` derivative. The subprocess preparation
operation receives these arguments under `context`; composition receives
`prepared` and `raw_response` directly.

The derivative records the policy, prepared-contract digest, exact UTF-8 response
digest, composed pointers and decision digest. The sole allowed composition is
the nested summary. No identity, revision, reference, duration, dialogue, story
lock or other creative field is corrected. Non-ready responses remain non-ready.

This API grants no spend, workflow or historical-recovery authority. Consumers
must select and persist the policy before the request, retain original provider
responses and settled receipts, store the derivative separately, and bind its
acceptance to their durable owner/run/attempt/fence and immutable artifact
references. Repeating composition with identical inputs yields identical output.
The hashes identify content; they do not authenticate caller-supplied context.

There is no archived-envelope conversion. Two historical summaries cannot be
made authoritative by this extension, whether equal or conflicting. Existing
legacy and v2 requests retain their original strict validation path. Consumers
must not reinterpret saved requests merely because this package is installed.

Contract tests prove mechanical behavior only. Morpheus cloud lineage,
interruption recovery and real customer output require consumer acceptance
evidence before production readiness can be claimed.
