---
permalink: luna-portal/repos/morpheus-media/docs/contracts/node-identity
title: node-identity
type: note
---

# Scoped node identity, versions and revision rejection

Status: **v1 (approved for PR A)**. Kinds: `morpheus.story_node/v1`, `morpheus.story_edge/v1`.
Baseline: `House-Epoch/morpheuswire-local-electron` origin/main `49b5ca9`, Story Atom store
`skills/story_atom/engine/storyatom/store/schema.sql` and `store/db.py`; dialogue speakers from
`mw-chr-timeline` (`feat/chr-timeline-window`, `storyGraph.ts` `momentScope`).

## Identity

A story node is identified by **`(project_id, cid, scope)`**, enforced as
`UNIQUE NULLS NOT DISTINCT (project_id, cid, scope)` on `mwcp_story_nodes`.

| Part | Rule |
| :--- | :--- |
| `cid` | `^[A-Za-z0-9][A-Za-z0-9_.:-]{0,159}$`. Story Atom forms: named `<prefix>_<slug>` (`cast_ren`), ordinal `<prefix>_<NNNN>` (`chr_0007`, `scene_0001`; `lane_1` is unpadded), owned `<prefix>_<owner>_<slug>` (`subloc_harbor_pier`, `mov_chr_0114_0002`). Vault notes use `{kind}_{slug}` (`character_ren`, `point_0007`). The kind is stored in `type`. Envelope fields `level`, `at`, `during`, `depends_on` and `relates_to` live in `fields`. See [vault-skeleton.md](vault-skeleton.md). |
| `scope` | `null` for scope-independent nodes: every node of waves 0–3.5 (`syn`, `cast`, `loc`, `prop`, `chr`, `lane`, `dlg`, `arc`, …). A medium key for nodes of wave 4 and later, which branch by medium (`scene`, `page`, `cut`, `beat`, `evt`, `panel`, `frame`, wave-8 media nodes): `full-feature`, `feature-length`, `short-film`, `comic`, `trailer`. Types the service does not know take `null`. |
| `project_id` | The owning project. Two projects never share nodes. |

The same `cid` in two scopes is two nodes: a comic, a trailer and a feature each mint their own `scene_0001`. Keying on
`(project_id, cid)` alone is the design the baseline's schema comment records as losing four feature scenes.

**Scope input.** Tools accept the app's project-scope names and normalize them with the baseline mapping
(`core/storyatom_paths.py`): `film → feature-length`, `short_story → short-film`, `music_video → short-film`,
`comic → comic`, `trailer → trailer`. When a wave-4+ node is written without a scope, it takes the project's scope
(`agnostic` → `full-feature`, the engine default). A wave 0–3.5 node written with a scope fails with `invalid_scope`.

**Reads.** `get_story_node(cid, scope)` with a medium falls back to the shared (`null`) node when that medium has none,
as the baseline's `node(cid, scope=…)` does. With `scope` omitted it returns the one node holding the cid, or fails with
`AMBIGUOUS_SCOPE` when more than one scope holds it.

`node_id` is a UUID minted at creation and never changed. It is the stable handle the SDK puts in
`selected_node_id`; tools take `cid` + `scope`.

## Node record

```json
{
  "kind": "morpheus.story_node/v1",
  "node_id": "3c9d6a1e-…",
  "project_id": "9e41…",
  "cid": "scene_0003",
  "scope": "feature-length",
  "type": "scene",
  "wave": 4,
  "title": "Night market opens",
  "fields": { "events": ["chr_0007", "chr_0008"] },
  "body": "…",
  "locked": ["title"],
  "authored_by": "chat",
  "version": 4,
  "revision_id": "a11e…",
  "is_stale": false,
  "stale_reason": null,
  "created_at": "…",
  "updated_at": "…"
}
```

