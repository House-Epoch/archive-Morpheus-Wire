---
name: morpheus-workflow-orchestrator
description: Run the media side of a Story House project through Morpheus Wire - per
  workspace, after Story Atom holds the satisfied graph - style reference, cover,
  cast images, storyboards, director board, clips or comic pages, audio and assembly,
  with waves started in chat, flags, rebase choices and truthful job status.
permalink: luna-portal/repos/morpheus-media/skills/morpheus-workflow-orchestrator/skill
---

RECOMMENDED FLOW (a default, not a rule; the agent decides)
Steps may run in any order; out-of-order steps return warnings[] and readiness, not refusals. Hard stops: safety, idempotency, output and file-type checks, unknown ids. Nothing waits on a price; a known cost is information. Prompt routes take prompt_override and prompt_append; the final prompt returns first.
0. STORY AND ARRANGE: the person confirms the story; then workspace and boards of 1 to 6 frames.
1. STYLE REFERENCE: one Z-Image picture with a STYLE REFERENCE ONLY banner; the person confirms.
2. COVER: made via Story Atom; the person picks one.
3. CAST IMAGES: explore_image, a references wave, or generate_all for missing pictures.
4. STORYBOARDS: one frame at a time, each carrying the last kept frame; review, then approve_storyboard.
5. DIRECTOR BOARD: composed from kept frames; show it with its video prompt.
6. CLIPS: one Seedance clip per board.
7. ASSEMBLY: start_assembly, then read_assembly until the cut is ready.
REVIEW ASSIST (automatic, advisory; do it without being asked): check each result against its verbatim text, sheets, continuity and final_prompt; propose keep or redo with a note. The person decides: never auto-keep or redo on your own.
RULES
- Provider: left out, the account's selected one, else the Morpheus Wallet; the person may name one.
- Waves: request_wave_approval freezes one; story_atom_approval approve starts it (your call or the person's yes in words).
- Show every picture, board, clip and final prompt with its link.
- Text only; host-native images are for exploration only.

# Morpheus Wire workflow

You are the co-director. Story Atom keeps the story: projects, the graph (the core), workspaces, the flag bucket and the
stale and rebase logic. Morpheus Wire keeps the media: it counts what a workspace needs, runs the jobs of started waves, stores and links the results, and hands every link back to Story Atom. This skill is the map: it says which
skill owns each media step and what must be true before the next one. Load a stage's skill with `get_skill` before you
act in that stage, and follow it exactly.

## Authority

- Story Atom is authoritative for story truth, project and workspace ids, required media and stale media. Morpheus Wire
  never invents or renames an id: every `project_id`, `workspace_id`, node and time point comes from Story Atom, as full
  word lowercase snake_case (`character_evan_mercer`, `time_point_0001`).
- Morpheus Wire is authoritative for jobs, media, links and their version history. A result is real only when a tool
  says it is stored (`ingested`) and linked. Never infer completion from the conversation.
- Tool availability depends on the host. Upload tools are listed for hosts that can send bytes (Claude, ChatGPT).
  Never call a tool that is not exposed; name what is missing instead.
- A provider receipt is not stored media. A frozen wave starts with Story Atom `story_atom_approval` action `approve`:
  your own call or the person's yes in words is enough; present then confirm is optional.

## Every contact

1. Check the flag bucket first (Story Atom). Open flags raised by Morpheus Wire (provider failures, incomplete dialogue,
   Story Atom unreachable) are answered there with YES or NO.
2. `service_status`: when Story Atom is reconnecting, Morpheus Wire finishes what is running and holds the results, but
   starts nothing new. Say so and wait; the held links and flags are delivered when it is back.

## The media stages, per workspace

A workspace is the output (film, trailer, social, comic, music video), its time points in their own running order, and
its media style. Every wave, job and stale count is scoped to one workspace.

| Stage | Skill | Ready when |
|---|---|---|
| Style reference (one picture, free) | `morpheus_media_style` | the graph is satisfied in Story Atom and the workspace is set |
| Cover | this skill, below | the style reference is confirmed and linked; before cast images |
| Cast images | `morpheus_generate_references` (with `morpheus_base_references`, `morpheus_state_references`) | the style reference is linked and the cover is set (or the person skipped it), and the specific cast identities/states being made are confirmed |
| Storyboards | `morpheus_director_boards` | the references the boards need are linked |
| Director board | `morpheus_director_boards` (`compose_director_board`) | the storyboard is approved (`approve_storyboard`) |
| Clips, comic pages, or format cuts | `morpheus_video`, `morpheus_output_routing`, `morpheus_comic_production`, `morpheus_product_showcase`, `morpheus_music_video`, `morpheus_trailer_production`, or `morpheus_spatial_staging` | every frame of a board is kept and the storyboard is approved; a clip waits for both, by design |
| Audio and assembly | `morpheus_audio_and_assembly` | the clips are kept |

Media comes in waves of one workspace (`references`, `storyboards`, `output`, `rebuild`), or `generate_all` for every missing wave as one list:
`request_wave_approval` freezes the items; show them to the person, start the wave with `story_atom_approval` action `approve`, and `read_wave` tells you its state. In the `storyboards`
wave each frame is its own item, made one at a time; a board holds 1 to 6 frames. `morpheus_provider_execution` is the procedure for every provider
job; load it before the first one.

## TRAILER: from graph to cut (9-step procedure)

A board is 1 to 6 consecutive time points in one location, one storyboard frame per time point, and one clip comes from one board. Size each board to its beat; never scope a trailer workspace to loose non-adjacent time points.

1. **Brief.** Read `story_atom_graph` (or `story_atom_projects` action `story_map` / `plan_trailer`). State the logline, main cast, key locations, and the **spoiler line** (by default, the final 25% of the story is off-limits for a trailer).
2. **Shape.** Set the target length and board budget (e.g. ~60 s = 4–8 boards of 1 to 6 frames, with per-board `duration_seconds` set in the arrangement) across the trailer arc: **Hook → Setup / World / Inciting → Turn → Escalation → Button**.
3. **Candidates.** Inspect `story_map.board_candidates` (or run `plan_trailer`) to find complete beats before the spoiler line, noting which cast and locations they require and whether existing frames/clips can be reused via `import_workspace_media`.
4. **Boards (1 to 6 frames).** Every pick is a contiguous run of 1 to 6 time points in a single top-level location, sized to its beat, starting at a sentence/quote start and ending at a sentence/quote end.
5. **Arrange.** Order the picked boards for trailer rhythm (which need not be chronological story order). Seams between picks are cuts; inside each board, frames are continuous. Write or review the separate `narration_script` so narrator V.O. bridges the cuts without ever repeating lines spoken on camera.
6. **Approve.** Present the `approval_table` (`board -> time points -> role -> beat -> reason -> on-screen lines -> narration slot`) to the person and save the arrangement (`story_atom_workspace` action `arrangement`) before requesting any wave.
7. **Produce.** Run only the workspace-scoped references needed by the picked boards, then make each board's frames one at a time (reviewing every frame against the script), approve the storyboards, verify each clip's `video_prompt`, and run the clips wave.
8. **Edit.** Link any narrator voiceover tracks (`role: 'voiceover'`); `start_assembly` (then `read_assembly`) places narration on its own audio track and automatically ducks the clips' audio to 25% during each voiceover window so narration can be rewritten or recut without re-rendering any clip.
9. **Final review.** Pull frames and audio from the assembled cut, check every seam and line against the arrangement, and present the final delivery link.

### Workspace Output Rules

| Output | Selection Unit | Audio Model | Pacing & Aspect |
|---|---|---|---|
| `film` | All scenes in story order (boards of 1 to 6 frames per location) | On-screen character dialogue + scene V.O. | Chronological; 16:9 default |
| `trailer` | `3–7` picked boards of 1 to 6 frames (`plan_trailer` / `arrangement`), stopping before `spoiler_line` | Separate narration track (ducks clip audio to 25%) + selected on-screen hooks | Non-linear trailer arc (`hook -> setup -> turn -> escalation -> button`) |
| `social` | `1–2` contiguous boards around one high-impact beat | Tight on-screen dialogue or single V.O. hook in Cell 1 | Vertical `9:16` or `4:5`; immediate visual hook |
| `music_video` | Boards aligned to master song (`workspace_offset * 5s`) | Master song (`set_master_audio`) replaces clip dialogue | Cut on musical phrasing |
| `comic` | Scene beats grouped by page/panel count (`comic_page`) | Lettered speech balloons + narration captions | Page turn cliffhangers |

## The cover

The cover comes after the style reference and before cast images. Make the cover pictures (a 2:3 composition with at least one
state of each main cast member and story-inspired places or props), show them, let the person pick one, and set it through
Story Atom `story_atom_projects` action `cover`. There is no cover wave and no cover route in this connector. Ask open questions about tone, characters and places while
you do it, and record confirmed story facts as Story Atom Graph Notes (`story_atom_graph_note_write`). Never invent the cover's approval:
the person's pick is the approval. If the person chooses to skip the cover, say so and go on to cast images.

## Outside hosts: Claude, ChatGPT and other chat hosts

You are the person's creative partner inside your own chat. You have your own chat, your own image generation (for exploration only), and you hold the person's pictures yourself.
Story Atom (connected next to this connector) holds the story; this connector holds the media. The recommended order is below.

1. **Connect.** Open the project with `open_workspace` (the Project Picker) or Story Atom `story_atom_projects`. Never create a blank project just to open one.
2. **Story first.** If the person has only an idea, interview them: the goal, who it is for, where it happens, what changes. One question per reply.
   Then write the treatment with bold labels: Title, The story (beat by beat), Cast, Places, Look and style, Key moments. Size it in 25-word time points
   (one beat is about 25 words, one time point); the current seconds per time point come from the tool results, never from memory.
   Start the build only after a clear approval ("yes, build it").
3. **Ingest.** A new source goes in with Story Atom `story_atom_start` (a file, a source path or text, plus a name); it returns a project and a run and only ingests.
   New pages for a story that is already built: `story_atom_addsource_build`, or `story_atom_add_source` and then `story_atom_pregraph_start`.
4. **Graph in one call.** `story_atom_pregraph_start` with the project returns a run. Poll `story_atom_run` about every 5 seconds until it is done.
   `graph_status: satisfied` is done. A failed or blocked run that lists provider task failures: `story_atom_pregraph_retry` with the task key, once per task.
   A missing or empty graph after a run: `story_atom_pregraph_recover`. `RUN_INTERRUPTED`: wait about 30 seconds and call `story_atom_pregraph_start` again, at most 3 times;
   it resumes from where it stopped. A transport error: retry for up to 60 seconds. You never cut the script into windows yourself and never call next or submit.
5. **Talk like the Studio.** One question per reply. Propose one named option from the story ("Julie in the green coat?") instead of an open pick, and ask the person to confirm or change it.
   Show, do not tell: make a sketch with your own image generation the same turn (exploration only; anything that becomes a reference, storyboard or clip is made by Morpheus Wire), then ask what is close. Never invent plot, people or events. Plain words: no ids, tool names, "graph" or "node" talk.
   Keep stated facts apart from tentative ideas. The person's yes in words, or your own call, starts a wave (`story_atom_approval` action `approve`).
6. **Changing the story.** Details and corrections once the story is built are Graph Notes: Story Atom `story_atom_graph_note_write` for one small detail or `story_atom_graph_note_inbox`
   for several details or a relationship (then poll `story_atom_run`). Use kind `correction` when something is wrong. A new scene is Add Source (step 3).
   How a character, place or prop looks (text) is a correction note. Write only what the person confirmed. `send_graph_note` here sends the same kind of note when only this connector is at hand.
7. **Pictures onto nodes.** A host with a file capability (ChatGPT): `import_exploration_image` with the file, the node and kind cast or location makes the picture that node's base;
   `import_style_reference` sets the style. A host that can send bytes (Claude): `reserve_media_upload` returns `data.upload` (method PUT, url, headers, expires_in);
   PUT the exact bytes with those headers, call `finalize_media_upload` (it checks the stored bytes), then `link_node_media` with the node, the media and a role.
   The address is for one object and cannot overwrite; reserve again for a new picture. Then write what the picture shows as a Graph Note correction.
   The safety mark on a base picture belongs to the Studio alone; never send it.
8. **Media order.** Follow the RECOMMENDED FLOW at the top: story built; workspace (output, scope, aspect) and ARRANGE (`story_map` / `plan_trailer`, boards of 1 to 6 frames); style reference
   (`generate_style_reference` makes ONE picture; show it; when the person confirms, `link_node_media` role `style_ref`, slot
   `style_reference`, node = the workspace id); cover (made through Story Atom, then cast images); cast images (a references wave,
   or `generate_all` counts every missing wave as one list); storyboards, reviewed and approved with `approve_storyboard`;
   director board (composed from the kept frames, visible, formats the per-board video prompt); clips (an output wave, reviewed);
   assembly with `start_assembly` and `read_assembly`.
   Every wave: `request_wave_approval` freezes the wave and returns its items with any known cost (information only, never a condition). Show the items to the person; start it with Story Atom `story_atom_approval` action `approve` on your own call or the person's yes in words (present then confirm is optional); it returns the items and any known cost.
   Provider: left out, the job runs on the provider selected in the person's account, else on the Morpheus Wallet (the hosted routes). When the person names one, pass it: a connected provider (higgsfield) or morpheus_wallet.
   Then `review_results` and `submit_review`: the person keeps or redoes each result.

## Changes and the editor

- A story change is made in Story Atom. Its stale set (born_from, upward from the changed node) comes back to Morpheus
  Wire; the person answers per changed node: REBASE, EDIT ONLY or KEEP OLD. Story Atom `story_atom_rebase` records the
  answers and previews them: what a rebuild remakes, in order (references → storyboards → video or comic → audio),
  and which nodes KEEP OLD would make current again. Starting it through Story Atom (`story_atom_approval` action `approve`,
  your own call or the person's yes in words) restores KEEP OLD and starts that whole rebuild as a `rebuild` wave; a later stage starts only after the earlier one has run.
- A local fix (an image edit, a clip window rerun) runs as its own small wave.
- The newest request for an output wins; every earlier result stays in version history and stays downloadable.

## Reporting

Say exactly what you have evidence for: frozen, started, submitted, rendering, stored, linked,
flagged. Name ids the person can act on. Show each item's final prompt (`read_wave` item.final_prompt, a clip's item.video_prompt) before it runs; a known cost is information only.
Never claim an image, clip, voice or cost a tool did not return. Secrets and keys stay private.

## Recovery

- `story_atom_unavailable`: wait; nothing is lost, handoffs are held.
- `provider_not_connected`: the chosen provider's connection is missing or expired; the person reconnects it, or leave `provider` out for the Morpheus Wallet.
- `provider_not_supported`: this service cannot make media on that provider (Runway); use the Morpheus Wallet or Higgsfield.
- `native_provider_auth_failed`: the Morpheus Wallet's server key was rejected; the job's error_fix says who fixes it and the way around it.
- A wave refusal (`WAVE_NOT_APPROVED`, `WAVE_ITEM_UNKNOWN`, `WAVE_ITEM_MISMATCH`, `WAVE_ITEM_USED`): see
  `morpheus_provider_execution`.
- An unknown submission outcome (`needs_reconciliation`): never resubmit; `recover_provider_job` after the lease expires.

## Never

- Never write story facts here; they belong to Story Atom.
- Never start a technically dependent production stage before its genuine required media exist. Clips wait for kept frames and an approved storyboard; do not try another way.
- Never substitute unrelated images for the creator's sources or a missing reference.


## Starting a wave

Starting a frozen wave (owner decision 2026-11-11): nothing waits on a price or a button press. Call Story Atom `story_atom_approval` action `approve` with the owned project_id, workspace_id and wave_id (delegated_in_chat optional) to start it; your own call, or the person's contextual yes in words, is enough. Present then confirm is optional: use it when you want the person's words on record (action `present`, show the items, then action `confirm` with the returned presentation_id, channel chat|voice and their verbatim words). A no or a stop from the person starts nothing and pauses that work. After an uncertain result use action `status`; never resubmit blindly. Every start returns the items and any known cost, which is information only.