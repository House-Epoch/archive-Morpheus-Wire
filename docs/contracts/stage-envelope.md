---
permalink: luna-portal/repos/morpheus-media/docs/contracts/stage-envelope
title: stage-envelope
type: note
---

# Stage envelope and dependency errors

Status: **v1 (approved for PR A)**. Kind: `morpheus.stage/v1`.
Baseline: `pipeline/local_runner.py` gates, `pipeline/llm/director_chat.py` stage lists, `skills/AGENT.md` order
(Electron origin/main `49b5ca9`).

The guided production sequence is enforced by the MCP service, not remembered by the host. Stage state is stored per
project in `mwcp_stage_state`, so a new chat session resumes where the last one stopped (`get_project_state`).

## Stages

The cloud keeps the eight stage ids it already publishes (`get_workflow_contract`, saved plans). Each maps onto the
baseline's stages:

| Cloud stage | Baseline | Requires (hard gate) | Completed when (`complete_stage` checks) |
| :--- | :--- | :--- | :--- |
| `brief` | conversation, intake phase | — | The brief has a premise and `approved_by_user`. |
| `story` | `launch_story_atom`, `story`, `world` | `brief` | **v1.5:** at least one `syn`, one `cast` and one `chr` node, and no stale shared node. **vault-v1:** a root span whose body is the synopsis, a character, a point, and confirmed level passes 1–6, and no stale shared node. |
| `media_style` | paid `media_style` | `story` | A ready, current `style_guide` association exists. |
| `references` | paid `references` (baseline gate: world completed) | `story` | Every `cast`, `loc` and `prop` that participates in a CHR event has a current `reference` association. |
| `cut` | `set_cut`, `scenes`, `shots` (baseline: scenes need world; shots need a current handoff) | `story` | A cut is saved: ordered CHR moments in story order, an agreed duration, and its board blocks (below). Records the story revision it was made from. |
| `frames` | paid `frames` (baseline: shots handoff ready, current handoff, authorization; packages wait for references) | `cut`, `references` | Every board block of the cut has a current `director_board`, linked to every moment in the block. |
| `video` | paid `video` (baseline: per-board currency) | `frames` | Every board block has a current clip (`shot_render`, video), linked to every moment in the block with its `clip_start_ms` / `clip_duration_ms`. |
| `assembly` | paid `voiceover`, free `stitch` (baseline: current handoff and current clips) | `video` | An assembled cut is recorded. |

The baseline's recommended order (`AGENT.md`: "Ask for one paid stage at a time, in this order") is media style →
references → cut → frames → video → voiceover → stitch. It is advisory, so it is exposed as
`recommended_next_stage`, not as a gate.

**Story edits are never blocked.** Graph tools work in every stage. A story change marks completed downstream stages
`stale` (below), as the baseline's CHR handoff digest does ("The story changed after scenes were planned; run scenes,
then shots, again.").

**Paid stages** (`media_style`, `references`, `frames`, `video`, voiceover in `assembly`) also need the spend gate in
job-receipt.md: the cloud's equivalent of the baseline's `--authorize-media`.

## The cut and its board blocks