| Field | Rule |
| :--- | :--- |
| `type` | The Story Atom type, normally the cid prefix. **Immutable** once the identity exists: a write with another type fails with `TYPE_IMMUTABLE`. (The baseline does not enforce this; the cloud does.) |
| `title` | `fields.name`, else `fields.title`, else null. Kept in sync on every write. |
| `version` | Starts at 1. Every committed change to `fields`, `body` or `locked` adds 1. A write that changes nothing adds nothing. Linking media never changes it. |
| `revision_id` | A new UUID for every committed version. Jobs and media record it as provenance (`generated_from`). |
| `locked` | Field names a person has fixed (the baseline's `locked` column). A write that changes a locked field fails with `FIELD_LOCKED`, unless it passes `override_locks: true` **and** `approved_by_user: true`. Locks are carried into every new version. Adding or removing a lock needs `approved_by_user: true`. |
| Version history | Every version is kept, immutable, in `mwcp_story_node_versions`; `get_story_node` takes `version` to read one. |
| `is_stale`, `stale_reason` | Set when something this node depends on changed after this node's current version was written (below). Cleared by the node's next version. |

## Edges

```json
{
  "kind": "morpheus.story_edge/v1",
  "edge_id": "…",
  "from": { "cid": "scene_0003", "scope": "feature-length" },
  "to":   { "cid": "chr_0007", "scope": null },
  "type": "cites",
  "derived": true,
  "version": 1, "revision_id": "…", "is_stale": false
}
```

- Identity: `(from node, to node, type)`, unique. Writing an existing edge is a no-op.
- When `to.scope` is omitted, it resolves the way a read does: the target in the source's scope if one exists, else the
  shared node, else the only node with that cid. Otherwise the write fails with `dangling_edge`. Baseline edges carry
  no scope at all, so baseline staleness flags every scope that holds a cid. The cloud scopes edges, so it does not.
- **Derived edges** are rebuilt from fields on every write and stored with `derived: true`. Authored edges have
  `derived: false`. A field naming a cid that does not exist yet derives nothing; the edge appears when that node is
  written. Rules (the baseline's `graph/derive.py`, plus the speaker rule from `momentScope`):

| From fields of | Field | Edge |
| :--- | :--- | :--- |
| `chr` | `participants[]` | each participant `—participates_in→` the chr |
| `chr` | `lane` | chr `—belongs_to→` lane |
| `chr` | `dialogue[]` | chr `—delivers→` each `spk_`/`dlg_` |
| `scene`, `page`, `cut` | `events[]` | node `—cites→` each chr |
| `beat` | `source_events[]` | beat `—cites→` each chr |
| `state_trigger` | `on` | node `—cites→` the chr |
| `dlg`, `dlgx` | `speaker` (a cid) | node `—spoken_by→` the cast |
| `dlgx`, `vw`, `mov`, `dlg` | `chr_id`, or a cid of the form `<prefix>_chr_NNNN_…` | node `—belongs_to→` the chr |
| any | `cast_id`, `prop_id`, `location_id`, `loc_id`, `parent_id`, `parent`, `owner`, `place` | node `—belongs_to→` the named node |

## Mutations and revision rejection

Every node write takes **`expected_version`**: `0` to create, otherwise the version the caller last read.

```json
{ "project_id": "9e41…", "idempotency_key": "edit-scene3-0001", "cid": "scene_0003", "scope": "feature-length",
  "expected_version": 4, "fields": { "title": "Night market opens at dusk" } }
```

| Situation | Result |
| :--- | :--- |
| Stored version equals `expected_version` | Write version `expected_version + 1`, new `revision_id`, mark dependents stale. |
| Stored version is newer | `REVISION_CONFLICT` with `current_version` and `current_revision_id`. Nothing is written. The host re-reads and retries. |
| `expected_version: 0` and the identity exists | `REVISION_CONFLICT` (`current_version` > 0). |
| `expected_version > 0` and no such identity | `NODE_NOT_FOUND`. |
| `type` differs from the stored type | `TYPE_IMMUTABLE`. |
| A locked field would change | `FIELD_LOCKED` with the field names. |
| `expected_version` omitted | Compatibility for hosts that do not send it yet: the write applies to the current version. |

The baseline has no optimistic concurrency on graph writes. This contract adds it, following the cloud
project-metadata command pattern (`expected_metadata_revision` plus a replayable command id).

**Batches.** `run_graph_batch` (now offered to every host, up to 100 nodes) applies all its nodes, removals and edges
in **one transaction**. One conflict or lock rejects the whole batch. `story_revision` moves once per batch.

`save_graph` (whole-document replace) stays for compatibility. Its precondition is `expected_document_revision` over
the whole graph, so per-node `expected_version` is not needed there. It is diffed into per-node versions: nodes it
leaves out are removed, and a type change or locked field is still rejected.

## Staleness

When a node gets a new version, the service walks edges **pointing at** it (its dependents), up to 4 hops, and applies
the baseline verdicts (`storyatom/store/query.py`):

| Edge type into the changed node | Verdict on the dependent | Walk continues |
| :--- | :--- | :--- |
| `cites`, `depicts`, `delivers` | `is_stale = true`, `stale_reason = "stale: <cid> changed to v<n>"` | yes |
| `belongs_to`, `owns`, any other type | `is_stale = true`, `stale_reason = "possibly_wrong: <cid> changed to v<n>"` | yes |
| `participates_in`, `appears_in`, `spoken_by` | unaffected | no |

`spoken_by` is the cloud's speaker edge (the baseline has no such edge); it counts as participation, so renaming a
character does not mark every moment they speak in. Flags mark; they never cascade re-runs. Media currency is separate (media-associations.md) and stage currency is
separate (stage-envelope.md).

## Tools

| Tool | Change |
| :--- | :--- |
| `graph_node` | Gains `scope`, `expected_version`, `lock`, `unlock`, `override_locks`, `approved_by_user`. |
| `update_story_node` | Gains `scope`, `expected_version`, `override_locks`, `approved_by_user`. |
| `get_story_node` | New. One node by `(cid, scope)`, optionally at a past `version`, with its edges (each far end as `{cid, scope, type, label}`) and associations. |
| `run_graph_batch` | Offered to every host. Up to 100 nodes; each gains `scope` and `expected_version`; atomic. |
| `query_graph` | Rows gain `scope`, `node_id`, `version`, `revision_id`, `is_stale`. Filter by `scope`. |