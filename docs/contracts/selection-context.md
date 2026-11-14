---
permalink: luna-portal/repos/morpheus-media/docs/contracts/selection-context
title: selection-context
type: note
---

# Selection context (SDK → host)

Status: **v1 (approved for PR A)**. Kind: `morpheus.selection/v1`.

When the person clicks a node, a CHR event or a media item in the inspector, the SDK hands the host this payload as
model context. It is the only channel from the inspector to the host agent's reasoning. It never mutates server state:
the SDK sends it to the host, and the host passes the identity fields on to MCP tools.

## Payload

```json
{
  "kind": "morpheus.selection/v1",
  "project_id": "9e41…",
  "project_revision": 42,
  "selection": {
    "type": "node",
    "selected_node_id": "3c9d6a1e-…",
    "cid": "cast_ren",
    "scope": null,
    "node_type": "cast",
    "label": "Ren",
    "version": 3,
    "revision_id": "a11e…",
    "asset_id": null
  },
  "active_chr_window": {
    "start_chr_index": 10,
    "limit": 10,
    "total_chr": 84,
    "first_cid": "chr_0011",
    "last_cid": "chr_0020"
  },
  "pinned": true,
  "selected_at": "2026-10-16T10:20:11Z"
}
```

| Field | Rule |
| :--- | :--- |
| `selection.type` | `node`, `chr_event`, `media` or `none` (cleared). |
| `selected_node_id` | The node's `node_id` (UUID, immutable, from node-identity.md). Null for `media` and `none`. |
| `cid`, `scope` | The node identity, so the host can call tools without a lookup. |
| `version`, `revision_id` | The version the person was looking at. The host passes `version` as `expected_version` on an edit, so an edit made against a stale view is rejected with `REVISION_CONFLICT` instead of overwriting newer work. |
| `asset_id` | Set for `media` selections, and for a node selection made from a thumbnail. |
| `active_chr_window` | The window on screen when the selection was made or last changed. The field names match the `get_chr_window_graph` request. |
| `pinned` | Always `true` while a selection exists. Scrolling the timeline updates `active_chr_window` but keeps `selection`; only an explicit clear or a new click changes it. |

## How it travels

| Host bridge | Call | What the model sees |
| :--- | :--- | :--- |
| MCP Apps (ChatGPT Apps SDK, Claude) | `app.updateModelContext({ content: [{ type: 'text', text: summary }], structuredContent: payload })` | The one-line `summary` plus the payload |
| ChatGPT Skybridge globals | `window.openai.setWidgetState(payload)` | The widget state on the next turn |

`summary` is one plain sentence the SDK builds, for example:
`Selected cast_ren (shared, v3) "Ren" in Lantern Market; timeline window CHR 11–20 of 84.`

## Host rules (also stated in the MCP server instructions)

1. Treat a selection as the default target of "this", "here", "that character".
2. Pass `cid`, `scope` and `version` (as `expected_version`) straight into node tools.
3. On `REVISION_CONFLICT`, re-read the node (or the window) and confirm with the person before retrying.
4. A selection is UI context, not a stored fact: never write it into the graph.