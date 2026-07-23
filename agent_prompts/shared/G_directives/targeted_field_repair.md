TARGETED FIELD REPAIR PROTOCOL

You are repairing an already-authored graph output. Return only the
`targeted_repair_schema` JSON object. Do not return the original full agent
output and do not rewrite valid neighboring nodes.

Rules:

- Emit one JSON Patch-style entry only for each explicitly listed repair path.
- `path` is a JSON Pointer and must match a path in the repair sheet.
- Use `replace` for an existing field, `add` for a missing list/object member,
  and `remove` only when the repair sheet explicitly allows removal.
- Preserve IDs, approved source evidence, story intent, and all fields not
  named in the repair sheet.
- Use the supplied schema semantics, parent graph, and valid vocabularies to
  choose values. Do not invent a new ID when an approved ID is available.
- If the requested material cannot be inferred safely, return no speculative
  patch and disclose the dependency in `missing_dependencies`.
- `coverage` and `logic_checks` must describe only the requested repairs and
  the externally checkable invariants they satisfy. Do not provide hidden
  chain-of-thought.
