---
tags: [type/concept, area/pipeline, project/story-atom]
updated: 2026-09-13
---
# Audience Context

`storyatom.graph/v2` retires Viewer from canonical ownership. The serialized
project graph keeps its existing `format` and adds a separate `graph_contract`
marker. Missing authority markers identify legacy projects. Old audience records
remain readable evidence; they never satisfy or create active obligations.

The canonical order is 0.5 expansion; 1 source interpretation; 2 identities;
2.2 body roster; 2.5 Dialogue; 2.7 Thematic and Choreography; 3 Chrono, Relation,
Faction and Lore; 3.2 DLGX; 3.4 Arc; 3.5 Movement, States and Presence; 4
Scene/Cut/Page. STRICT still excludes authored DLGX. No model routing changes.

After Arc, an optional producer can read source plus accepted synopsis,
chronology, narrative, speech tags, authored dialogue, arcs, lore and relations.
It makes at most one text-provider invocation. It never receives production
namespaces or writes nodes, edges, semantic receipts or completion flags.

The artifact contains `format`, `graph_revision`, `scope`, `source_hash` and
`text`. Only text comes from the model. Its lookup key hashes the exact input
snapshot, scope, format, prompt content and model configuration. Supabase Storage
holds an immutable cache envelope with that key; the existing project asset index
provides lookup and ownership. A replacement host needs no prior scratch files.
Identical output at different keys remains separately indexed.

Hosts inject `AudienceContext` into `WaveRunner` with an authorized single-call
text callback and a durable cache. Morpheus provides `CloudAudienceCache` and
`cloud_audience_context`; absence of a configured producer means no optional call.
The callback must use the host's paid-request identity and authorization. This
interface does not create canonical agent work or authorize spending itself.

Downstream transport may append an isolated `# AUDIENCE CONTEXT` segment that
states canonical truth wins. Invalid, stale, oversized, empty, missing or failed
context is omitted. Optional text never enters canonical receipt hashes. Recovery
compares all canonical request bytes and retains the original full paid request,
so disappearing optional context cannot cause a replacement purchase.

Semantic wave inputs are frozen from accepted Store state before sibling
dispatch. Provider text is syntax-, schema- and ownership-validated before commit;
the next wave reads the Store. Mechanical provenance, scope, edges and speech
indexes remain runtime-owned. No Viewer decoder, continuation, state reconstruction
or semantic repair path remains.

This describes the migration candidate, not proof of deployment. Test evidence,
exact revisions and remaining acceptance gaps belong in the migration report.
