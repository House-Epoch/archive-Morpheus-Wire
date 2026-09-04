---
aliases: [WP-11 S2 proof, story patch proof]
tags: [type/report, area/agent, area/story-atom, project/morpheus-wire]
updated: 2026-09-03
---
# 2026-09-03 WP-11 S2 — story edits through the store (offline proof)

Evidence for [[WP-11 Morpheus Assistant]] step S2 / [[ADR-010 Morpheus edits Story Atom through the store]],
operation O3 of the catalogue. Live canary still to run (see below).

## What was proved

A Morpheus story edit, proposed as a patch set under `asks/` and applied by
the **real vendor CLI** (`python -m storyatom apply`) through
`SubprocessStoryAtomEngine.apply_patchset`, lands in `store.db`:

Setup: the `orchid-handoff-smoke-final-20260818` sandbox (38 MB store, 10
scenes) copied into a scratch project; `propose_story_edit` on
`scene_0001.title`; `drain_pending_asks` with the subprocess engine.

Vendor output:

```
Applied ask_0001, approved by proof-user.
  edit    scene_0001.title  'the jewel and the balcony' -> 'the jewel and the balcony (edited by Morpheus)'
  lock    scene_0001.title  False -> True
  every field written is now locked and survives a re-run of its wave
  9 node(s) marked stale — marked, not re-run
```

Read back from SQLite after the apply:

| Fact | Value |
|---|---|
| `nodes.fields.title` for `scene_0001` | the edited title |
| `nodes.locked` | `["title"]` |
| newest `patches` rows | `lock` and `edit`, author `human:proof-user` |
| stale nodes | 0 → 9 |
| ask status on disk | `applied` |

Second drain applied nothing (the ask is no longer pending).

## Offline tests

`tests/test_story_patch_asks.py` (7 tests): vendor ask shape, projection
edit while pending, `update_graph_node` writes the ask beside the projection
edit, a wave drains pending asks first (both engines), a failed apply stays
pending with its error and does not park the wave, identity fields refused.
Tool, package and smoke suites: 100 passed.

## Still to prove live

- A chat edit to a scene title before Script on a production title, then
  Script runs and the Outline tab still shows the edited title.
- The gateway publishes `asks/ask_NNNN.json` (it goes through the same
  `ensure_asset_synced` call as the graph and backup) and the worker's
  hydrated tree carries it into the drain.

Script: `scratchpad/proof_story_patch.py` (session
`aedfec43-5793-477f-87f1-c7dbe5a61029`).
