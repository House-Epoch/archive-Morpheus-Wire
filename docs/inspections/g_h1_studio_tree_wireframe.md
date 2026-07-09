# G-H1 Studio tree wireframe (Scenes → Beats → Cameras)

**Status:** landed with slice G-H1  
**Date:** 2026-07-08  

## Surface

Outline gate panel (`OutlineReview`) shows:

```text
┌─ Outline ─────────────────────────────────────────────┐
│ premise / counts / story spine (Q4) / findings        │
├─ Spatial gates (Gate B) ──────────────────────────────┤
│ Gate B pending | no world pin          [Approve graph]│
├─ Scenes → Beats → Cameras ────────────────────────────┤
│ ┌ Scene 1 · Harbor office ──────────────────────────┐ │
│ │ Gate A pending · S0 none     [Approve scene Gate A]│ │
│ │  ├ Beat 1 · Stash (or virtual primary on v1)       │ │
│ │  │  · Cam 1  shot…   [POV path if act_frame set]   │ │
│ │  │  · Cam 2  …                                     │ │
│ └────────────────────────────────────────────────────┘ │
└───────────────────────────────────────────────────────┘
```

## API

| Method | Path | Behavior |
|---|---|---|
| GET | `/api/projects/{id}/outline-tree` | 3-level tree + Gate A/B |
| POST | `/api/projects/{id}/gates/scenes/{scene_id}/approve` | Gate A + **auto S0** (Q-F) |
| POST | `/api/projects/{id}/gates/graph/approve` | Gate B; skip spatial if MapCog down (Q-A) |

Also embedded on workspace snapshot: `skeletonPlan.outlineTree`, `skeletonPlan.spatialGates`.

## State on disk

- `spatial/gates.json` — per-scene Gate A + Gate B
- `spatial/draft/{scene_id}/scope.json` — S0 attempt metadata (soft-skip until MapCog client)

## Dual-read

- **v1:** scene-shaped beats → Scene; one **virtual** beat `{scene_id}__primary` holds cameras  
- **v2:** true `scene_nodes` → beats → frames  

Ids preserved (Q-C). No Stage 1 story frame invent.
