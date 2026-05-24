# Media-Tools — Working-Tree Plan

Spec for the `Media-Tools` branch. Describes the directory layout and file
responsibilities for in-place media editing on the studio's video tab and the
Morpheus agent's skill bindings. This first commit is plan-only; subsequent
commits land each section below.

## Goal

Give the video tab a timeline toolbar that switches the cursor between two
mechanical modes — **select-tool** (click clips/frames) and **gap-tool**
(snap between frames) — each opening a contextual menu of single-letter
actions:

| Mode        | Menu actions                                          |
| ----------- | ----------------------------------------------------- |
| select-tool | `e` edit · `g` regenerate                             |
| gap-tool    | `e` extend · `f` add frame · `t` transition clips     |

The edit action opens a modal with the selected media's preview thumbnail and
a prompt box; the prompt is run through an LLM enrichment pass before being
dispatched to the existing edit skills. Each edited or regenerated media keeps
a **3-deep revert stack** so the prior version can be restored. Letter
shortcuts are scoped to menu-open state only — pressing `e` outside a menu
does nothing.

The same mechanical actions are exposed to the Morpheus agent as skills, and
later grouped into named **operations** (skill bundles, defined in a
follow-up).

## Existing anchors (reuse, do not duplicate)

- Morpheus agent: `pipeline/llm/morpheus_agent.py` (`MorpheusResult`, `MorpheusIntent`)
- Agent runner: `pipeline/agent/runner.py`
- Skills directory: `pipeline/agent/skills/` — already contains
  `sw_edit_image.py`, `sw_extend_video.py`, `graph_generate_assets.py`, +10 more
- Tool registry: `pipeline/llm/project_tools.py:218` (`build_project_tools`),
  `:928` (`make_project_tool_executor`)
- Backend edit/extend endpoints:
  `web/routes/internal.py:177-195` (`POST /internal/edit-image`,
  `POST /internal/extend-video`)
- Frontend bridge pattern:
  `apps/morpheus-studio/src/services/bridge.ts:59` (`bridgeFetch`);
  example call `regenerateProjectCover` at `:211-238`
- Timeline component: `apps/morpheus-studio/src/components/TimelineBar.tsx:295`
- Studio container: `apps/morpheus-studio/src/components/ProjectWorkspace.tsx`
- Detail panel: `apps/morpheus-studio/src/components/DetailPanel.tsx`
- Persistence layer: `persistence/pipeline_jobs.py`, `persistence/assets/core.py`

## Proposed working tree

### Frontend — `apps/morpheus-studio/src/`

```
components/
  timeline/
    TimelineBar.tsx                  (modify — add tool-mode prop, route cursor behavior)
    TimelineToolbar.tsx              (new — toolbar under playback; select-tool / gap-tool buttons)
    cursors/
      SelectCursor.tsx               (new — clip/frame click → ClipContextMenu)
      GapCursor.tsx                  (new — snapping vertical line between frames → GapContextMenu)
    menus/
      ClipContextMenu.tsx            (new — select-tool menu: e=edit, g=regenerate)
      GapContextMenu.tsx             (new — gap-tool menu: e=extend, f=add frame, t=transition)
      useMenuShortcuts.ts            (new — keypress handler scoped to menu-open state only)
    modals/
      EditMediaModal.tsx             (new — preview thumbnail + prompt box; image/video aware)
      RevertHistoryMenu.tsx          (new — show last ≤3 prior versions for selected media)
hooks/
  useTimelineToolMode.ts             (new — 'select' | 'gap' state; persisted per-project)
  useMediaRevertStack.ts             (new — client mirror of server revert stack, max 3)
services/
  mediaTools.ts                      (new — wraps bridgeFetch for edit/regen/extend/add-frame/transition/revert)
```

Touch points in existing files:

- `ProjectWorkspace.tsx` — render `<TimelineToolbar>` above `<TimelineBar>`;
  pipe tool mode through context
