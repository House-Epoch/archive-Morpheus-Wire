---
permalink: luna-portal/repos/morpheus-media/docs/contracts/chr-window
title: chr-window
type: note
---

# `get_chr_window_graph`: the 10-CHR window

Status: **v1 (approved for PR A)**. Kind: `morpheus.chr_window/v1` on a v1.5 project. A vault project returns `morpheus.time_window/v1`. `get_time_window` is the same read as `get_chr_window_graph`. Read-only, scope `projects:read`. One SQL call.

Moments are `atom_class = point` (`point_0007` or leftover `chr_0007`). Order is `point_NNNN`, then leftover `chr_NNNN`, then any other point cid. The payload has `points` and the same array as `chr_events`.
Baseline: `mw-chr-timeline` (`feat/chr-timeline-window`): `TIMELINE_WINDOW = 10`, `momentScope`, `MomentState`.

The Project tab shows at most 10 CHR events at a time and only the story that touches them. This tool returns exactly
that slice, so the SDK never loads the whole graph.

## What a CHR event is

A `chr` node is one selectable canonical happening in story time (Story Atom wave 3, `chrono_agent`). CHR events are
scope-independent (`scope: null`). Ids are lowercase, zero-padded ordinals: `chr_0001`, `chr_0002`, … (UI labels may
read "CHR 07" or "Beat 7"; the id stays `chr_0007`).

**Story order** is the cid ordinal (mint order = source order): `chr_0002` before `chr_0010`. A `chr` whose cid has no
`chr_<digits>` ordinal sorts after all ordinals, by cid. `fields.lane` and `fields.lane_seq` give lane position and are
returned for display; they do not change story order. `index` is the 0-based position in story order; `seq` is
`index + 1`.

## Request

```json
{
  "project_id": "9e41…",
  "start_chr_index": 10,
  "limit": 10,
  "scope": "feature-length",
  "anchor_cid": null,
  "include_media": true,
  "known_revision": 41
}
```

| Field | Rule |
| :--- | :--- |
| `start_chr_index` | Integer ≥ 0, default 0. Past the end returns an empty window with `has_prev: true`. |
| `limit` | 1–10, default 10. |
| `scope` | Which medium's wave-4+ nodes (scenes, beats, cuts…) appear beside the shared nodes. Default: the project's scope (node-identity.md). App names are accepted and normalized. |
| `anchor_cid` | Optional. Positions the window so this `chr` is in it (5th from the left where possible). Overrides `start_chr_index`. Used to bring a pinned selection back into view. |
| `include_media` | Default `true`: associations and asset metadata for every returned node; previews in `_meta`. |
| `known_revision` | Optional. When it equals the current `project_revision`, the response is `{ "not_modified": true, "project_revision": … }` only. |

## Response

```json
{
  "kind": "morpheus.chr_window/v1",
  "project_id": "9e41…",
  "project_revision": 42,
  "scope": "feature-length",
  "window": {
    "start_chr_index": 10, "limit": 10, "total_chr": 84,
    "has_prev": true, "has_next": true,
    "chr_cids": ["chr_0011", "chr_0012", "…", "chr_0020"]
  },
  "chr_events": [
    {
      "node_id": "…", "cid": "chr_0011", "scope": null, "type": "chr",
      "index": 10, "seq": 11, "label": "Ren reaches the pier", "lane": "lane_1", "lane_seq": 4,
      "summary": "First 160 characters of the body…",
      "version": 2, "revision_id": "…", "is_stale": false,
      "media_state": "frame"
    }
  ],
  "nodes": [
    {
      "node_id": "…", "cid": "cast_ren", "scope": null, "type": "cast", "wave": 2, "category": "Characters",
      "label": "Ren", "summary": "…", "version": 3, "revision_id": "…", "is_stale": false,
      "in_window": "first_degree",
      "window_chr_cids": ["chr_0011", "chr_0014", "chr_0019"],
      "chr_span": { "first_index": 0, "last_index": 80 },
      "primary_thumbnail_asset_id": "5b0d…"
    }
  ],
  "edges": [
    { "edge_id": "…", "from": { "cid": "cast_ren", "scope": null }, "to": { "cid": "chr_0011", "scope": null },
      "type": "participates_in", "derived": true, "is_stale": false }
  ],
  "associations": [
    { "association_id": "…", "cid": "cast_ren", "scope": null, "asset_id": "5b0d…", "role": "reference",
      "is_primary_thumbnail": true, "sort_order": 0, "association_meta": {}, "is_stale": false }
  ],
  "media": [
    { "asset_id": "5b0d…", "mime_type": "image/png", "status": "ready", "source": "generation", "provider": "higgsfield",
      "width": 1024, "height": 1024, "duration_ms": null }
  ],
  "truncated": false
}
```

`_meta['mw/previews']`: `{ "<asset_id>": "<signed URL, 5 minutes>" }` for the ready assets above (at most 60; primary
thumbnails first).

The whole response above travels to the inspector in `_meta['mw/payload']`. The host model gets the compact digest
in `structuredContent` (llm-digest.md): one line per CHR event and per node, with ids, versions and stale flags.

`media_state` per CHR event (the timeline's `MomentState`): `written` (no current board or clip), `frame` (a current
`director_board` or `board_cell`), `rendering` (an open generation job targets it; from PR B), `clip` (a current video
`shot_render`).

## Which nodes are in the window

1. **CHR events**: the `limit` chr nodes from `start_chr_index` in story order.
2. **First degree** (`in_window: "first_degree"`): every node with an edge, authored or derived, to or from one of those
   CHR events, in the shared scope or the requested `scope`. Derived edges cover `participants`, `events`,
   `source_events`, lanes, dialogue and per-chr owned nodes (node-identity.md, Edges).
3. **Speakers** (`in_window: "speaker"`): the cast named by `spoken_by` on every dialogue node (`dlg_`, `dlgx_`) in the
   window, so a character whose only tie to a moment is a line of dialogue still appears (`momentScope` in the
   timeline branch).
4. **Required context** (`in_window: "context"`): one hop along `belongs_to` / `owns` from a first-degree node to its
   owner, when the owner is not already in: `subloc_ → loc_`, `age_/state_ → cast_`, `mode_ → prop_`,
   `evt_ → beat_`. Nothing further.
5. **Edges**: every edge whose two ends are both in the returned set.
6. **Associations and media**: for every returned node and CHR event.

Nodes linked only to CHR events outside the window are not returned. A node that appears in two adjacent windows
keeps its `node_id`, `category` and `chr_span`, so the SDK can lay it out from those and it will not jump as the window
slides.

Caps: 10 CHR events, 400 nodes, 1,200 edges, 400 associations. When a cap cuts the result, `truncated: true` and the
first-degree nodes with the most window links are kept.

## In `open_workspace`

`open_workspace` (and `run_workspace_snapshot`) carry the first window as `chr_window` in the same shape, so the
inspector can draw the Project tab without a second call. Its previews are in the workspace's own previews.

## Errors

`invalid_request` (bad index, limit or scope), `NODE_NOT_FOUND` (`anchor_cid` is not a chr in this project),
`not_found` (project).