`set_cut` stores the cut (the baseline's `story/cut.json`, kept as the project document of that path) and plans its
Director Board blocks as the baseline's `director_boards._blocks` does:

- Each moment gets an equal share of the agreed duration (default 8 s a moment).
- Consecutive moments that share a place (their participating `loc_`/`subloc_`) and a lane form one block, up to four moments (a 30 s clip; the last moment gets 6 s).
  A change of place or lane, or the four-moment limit, starts a new block. Blocks are never padded.
- Each block is one board (`board_01`, `board_02`, …, four cells `Cam A`–`Cam D`) and later one clip. Each moment's
  slice of the clip is `clip_start_ms` / `clip_duration_ms`.

```json
{ "moments": ["chr_0007", "chr_0008", "chr_0009", "chr_0012"], "duration_seconds": 20,
  "blocks": [ { "board_id": "board_01", "cids": ["chr_0007", "chr_0008", "chr_0009"], "place": "loc_market", "lane": "lane_1",
                "start_ms": 0, "duration_ms": 15000,
                "slices": [ { "cid": "chr_0007", "clip_start_ms": 0, "clip_duration_ms": 5000 }, "…" ] },
              { "board_id": "board_02", "cids": ["chr_0012"], "…": "…" } ] }
```

A board or clip is linked to every moment of its block in one call (`link_node_media` with `targets`, or the
ingestion worker), with `association_meta.board_id` and the moment's slice. Each board's `end_state_observation` is
handed to the next board as the baseline's `PREVIOUS_OBSERVATION`.

## Envelope

Every mutation result and `get_project_state` carries `stage`:

```json
{
  "kind": "morpheus.stage/v1",
  "project_id": "9e41…",
  "story_revision": 31,
  "current_stage": "references",
  "recommended_next_stage": "references",
  "stages": [
    { "id": "brief",      "status": "completed", "version": 1, "completed_at": "…", "completed_story_revision": 0 },
    { "id": "story",      "status": "completed", "version": 2, "completed_at": "…", "completed_story_revision": 31 },
    { "id": "media_style",  "status": "completed", "version": 1, "completed_at": "…", "completed_story_revision": 31 },
    { "id": "references", "status": "in_progress", "version": 3 },
    { "id": "cut",        "status": "available", "version": 0 },
    { "id": "frames",     "status": "locked", "version": 0 },
    { "id": "video",      "status": "locked", "version": 0 },
    { "id": "assembly",   "status": "locked", "version": 0 }
  ],
  "next_allowed_stages": ["references", "cut"],
  "missing_dependencies": []
}
```

| Field | Rule |
| :--- | :--- |
| `status` | `locked` (a required stage is not completed), `available`, `in_progress` (work recorded, not completed), `completed`, `stale` (completed, but the story changed after it, or media it relied on went stale; re-confirm with `complete_stage`). A `stale` stage does not satisfy a gate. |
| `story_revision` | A per-project counter, +1 on every committed change to a shared (wave 0–3.5) node or to the cut. Linking media does not move it. |
| `completed_story_revision` | `story_revision` when the stage was completed. For `cut`, `frames`, `video` and `assembly`, a later `story_revision` makes the stage `stale`. |
| `version` | Per stage, +1 on every status change; `complete_stage` and `reopen_stage` take `expected_stage_version`. |
| `current_stage` | The earliest stage that is not `completed`. |
| `next_allowed_stages` | Stages whose tools may run now: every stage that is `available`, `in_progress` or `stale`. |
| `missing_dependencies` | Empty in a success envelope; filled in a rejection. |

## Rejection

A tool that belongs to a locked stage returns the error envelope (README.md) with code `STAGE_DEPENDENCY_MISSING`:

```json
{
  "kind": "morpheus.error/v1",
  "code": "STAGE_DEPENDENCY_MISSING",
  "message": "Video generation needs current Director Boards first. Complete the frames stage.",
  "retryable": false,
  "details": {
    "tool": "dispatch_media_generation",
    "requested_stage": "video",
    "missing_dependencies": [
      { "stage": "frames", "status": "in_progress", "requirement": "Every board block of the cut has a current Director Board",
        "unmet": ["board_02", "board_03"], "satisfy_with": ["dispatch_media_generation (role director_board)", "complete_stage"] }
    ],
    "next_allowed_stages": ["frames"],
    "current_stage": "frames"
  }
}
```

## Tool → stage

| Tool | Stage it needs |
| :--- | :--- |
| `graph_node`, `update_story_node`, `run_graph_batch`, `save_graph`, `questionnaire` | none (story edits; may mark later stages stale) |
| `dispatch_media_generation` role `style_guide` | `media_style` allowed (`story` completed) |
| `dispatch_media_generation` role `reference` | `references` allowed (`story` completed) |
| `set_cut` | `cut` allowed (`story` completed) |
| `dispatch_media_generation` role `director_board` or `board_cell` | `frames` allowed (`cut` and `references` completed) |
| `dispatch_media_generation` role `shot_render` | `video` allowed (`frames` completed) and the target block's board is current |
| `dispatch_media_generation` role `audio_track`; assembly tools | `assembly` allowed (`video` completed) |
| reads, uploads, `link_node_media` | none |

## Tools

| Tool | Purpose |
| :--- | :--- |
| `get_project_state` | One call to resume a project in a new chat: project, stage envelope, graph counts and revision, CHR count, the cut, open jobs, budgets, the last 10 receipts. |
| `complete_stage` | Checks the stage's completion gate and marks it `completed`. Needs `expected_stage_version` and `approved_by_user: true`; fails with `STAGE_DEPENDENCY_MISSING` (listing what is unmet) when the gate fails. |
| `reopen_stage` | Moves a completed stage back to `in_progress`; later stages that depended on it become `stale`. |
| `set_cut` | Saves the ordered CHR moments and the agreed duration (the baseline's `story/cut.json`) and returns the board blocks. |

Existing projects start with every stage `locked` except `brief` (`available`). `get_project_state` offers
`complete_stage` for any stage whose gate is already met, so the sample project can be fast-forwarded with the
person's approval.