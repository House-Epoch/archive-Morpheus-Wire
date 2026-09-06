# Exact dialogue source-coordinate proposals

`python -m storyatom.contracts` accepts the read-only operation
`propose_dialogue_extent_repairs`. Its `context` contains:

- `projected_graph`: the complete freshly hydrated Story Atom projection.
- `expected_graph_digest`: `storyatom.contracts.digest(projected_graph)`, the
  canonical JSON digest. This is distinct from a Storage artifact's byte hash.
- `source_files`: the complete original extracted files, each with `name`,
  `text`, and `source_sha256` covering its exact UTF-8 text.
- `source_grid`: the original intake grid. Reflowing those files must reproduce
  it exactly.
- `targets`: explicit `{cid, scope}` objects. Shared source nodes use `null`
  scope; a scope in historical `fields.tags` does not replace the node's scope.

The result is `storyatom.dialogue_extent_repair/v1`. It carries a vendor
`patchset`, source evidence, and exact graph/source/node preconditions. It
proposes only existing quoted dialogue with legacy integer row-pair extents.
The unchanged line must appear exactly once in the original text and once in
its grid. Matching is case-sensitive; only grid wrapping whitespace can differ.
Missing or duplicate matches, changed hashes, unfinished ownership, locked
extents, other owners and ambiguous scopes fail. Already valid extents stay
unchanged. The SDK does not write, approve, unlock or clear anything.

The source span records UTF-8 byte offsets within the named original file. The
grid span uses Story Atom's one-based inclusive character coordinates. A repair
changes the row pair only; line text, speaker, attribution and story facts remain
in the original node. `dependency_impact: not_computed` is explicit: the empty
vendor `blast_radius` array does not certify that the edit has no dependents.

The consumer must persist this proposal and original cloud references before
using it. Under a current worker fence, hydrate a fresh checkpoint, regenerate
the proposal, compare all preconditions and the exact proposed patchset, and
compute impact through `AssistantSDK.impact` against the real store. Review the
concrete proposal before writing its `patchset` to the sandbox's
`asks/<ask_id>.json` and invoking the existing owner path:

```text
python -m storyatom apply --project <project_id> --patchset <ask_id> --by <approved_owner>
```

The ordinary apply path creates reversible field and lock audit rows and marks
dependents stale. It does not itself compare a proposal's `before` values to
the current store, so the fenced caller must perform the fresh comparison.
Persist the updated store, proposal and audit checkpoint to cloud before
advancing. Re-author stale work through its owners and repackage; do not clear
staleness or treat a coordinate repair as permission to reuse an old production
revision or budget authorization.

Read-only examination of the original Brass Key source produced two proposals:
`dlg_0001.extent: [413,413] → [13,13]`, with precise evidence
`(r0013c26-r0013c49)`, and `dlg_0002.extent: [415,416] → [15,16]`, with evidence
`(r0015c62-r0016c05)`. Its original text hash remains
`a4d6f71b5eb47a1344f40f81a1535be407b419c9dc79df47515c6e4e859ca5d2`.
These are proposals, not applied source changes or proof of a complete pipeline.

Canonical source validation excludes legacy `frame_`, `image_`, `video_` and
`media_` records from source extent/staleness checks and outgoing source-edge
closure. Their original records and stale flags remain inspectable history.
Every canonical story edge still requires its exact endpoint; stale canonical
story records still block. A derived record explicitly required by a canonical
field or edge must also be current; unrelated derived history does not block.
An operation explicitly consuming an older video
clock checks that clock separately and refuses stale timing.

With only the two proposed coordinate fixes applied to an in-memory copy of the
original graph, source validation reads 115 scoped records, retains 103 required
IDs and all 11 chronology moments. The undefined `xtr_clerk_harbour` reference
from legacy frame rendering no longer becomes a canonical source requirement.
The original graph and source remain unchanged; this does not bypass staleness
that a subsequent real owner apply may create on canonical dependents.

Validation: all `test_ms_*.py` tests plus source-repair tests pass: 122 tests and
32 subtests. Cases include the exact original 22-row source, ambiguity, missing
dialogue, scope, source hashes, locks, Unicode byte offsets, the JSON CLI,
derived history and required canonical edges/staleness. Ruff is clean for all
changed Python files. The full unrelated repository suite was not rerun here.
