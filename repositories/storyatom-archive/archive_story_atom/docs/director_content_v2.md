# Director content v2: assignment-owned fields

`storyatom.director_content/v2` is an explicit opt-in to the existing
`prepare_direction_content` / `compose_direction_content` subprocess boundary.
It retains Director semantics v2 and its ordinary validators. Existing content
v1 preparation, schema, instruction, response acceptance and receipts are unchanged.
Saved requests select their policy; installing this code does not upgrade them.

The response schema excludes frozen direction identity: decision, target,
context, revision and look IDs; frame intent digest; video chronology IDs.
It also excludes baseline shot/design fields outside `allowed_changes`, always
including locked dialogue timing. Supplying those fields is invalid even if
the model repeats the right value. The server composes them from prepared
context and then applies full normal semantic validation.

This boundary adds no spending authority. Tool choice, permitted creative
content, reference choices/constraints, negative constraints, and actual
inspection claims remain authored content subject to validation. Explicit
fine-grained locks still validate normally. A blocked response remains blocked.

The returned `storyatom.composed_direction/v1` receipt binds prepared bytes,
composition input text, effective decision and composed JSON pointers. Its
`raw_response_sha256` hashes the exact text passed to composition; a consumer
must separately link the provider response artifact if it parsed or normalized
the response first. Consumers should retain this receipt, not only `decision`.

Contract verbs: prepare freezes the response contract; compose adds fields
owned by that assignment; validate does not rewrite inputs; the host alone
commits durable operational state. Narrative authority remains with Story Atom.
