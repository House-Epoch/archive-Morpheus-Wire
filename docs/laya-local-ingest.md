# Laya Local Ingest — Design Note

**Branch:** `laya-local-ingest` · **Status:** first cut (projection write path validated
on a real 114-page screenplay)

## What this is

The Laya temporal-scanning engine (TypeScript, dependency-free, Node 24+, lives in
`House-Epoch/storyatom-cloud-mcp` branch `greenfield-laya-pipeline`) scans a screenplay
linearly and exports a graph JSON: standing points (T_n) with exact token spans,
time pockets (TP_k — the story's beats), and canonical ranked nodes with coalesced
aliases. `pipeline/storyatom/laya_ingest.py` maps that export into the
`storyatom.graph/v1.5` projection Morpheus already loads via
`pipeline/storyatom/v15_graph.load_project_graph`.

**The boundary is preserved:** the Laya engine is the *author*; Morpheus only
*consumes* (`consumption.py`'s rule — look up, iterate, validate, persist; never
re-infer). A Laya-ingested story enters through the same projection contract as any
other Story Atom package, so graph_handle, media handlers, and diagnostics read it
without a second schema.

## Contract mapping

| Laya export | v1.5 node | Notes |
|---|---|---|
| `L4:CHAR:*` canonical node | `cast_<slug>` | aliases = non-node_id akas; `temporal_presence` = T-point count; rank kept in tags |
| `L4:LOC:*` | `loc_<slug>` | |
| `L4:PROP:*` / `L5:WARDROBE:*` | `prop_<slug>` / `wrd_<slug>` | **open mapping** — no established v1.5 prefix yet; emitted for completeness |
| time pocket TP_k | `scene_tp_NNN` | story-ordered beats; digest, location, member count |
| standing point T_n | `ke_<t_n>` | carries `span_from`/`span_to` token offsets + excerpt — evidence citation for free |
| point→node touch | edge `touches` | with span evidence |
| pocket→point | edge `contains` | |
| entity relation | edge `<relation>` | with span evidence from the relation's time point |

Deterministic `uuid5` guids keyed by Laya node id — re-ingesting the same script is
idempotent. `authored_by: laya_local_ingest`, `wave: "1"`, one `run` id per ingest.

## Validated

- `tests/test_laya_ingest.py` (3 tests): mapping shape, guid determinism, sandbox
  round-trip through `load_project_graph`.
- Real screenplay (*There's Something About Julie*, 20.8k words): 616 nodes
  (117 cast, 9 loc, 94 scene beats, 390 key events with spans), 1,940 edges, loads
  clean through the production loader. Example: `cast_evan_mercer`,
  temporal_presence 254, aliased "Evan".

## Deliberate scope cuts

- **store.db authoring is out of scope for this cut.** v1.5 treats `store.db` as
  canonical truth with `graph/project_graph.json` as its projection; we write the
  projection only, with the raw Laya export kept at `source/laya_export.json` for
  provenance. Promoting ingest to store authoring (with the authoring-ledger
  contract) is the follow-up.
- **Consumption mode: hybrid.** Mock extractor heads cap entity/relation precision
  (benchmark: graph-only consumption recovers 6 of ~21 cast; hybrid recovers all
  21 at 39% of baseline tokens). Agents should use the graph as an index and read
  source spans as evidence — the ke spans make that mechanical.
- **Engine invocation** (`run_laya_engine`) shells to Node 24+ running the TS
  engine; packaging the engine into the Electron build (compiled via the studio's
  tsc) is the deployment follow-up.

## Follow-ups

1. store.db authoring + authoring ledger integration
2. prop/wrd prefix contract (with the storyatom-cloud-mcp design authority)
3. Electron main-process packaging of the engine; `storyatom_ingest` /
   `storyatom_query` MCP tools in `mcp/morpheus_mcp_server.py`
4. laya-storyatom-v1 fine-tuned heads replacing mocks (dataset ships with the
   engine branch)
