---
permalink: luna-portal/repos/morpheus-media/docs/contracts/media-associations
title: media-associations
type: note
---

# Media assets and node associations

Status: **v1 (approved for PR A)**. Kinds: `morpheus.media_asset/v1`, `morpheus.node_media/v1`.
Baseline: `pipeline/directing/director_boards.py` (seam-contained boards), `pipeline/storyatom/graph_handle.py`
(`unit_input_hash`, `morpheus.unit_input/v1`), Electron origin/main `49b5ca9`.

A story node holds narrative and production facts. A media asset is a stored file (an upload or a provider result).
They meet only through an **association**. Linking, unlinking or replacing media never changes a node's payload,
`version` or `revision_id`. (The baseline writes a `reference_image` path into node fields on a plate swap; the cloud
never does.)

## Media asset

Stored in `mwcp_media` (the existing table, extended).

```json
{
  "kind": "morpheus.media_asset/v1",
  "asset_id": "5b0d…",
  "project_id": "9e41…",
  "status": "ready",
  "source": "generation",
  "provider": "runway",
  "provider_job_id": "task_01J…",
  "job_id": "c7a2…",
  "mime_type": "video/mp4",
  "size": 18422113,
  "sha256": "9f2c…64 hex…",
  "width": 1280,
  "height": 720,
  "duration_ms": 30000,
  "generated_from": { "cid": "chr_0007", "scope": null, "version": 4, "revision_id": "a11e…" },
  "input_revision": "…64 hex…",
  "metadata": { "provider_tool": "generate_video", "model": "gen4_turbo" },
  "created_at": "2026-10-16T10:12:03Z"
}
```

| Field | Rule |
| :--- | :--- |
| `status` | `pending` (upload reserved or ingestion in progress) or `ready` (bytes stored and verified). Only `ready` assets get previews or associations. |
| `source` | `upload` (person or SDK upload) or `generation` (ingested from a provider job). Existing rows are `upload`. |
| `provider`, `provider_job_id`, `job_id` | Null for uploads. For generations: the provider's own task id and our `generation_jobs.job_id`. |
| `sha256` | Hex SHA-256 of the stored bytes. Required when `source = generation` and `status = ready`. |
| `width`, `height`, `duration_ms` | From the provider result or probed at ingestion; null when unknown. |
| `generated_from`, `input_revision` | The node identity and exact `version`/`revision_id` the job was dispatched against, and the job's input hash (job-receipt.md). Null for uploads. |
| Storage path | Private bucket `mwcp-media`, path `{owner_id}/{project_id}/{asset_id}/{filename}` (the current convention, kept). Generated files are named `{provider}.{ext}`. Paths never leave the service; clients get 5-minute signed URLs in `_meta['mw/previews']`. |

## Association

Stored in the new `mwcp_node_media` table.

```json
{
  "kind": "morpheus.node_media/v1",
  "association_id": "0f3b…",
  "project_id": "9e41…",
  "node": { "cid": "chr_0008", "scope": null },
  "asset_id": "5b0d…",
  "role": "shot_render",
  "is_primary_thumbnail": false,
  "sort_order": 0,
  "association_meta": { "board_id": "board_03", "clip_start_ms": 7500, "clip_duration_ms": 7500 },
  "node_version_at_link": 3,
  "input_hash": "…64 hex…",
  "is_stale": false,
  "created_by_job_id": null,
  "created_at": "2026-10-16T10:14:40Z"
}
```

| Field | Rule |
| :--- | :--- |
| `role` | `reference` (a plate for a cast, place, prop, age or state), `thumbnail`, `style_guide` (the approved STYLE REFERENCE), `director_board` (the six-cell board for a block of moments), `board_cell` (one cropped cell, `Cam A`…`Cam F`), `shot_render` (a clip), `audio_track`. |
| `is_primary_thumbnail` | At most one `true` per node (partial unique index). The SDK uses it for the node card frame. |
| `sort_order` | Integer, ascending within `(node, role)`. Ties break by `created_at`. A node's **primary reference** is its first `reference`. |
| `association_meta` | Optional object. For boards and clips, which cover a block of consecutive moments: `board_id`, `cell_label` (`Cam A`…`Cam F`), `clip_start_ms` and `clip_duration_ms` (this moment's slice of the clip), `end_state_observation` (what the block was seen to end on, carried into the next board as the baseline's `PREVIOUS_OBSERVATION`), `inspection_passed`. Vault plates add `plate` (`base`, `age`, `place`, `mode`, `condition`, `tour`) and `slug`. Audio tracks add `track` (`A1`, `VO`). At most 4 KB. |
| `node_version_at_link` | The node's `version` when the association was made. |
| `input_hash` | The node's input hash at link time (below). |
| `is_stale` | Derived on read: `true` when the input hash computed now differs from `input_hash`. Stale media is kept for review and never silently promoted. Linking the same asset again at the current inputs clears it. |
| `created_by_job_id` | Set when the ingestion worker made the link; null for links the host or person made. |
| Uniqueness | `(node, asset_id, role)` is unique; linking twice updates `sort_order`, `association_meta` and the input hash of the existing association. |
| Deletion | Unlinking deletes the association only; the asset stays in the Media tab. Deleting a node deletes its associations, never its assets. |

### Input hash (`morpheus.unit_input/v1`)

As in the baseline's `unit_input_hash`, media is current only while everything it was made from is unchanged. The
SHA-256 covers:

| Role | Inputs |
| :--- | :--- |
| `reference`, `style_guide` | the node's `revision_id` |
| `director_board`, `board_cell`, `shot_render` | the node's `revision_id`; the primary reference asset of every node one hop away through `participates_in`, `spoken_by` or `belongs_to` (cast, places, props, ages, states); and the project's `style_guide` assets |
| `thumbnail`, `audio_track` | nothing: never stale |

So a clip of `chr_0008` goes stale when the moment is rewritten, when Ren's reference plate is swapped, or when the
STYLE REFERENCE changes.

## Tools

| Tool | Change |
| :--- | :--- |
| `link_node_media` | Gains `scope` (default: resolved like a read), `role` (default `thumbnail`), `is_primary_thumbnail` (default `true` for `thumbnail`), `sort_order`, `association_meta`. Writes an association instead of `fields.media_id`. `asset_id: null` removes that node's associations of that role. |
| `link_node_media` with `targets` | One asset linked to up to 30 nodes in one transaction, each with its own `association_meta`. This is how a board or clip covers `chr_0007`…`chr_0010`. |
| `unlink_node_media` | New. Removes one association by `association_id`. |
| `list_node_media` | New. Associations for one node, with asset metadata, and previews in `_meta`. |
| `run_link_media` | Same change as `link_node_media`, batched. |

## Compatibility

- Existing `fields.media_id` values are migrated into associations with `role = thumbnail`,
  `is_primary_thumbnail = true`, and the field is removed from stored node fields.
- Until every client reads associations, graph exports (`read_graph`, `open_workspace`, the homepage portal) still show
  `media_id` on a node, **derived** from its primary thumbnail. It is read-only: writing `fields.media_id` through
  `graph_node` or `save_graph` is translated into a thumbnail association.