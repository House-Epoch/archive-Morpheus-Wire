# Draft look semantic preflight

`preflight_look` checks a schema-valid VisualBible without approving or changing
it. It evaluates every scene override with the same field and inheritance rules
used by `resolve_look`. The result binds the exact bible digest and returns
actionable issues owned by visual development. It does not produce a
LookSnapshot or alter unresolved creative choices.

The captured paid draft exposed two gaps in structural validation: four scene
overrides appended string values, and all four addressed fields were locked by
the same bible. A resolved list of creative choices would therefore still fail
look promotion. Regression fixtures preserve those operation/type/lock
relationships while replacing source prose and cloud identities.

`accept_visual_development` now rejects those semantics after validating the
request, source bindings and draft schema. Its receipt retains the exact raw
response, returns no executable `result`, and includes a separate `draft_result`
plus the checksummed preflight diagnostic. Consumers may display that exact
candidate for an explicit owner repair decision. They must not approve or
resolve it, clear its locks, wrap scalar values into arrays, or buy another
request automatically. Paid response and usage history remain immutable.

The prepared prompt and output schema remain byte-compatible. Historical
responses are retained; a new semantic diagnostic records the stronger check
rather than rewriting the historical payload or claiming it was approved.

Morpheus must install the matching SDK pin before invoking the new subprocess
operation, and preserve its existing budget, fence and owner review boundaries.

Focused validation: 25 tests and 16 subtests pass across look preflight, visual
authorship and the handoff contracts. These are mechanical regressions; no
provider call, cloud publication, human approval or generated-quality claim is
made by this change.
