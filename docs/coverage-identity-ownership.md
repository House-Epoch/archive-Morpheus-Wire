# Server-owned coverage identity

Coverage authors choose frame content and source mappings. The server owns
`coverage_revision`, `parent_revision`, `budget_revision` and `scene_allocations`.
Copying these assignment values is not model work.

New requests opt into `storyatom.server_owned_coverage/v1` through
`runtime_context.coverage_identity_policy`. Their response schema omits the four
fields. Acceptance discards any model-supplied copies and composes the complete
CoveragePlan from the immutable prepared assignment. It then runs the full
schema, revision, source, coverage, allocation, look and editing-authority checks.
This does not change financial limits or sequential coverage semantics.

Archived requests retain their original schema, instruction and strict
`ASSIGNMENT_CHANGED` behavior. The explicit pure `compose_coverage_content`
command can reuse their retained semantic response without another provider
request. It verifies the archived request digest and schema, applies only the
same four server-owned fields and runs every normal acceptance check. Unknown
semantic fields, invalid source IDs, unauthorized editing, incomplete chronology
and wrong request IDs remain errors.

The receipt preserves exact raw response bytes and hash. A separate
`coverage_identity_projection` records the policy, source request/response
hashes, assigned values and discarded model field names. The accepted result and
its digest refer to the composed CoveragePlan. Callers must retain the original
provider response and settled charge; this command does not modify either.