- `DetailPanel.tsx` — surface "Revert" affordance when selected media has history
- `services/bridge.ts` — no changes; `mediaTools.ts` consumes `bridgeFetch`

### Backend — `web/routes/`

```
web/routes/
  media_tools.py                     (new — bridge routes mirroring the frontend service)
    POST /bridge/projects/{project_id}/media/{media_id}/edit
    POST /bridge/projects/{project_id}/media/{media_id}/regenerate
    POST /bridge/projects/{project_id}/timeline/extend
    POST /bridge/projects/{project_id}/timeline/add-frame
    POST /bridge/projects/{project_id}/timeline/transition
    POST /bridge/projects/{project_id}/media/{media_id}/revert
    GET  /bridge/projects/{project_id}/media/{media_id}/history
  internal.py                        (modify — extract shared edit/extend logic into helpers reused by media_tools.py; do not break existing /internal/* surface)
```

### Prompt enrichment — `pipeline/llm/`

```
pipeline/llm/
  prompt_enrichment.py               (new — enrich_edit_prompt(media_kind, user_prompt, context) → enriched prompt; called from media_tools.py before dispatching to skills)
```

No enrichment layer exists today. Lives next to `xai_client.py`.

### Media revert / history — `persistence/`

```
persistence/
  media_revisions.py                 (new — append-version-on-edit, cap at 3 prior per media_id, prune older; revert = swap pointer + push current to top of stack)
supabase/migrations/
  YYYYMMDDHHMM_media_revisions.sql   (new — table: media_id, project_id, version_idx, storage_object_path, prompt, created_at; index (media_id, version_idx))
```

### Skills — `pipeline/agent/skills/`

Already present (reuse):

- `sw_edit_image.py` — wired into `edit` action
- `sw_extend_video.py` — wired into `extend` action

New skills:

```
pipeline/agent/skills/
  sw_regenerate_media.py             (new — clean re-run from original form; image or clip)
  sw_add_frame.py                    (new — insert frame at timeline index)
  sw_transition_clips.py             (new — apply transition between two clips)
  sw_revert_media.py                 (new — pop revert stack)
```

### Operations (skill bundles) — `pipeline/agent/operations/`

```
pipeline/agent/operations/
  __init__.py                        (new — registry of named operations; each operation = ordered skill calls + guardrails)
  README.md                          (new — explains operation contract; concrete operations TBD)
```

Slot only — concrete operations are defined in a follow-up.

### Morpheus agent integration — `pipeline/llm/`

```
pipeline/llm/morpheus_agent.py       (modify — expose media-tool skills through existing tool registry; no new abstraction)
pipeline/llm/project_tools.py        (modify — register the four new skills via build_project_tools)
```

### Tests — `tests/`

```
tests/
  test_media_tools_routes.py         (new — POST endpoints: auth, payload shape, revert cap)
  test_prompt_enrichment.py          (new — enrichment idempotence, media-kind branching)
  test_media_revisions.py            (new — 3-deep cap, revert ordering)
  test_skills_media_tools.py         (new — sw_regenerate_media / sw_add_frame / sw_transition_clips / sw_revert_media)
apps/morpheus-studio/src/components/timeline/__tests__/
  TimelineToolbar.test.tsx           (new — tool-mode toggling)
  GapContextMenu.test.tsx            (new — letter-press only when menu open; e/f/t routing)
  ClipContextMenu.test.tsx           (new — e/g routing)
```

## Out of scope for this branch

- Concrete operation definitions (Morpheus agent skill bundles) — follow-up
- Server-side media-format transforms beyond what existing `media/` modules cover
- Multi-user collaborative edit conflict resolution

## Verification (this commit)

1. `git log --oneline -1` shows only this plan commit on `Media-Tools`
2. `git diff --stat dev..Media-Tools` shows exactly one file added:
   `docs/build_specs/media_tools_plan.md`
3. No code, migrations, or CI changes shipped in this commit
