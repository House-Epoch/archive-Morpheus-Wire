> **Historical reference (before graph authority v2).** Viewer protocols described here are retired and do not govern current execution. Current authority is `storyatom/contracts/graph_authority.py`; optional text context is `storyatom/context/audience.py`.

---
aliases: [scene agent, scene_agent, scenes, film segmentation, containers, scene hub]
tags: [type/agent, project/story-atom, plan/v1.5, wave/4]
created: 2026-08-08
updated: 2026-08-09
wave: 4
kind: compose
namespace: scene_
model: grok-4.3
---
# scene_agent

> **The prompt itself:** `roles/scene_agent.md` is authority for what the model is sent. This note says **why**.

Wave 4. Exclusive — **film scopes only**, one call. **Hub:** pick `nar_`, bag matching `chr_`. Does not re-claim dialogue.

> Shared spine ends **2.5**. Chrono + narrative at **3** (parallel). Scene packages edge hubs for beat fan-out. Mode A: speech is already on `chr_.dialogue[]`.

## Role

Partition progress points into natural sequences; attach primary narrative; order in delivery + act. **Not** a treatment writer. **Not** one scene per chrono bullet.

## Emits (minimal)

| Field | Required |
|---|---|
| `events[]` (`chr_` bag) | **yes** |
| `narratives[]` (`nar_`) | **yes** |
| `cid` / `number` / short `title` / `act_position` | yes |
| dialogue / cast sheets / mov lists / long summary | **no** — beat opens the bag |

## Reads

`syn_` · `chr_` · `nar_` · `ke_` · `arc_` · `vw_` · scope. Dialogue extract is cold context only — claims already sit on each `chr_`.

## Failures

1. **1:1 scene↔chr_** — renaming the index.  
2. **Treatment without coverage** — pretty titles, dropped `chr_`.  
3. **Re-claiming dialogue** on the scene — breaks mode A.

## Related

[[chrono_agent]] · [[beat_agent]] · [[narrative_agent]] · Node Field Contract · Ratified Decisions §17
