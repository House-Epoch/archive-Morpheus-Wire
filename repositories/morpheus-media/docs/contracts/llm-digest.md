---
permalink: luna-portal/repos/morpheus-media/docs/contracts/llm-digest
title: llm-digest
type: note
---

# LLM digest: what the host model reads

Status: **v1 (approved for PR A)**. Kind: `morpheus.llm_digest/v1`.

On the inline-app surface (ChatGPT, Claude) a tool result has two audiences:

| Channel | Reader | Content |
| :--- | :--- | :--- |
| `structuredContent` | the host model (and the app) | **this digest**: every id the model may act on, in a compact form. Vault notes also carry kind, level and time (`at`, `during`) when the payload has them. |
| `_meta['mw/payload']` | the inspector only | the full payload defined by the tool's contract (for example `morpheus.chr_window/v1`) |
| `_meta['mw/previews']` | the inspector only | 5-minute signed URLs, never shown to the model |
| `content` | transcripts, hosts without structured output | the one-line summary |

Until v0.4 the digest turned every list into its length, so the model saw `nodes: 84` and not one `cid`. The digest
keeps identities and drops bulk.

## Shape

```json
{
  "kind": "morpheus.llm_digest/v1",
  "tool": "get_chr_window_graph",
  "summary": "CHR 11–20 of 84 in Lantern Market: 10 events, 23 nodes, 6 stale.",
  "project": { "id": "9e41…", "name": "Lantern Market", "revision": 42, "story_revision": 31, "scope": "feature-length" },
  "data": {
    "window": "10..19/84",
    "chr_events": [
      "chr_0011 #11 v2 frame \"Ren reaches the pier\"",
      "chr_0012 #12 v1 written STALE \"The lantern goes out\""
    ],
    "nodes": [
      "cast_ren cast v3 \"Ren\" ref:ok",
      "scene_0004@feature-length scene v2 STALE \"Night market\""
    ],
    "nodes_total": 23
  },
  "stage": { "current": "references", "allowed": ["references", "cut"], "missing": [] }
}
```

## Rules

1. **Order for prompt caching**: slow-changing facts first (`kind`, `tool`, `project`), then the tool's `data`, then
   `stage`.
2. **Identities survive.** A list of records becomes a list of one-line strings or small objects that keep `cid`,
   `scope` (as `@scope` when not null), `type`, `version` (`vN`), `STALE`, `label`, and for media `asset_id`, `role`,
   `status`. Lists never collapse to counts.
3. **Bounded.** At most 60 items a list, with `<name>_total` when more exist; strings at most 200 characters; the whole
   digest about 1,500 tokens (6,000 characters). Past that, the longest lists shrink first.
4. **No secrets, no URLs.** Signed URLs, storage paths and tokens never enter the digest.
5. **Not modified.** Reads that take `known_revision` (`get_chr_window_graph`, `get_project_state`) return
   `{ "kind": "morpheus.llm_digest/v1", "tool": …, "not_modified": true, "project": { "revision": … } }` when nothing
   changed.

Hosts on the chat surface (Gemini, Grok, Kimi) keep the Markdown rendering, and the compact-receipt surface keeps its
JSON receipt; both now list ids the same way.