# Laya Local Ingest — Design Note

**Branch:** `laya-local-ingest` · **Status:** Laya is the authoring path (store.db +
projection + source grid, validated on a real 114-page screenplay)

## What this is

The Laya temporal-scanning engine (TypeScript, dependency-free, Node 24+, lives in
`House-Epoch/storyatom-cloud-mcp` branch `greenfield-laya-pipeline`) scans a screenplay
linearly and exports a graph JSON: standing points (T_n) with exact token spans,
time pockets (TP_k — the story's beats), and canonical ranked nodes with coalesced
aliases. `pipeline/storyatom/laya_ingest.py` maps that export into the
`storyatom.graph/v1.5` projection Morpheus already loads via
`pipeline/storyatom/v15_graph.load_project_graph`.

**Laya replaces the v1.5 graph build — same behavior, different construction.**
`ingest_laya_graph` now authors the canonical `store.db` (nodes/edges/patches,
via `store_schema.sql`) *and* the `graph/project_graph.json` projection, plus the
`storyatom.grid/v1.5` source grid when the raw script text is supplied. Every
existing consumer — graph_handle, `consumption.py`, the loaders — reads the
sandbox through the same contract, unchanged; only the build path is the cheaper
Laya temporal scan instead of the v1.5 wave pipeline.

**The boundary is preserved:** the Laya engine is the *author*; Morpheus only
*consumes* (`consumption.py`'s rule — look up, iterate, validate, persist; never
re-infer). `author_store_db=False` keeps a projection-only mode for callers that
bring their own store.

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

- `tests/test_laya_ingest.py` (4 tests): mapping shape, guid determinism, full
  sandbox round-trip (store.db cids, current nodes, grid, patch ledger), and the
  projection-only opt-out.
- Real screenplay (*There's Something About Julie*, 20.8k words): 616 nodes
  (117 cast, 9 loc, 94 scene beats, 390 key events with spans), 1,940 edges,
  loads clean through the production loader. store.db authored with all 616
  nodes current and a write patch per node; `is_v15_sandbox` passes.
  Example: `cast_evan_mercer`, temporal_presence 254, aliased "Evan".

## Deliberate scope cuts

- **Edge spans are Laya token offsets**, not v1.5's source-row coordinates —
  both are integer ranges and consumers treat them opaquely, but a span read
  against the source grid needs the token convention in mind. The raw Laya
  export stays at `source/laya_export.json` for provenance.
- **Consumption mode: hybrid.** Mock extractor heads cap entity/relation precision
  (benchmark: graph-only consumption recovers 6 of ~21 cast; hybrid recovers all
  21 at 39% of baseline tokens). Agents should use the graph as an index and read
  source spans as evidence — the ke spans make that mechanical.
- **Engine invocation** (`run_laya_engine`) shells to Node 24+ running the TS
  engine; packaging the engine into the Electron build (compiled via the studio's
  tsc) is the deployment follow-up.

## MCP tools

Two tools in `mcp/morpheus_mcp_server.py` drive the build and read path:

- `storyatom_ingest` — authors (or re-authors) the project's Story Atom sandbox
  from a Laya export (`laya_graph_json`) or by running the engine
  (`engine_dir` + `script_path`). Replaces the project's pre-seeded sandbox in
  place and records it in the launcher marker, so `find_story_atom_sandbox`
  resolves it immediately.
- `storyatom_query` — read-only ops over the graph: `summary`, `node`,
  `search` (names/aliases), `neighbors`, `scenes`, `timeline`, and `span`
  (token-window evidence: key events overlapping a range + entities they
  touch). Validated end-to-end on the Julie screenplay: ingest 616 nodes /
  1,940 edges through the tool, then search/neighbors/timeline/span reads.

## Follow-ups

1. Electron main-process packaging of the engine (compiled via the studio's
   tsc) so `storyatom_ingest` needs no external `engine_dir`
2. prop/wrd prefix contract (with the storyatom-cloud-mcp design authority)
3. laya-storyatom-v1 fine-tuned heads replacing mocks (dataset ships with the
   engine branch)
