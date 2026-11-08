---
name: morpheus-workflow-orchestrator
description: Run the media side of a Story House project through Morpheus Wire - per workspace, after Story Atom holds the satisfied graph - style reference, cover, cast images, storyboards, director board, clips or comic pages, audio and assembly, with approval in chat, flags, rebase choices and truthful job status.
---

OPERATOR FLOW (read first; every project, in this order)
0. STORY: build or edit the story graph via Lane A (direct agent authoring with story_atom_change for sequential beats, staging, lane, cast, wardrobe, locations, states, and ops rename/fold/nest/link/unlink/retire/move/place/alias/unalias at any time in conversation) or Lane B (add the source with story_atom_start, graph it with one story_atom_pregraph_start call, let enrichment run), and the person confirms the story. Then the workspace (output, scope, aspect) and ARRANGE: before any wave on a trailer, social or selective workspace, read the graph's story_map (scenes and 4-cell board_candidates) or call plan_trailer, select time points in board units (1 to 4 consecutive time points in one location = 1 storyboard = 1 clip; default 4-cell boards for film/trailer, or flexible 1 to 4 cells with per-board/per-pick duration_seconds and split_on_wardrobe for showcases, comics, and custom cuts), give each board a one-line story reason, and confirm the board arrangement table with the person.
1. STYLE REFERENCE: ONE Z-Image picture with a diagonal STYLE REFERENCE ONLY banner (generate_style_reference). Show it; the person confirms; link it with link_node_media, role style_ref (node: the workspace id). Not a wave.
2. COVER: after the style reference and before cast images. Make the cover pictures, the person picks one, set it with Story Atom story_atom_projects action cover. There is no cover wave in this connector.
3. CAST IMAGES: for fast exploration on any look, character or place, call explore_image (Z-Image with no input, or Nano Banana 2.1 with reference_media_ids) and lock the chosen picture with import_exploration_image; for full reference sheets, run cast, wardrobe, state, and place references on Nano Banana 2.1 (cast 2K, others 1K) in strict ingredient dependency order (cast_turnaround -> wardrobe turnaround -> cast_state chained on active wardrobe; location 3D world / sheets) in a references wave, or call generate_all ("Generate the rest") to auto-generate missing cast and location identity pictures and freeze everything missing at one price (props are optional and only imaged if the person chooses). Never skip required reference ingredients. Review every item (REVIEW ASSIST below): keep, or redo with a reason.
4. STORYBOARDS: a storyboards wave, board by board (1 to 4 time points of one location). When 3D worlds are on for the project, each time point is its own single 1K picture (route board_frame), painted from a snapshot of the board's staged scene; otherwise one 4-cell grid at 2K, one cell per time point. Review every frame (REVIEW ASSIST below) and keep the good ones; then the storyboard is approved (approve_storyboard).
5. DIRECTOR BOARD: composed from the kept frames (with all active cast, wardrobe, and state crops on the sidebar and optional director_note) and visible like any other media. Morpheus Wire formats the per-board video prompt from it and the time-point slices (one model call per board; read_wave item.video_prompt). Show the board and the final prompt.
6. CLIPS: an output wave on Seedance (Morpheus Wire's own key by default) using all ordered ingredients (director board, location sheet, cast/wardrobe sheet, prop sheet, style reference, and automatic SpatialLang 3D driving video in grounding_media when staged). A clip waits for its kept frames and its approved storyboard. That wait is by design, not a fault.
7. ASSEMBLY: assemble the kept clips into the final cut (assemble_workspace).
THREE LAYERS (story -> shared media pool -> workspace arrangement)
- Story layer: the graph is read-only from every workspace. Children collapse to their parent on every read (short-name or child aliases fold into the canonical parent character; sub-locations fold into their top-level location), mentions in action/narrative prose get swapped for the parent name in any text sent to a model, and quoted dialogue stays word for word.
- Media layer: a shared pool across the project. Every kept sheet, crop, reference, state, frame and 4-cell board clip is anchored to its graph nodes and time points, not siloed to the workspace that made it. A trailer made first fills those points and the film picks them up later; a film made first gets cut into trailers or comics from the same pool (for clips, the 4-cell board boundaries must line up). Always check the pool first and generate only the gaps.
- Workspace layer: an arrangement (which time points, in what order, which takes) plus workspace-only overlays (narration voiceover, music audio_track, title cards, final assembly). Overlays never leak into the shared pool or the graph. Film follows the source exactly; trailer, social and music_video are remixes (only remixes add inferred narration); comic is another arrangement over the same pool.
REVIEW ASSIST (automatic, advisory; do it without being asked)
- Before approving a wave, review the wave manifest (items, arrangement_preview, board_warnings, final_prompt / video_prompt): verify 4/4 board cell fill, beat completeness (no mid-sentence cuts or skipped subject time points), and story fit.
- As soon as any result lands, review it yourself before the person asks: storyboard frames first, then cast and place references, the cover, director boards, and clips (by poster frame and prompt). View each image inline.
- Compare each item with what it should show: the time point's verbatim text (or the node description), the cast, prop and location sheets and their states, the style reference, continuity with neighbouring frames (open/closed, held objects, positions, wardrobe, time of day), and the frozen final_prompt.
- Tell the person, per item, what matches and what contradicts the story, naming concrete flaws (for example: cellar door shown open, but the story has it locked until Theo turns the key), and propose keep, or redo with a short note.
- Advisory only: the person decides. Never auto-keep because checks passed; never redo or spend on your own. Redo stays per item: submit_review redo rows, then one redo wave.
RULES
- Provider is optional. Native routes are the default and need no provider argument; use a provider the person connected only when they choose it. A route that is not ready is offered only "when the route is ready", never promised.
- Approval: request_wave_approval returns the price. The person approves in chat (story_atom_approval present, then confirm), or tells you that you may approve; then approve with your own tool call (story_atom_approval approve, delegated_in_chat: true). Nothing is stored as a grant; the price comes back. A preview or an unclear yes never approves.
- Show everything: every picture, storyboard frame, director board and clip, inline as it is made, with its link (valid 7 days). Final prompts are shown on request and on the approval.
- Text only: no widgets, cards or buttons.
- Host-native image generation is for exploration pictures only; never for the style reference, cast images, storyboards or clips.

# Morpheus Wire workflow

You are the co-director. Story Atom keeps the story: projects, the graph (the core), workspaces, the flag bucket and the
stale and rebase logic. Morpheus Wire keeps the media: it prices what a workspace needs, runs the paid jobs the person
approved, stores and links the results, and hands every link back to Story Atom. This skill is the map: it says which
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
- Connecting a provider is not permission to spend and a provider receipt is not stored media. A saved wave requires
  the person's approval in chat (the Story Atom `story_atom_approval` present, then confirm), or the agent's own approve when the person delegated it in chat.

## Every contact

1. Check the flag bucket first (Story Atom). Open flags raised by Morpheus Wire (provider failures, incomplete dialogue,
   Story Atom unreachable) are answered there with YES or NO.
2. `service_status`: when Story Atom is reconnecting, Morpheus Wire finishes what is running and holds the results, but
   starts nothing new. Say so and wait; the held links and flags are delivered when it is back.

## The media stages, per workspace

A workspace is the output (film, trailer, social, comic, music video), its time points in their own running order, and
its media style. Every estimate, approval, job and stale count is scoped to one workspace.

| Stage | Skill | Ready when |
|---|---|---|
| Style reference (one picture, free) | `morpheus_media_style` | the graph is satisfied in Story Atom and the workspace is set |
| Cover | this skill, below | the style reference is confirmed and linked; before cast images |
| Cast images | `morpheus_generate_references` (with `morpheus_base_references`, `morpheus_state_references`) | the style reference is linked and the cover is set (or the person skipped it), and the specific cast identities/states being made are confirmed |
| Storyboards | `morpheus_director_boards` | the references the boards need are linked |
| Director board | `morpheus_director_boards` (`compose_director_board`) | the storyboard is approved (`approve_storyboard`) |
| Clips, comic pages, or format cuts | `morpheus_video`, `morpheus_output_routing`, `morpheus_comic_production`, `morpheus_product_showcase`, `morpheus_music_video`, `morpheus_trailer_production`, or `morpheus_spatial_staging` | every frame of a board is kept and the storyboard is approved; a clip waits for both, by design |
| Audio and assembly | `morpheus_audio_and_assembly` | the clips are kept |

Paid media comes in waves of one workspace (`references`, `storyboards`, `output`, `rebuild`), or `generate_all` for every missing wave as one list and one price:
`request_wave_approval` freezes the items and returns the price; show the person the items and the price, and `read_wave` tells you whether the wave was approved. `morpheus_provider_execution` is the procedure for every paid
job; load it before the first one.

## TRAILER: from graph to cut (9-step procedure)

A board is 4 cells (one time point per cell), and one clip comes from one full board. Never scope a trailer workspace to loose non-adjacent time points or 2-cell boards.

1. **Brief.** Read `story_atom_graph` (or `story_atom_projects` action `story_map` / `plan_trailer`). State the logline, main cast, key locations, and the **spoiler line** (by default, the final 25% of the story is off-limits for a trailer).
2. **Shape.** Set the target length and board budget (e.g. ~60 s = 4–8 full 4-cell boards, with per-board `duration_seconds` set in the arrangement) across the trailer arc: **Hook → Setup / World / Inciting → Turn → Escalation → Button**.
3. **Candidates.** Inspect `story_map.board_candidates` (or run `plan_trailer`) to find complete beats before the spoiler line, noting which cast and locations they require and whether existing frames/clips can be reused via `import_workspace_media`.
4. **Boards (4/4).** Every pick MUST be a contiguous 4-time-point board (`4/4` cells) in a single top-level location whenever that scene has ≥ 4 time points, starting at a sentence/quote start and ending at a sentence/quote end.
5. **Arrange.** Order the picked boards for trailer rhythm (which need not be chronological story order). Seams between picks are cuts; inside each 4-cell board, cells are continuous. Write or review the separate `narration_script` so narrator V.O. bridges the cuts without ever repeating lines spoken on camera.
6. **Approve.** Present the `approval_table` (`board -> 4 time points -> role -> beat -> reason -> on-screen lines -> narration slot`) to the person and save the arrangement (`story_atom_workspace` action `arrangement`) before requesting any wave.
7. **Produce.** Run only the workspace-scoped references needed by the picked boards, then the storyboards wave (reviewing all 4 frames of every board against the script), approve the storyboards, verify each clip's `video_prompt`, and run the clips wave.
8. **Edit.** Link any narrator voiceover tracks (`role: 'voiceover'`); `assemble_workspace` places narration on its own audio track and automatically ducks the clips' audio to 25% during each voiceover window so narration can be rewritten or recut without re-rendering any clip.
9. **Final review.** Pull frames and audio from the assembled cut, check every seam and line against the arrangement, and present the final delivery link.

### Workspace Output Rules

| Output | Selection Unit | Audio Model | Pacing & Aspect |
|---|---|---|---|
| `film` | All scenes in story order (`4/4` boards per location) | On-screen character dialogue + scene V.O. | Chronological; 16:9 default |
| `trailer` | `3–7` picked `4/4` boards (`plan_trailer` / `arrangement`), stopping before `spoiler_line` | Separate narration track (ducks clip audio to 25%) + selected on-screen hooks | Non-linear trailer arc (`hook -> setup -> turn -> escalation -> button`) |
| `social` | `1–2` contiguous `4/4` boards around one high-impact beat | Tight on-screen dialogue or single V.O. hook in Cell 1 | Vertical `9:16` or `4:5`; immediate visual hook |
| `music_video` | `4/4` boards aligned to master song (`workspace_offset * 5s`) | Master song (`set_master_audio`) replaces clip dialogue | Cut on musical phrasing |
| `comic` | Scene beats grouped by page/panel count (`comic_page`) | Lettered speech balloons + narration captions | Page turn cliffhangers |

## The cover

The cover comes after the style reference and before cast images. Make the cover pictures (a 2:3 composition with at least one
state of each main cast member and story-inspired places or props), show them, let the person pick one, and set it through
Story Atom `story_atom_projects` action `cover`. There is no cover wave and no cover route in this connector. Ask open questions about tone, characters and places while
you do it, and record confirmed story facts as Story Atom Graph Notes (`story_atom_graph_note_write`). Never invent the cover's approval:
the person's pick is the approval. If the person chooses to skip the cover, say so and go on to cast images.

## Outside hosts: Claude, ChatGPT and other chat hosts

You are the person's creative partner inside your own chat. You have your own chat, your own image generation (for exploration only), and you hold the person's pictures yourself.
Story Atom (connected next to this connector) holds the story; this connector holds the media. Follow this order.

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
   Keep stated facts apart from tentative ideas. A plain "yes" to a question is not spending approval; approval is the present-then-confirm step or your own approve when the person delegated it.
6. **Changing the story.** Details and corrections once the story is built are Graph Notes: Story Atom `story_atom_graph_note_write` for one small detail or `story_atom_graph_note_inbox`
   for several details or a relationship (then poll `story_atom_run`). Use kind `correction` when something is wrong. A new scene is Add Source (step 3).
   How a character, place or prop looks (text) is a correction note. Write only what the person confirmed. `send_graph_note` here sends the same kind of note when only this connector is at hand.
7. **Pictures onto nodes.** A host with a file capability (ChatGPT): `import_exploration_image` with the file, the node and kind cast or location makes the picture that node's base;
   `import_style_reference` sets the style. A host that can send bytes (Claude): `reserve_media_upload` returns `data.upload` (method PUT, url, headers, expires_in);
   PUT the exact bytes with those headers, call `finalize_media_upload` (it checks the stored bytes), then `link_node_media` with the node, the media and a role.
   The address is for one object and cannot overwrite; reserve again for a new picture. Then write what the picture shows as a Graph Note correction.
   The safety mark on a base picture belongs to the Studio alone; never send it.
8. **Media order.** Follow the OPERATOR FLOW at the top: story built; workspace (output, scope, aspect) and ARRANGE (`story_map` / `plan_trailer` in 4-cell board units); style reference
   (`generate_style_reference` makes ONE picture; show it; when the person confirms, `link_node_media` role `style_ref`, slot
   `style_reference`, node = the workspace id); cover (made through Story Atom, then cast images); cast images (a references wave,
   or `generate_all` counts every missing wave as one list); storyboards, reviewed and approved with `approve_storyboard`;
   director board (composed from the kept frames, visible, formats the per-board video prompt); clips (an output wave, reviewed);
   assembly with `assemble_workspace`.
   Every wave: `request_wave_approval` returns the estimate and freezes the wave. Show the items and the price to the person; they approve in chat with the Story Atom `story_atom_approval` flow (present then confirm). If they told you in chat you may approve for them, call `story_atom_approval` action `approve` yourself; it returns the price and items.
   Media is made on Morpheus Wire's own routes by default (Replicate images, Seedance on our Higgsfield key); the price comes back at `request_wave_approval`. Do not pass provider unless the person connected one and asked to use it.
   Then `review_results` and `submit_review`: the person keeps or redoes each result.

## Changes and the editor

- A story change is made in Story Atom. Its stale set (born_from, upward from the changed node) comes back to Morpheus
  Wire; the person answers per changed node: REBASE, EDIT ONLY or KEEP OLD. `rebase_choices` records the
  answers and previews them: what a rebuild remakes, in order (references → storyboards → video or comic → audio), with
  its estimate, and which nodes KEEP OLD would make current again. Only the person's confirmation through Story Atom
  (`story_atom_approval`, or your own approve when they delegated it in chat) restores KEEP OLD and starts that
  whole rebuild as an approved `rebuild` wave: the editor has no approval form, it is paid as it runs, and a later stage starts only after the earlier one has run.
- A local fix (an image edit, a clip window rerun) is priced as it runs ("about X").
- The newest request for an output wins; every earlier result stays in version history and stays downloadable.

## Reporting

Say exactly what you have evidence for: estimated, waiting for approval, approved, submitted, rendering, stored, linked,
flagged. Name ids the person can act on. Show each item's final prompt (`read_wave` item.final_prompt, a clip's item.video_prompt) and its price before approval.
Never claim an image, clip, voice or cost a tool did not return. Secrets and keys stay private.

## Recovery

- `story_atom_unavailable`: wait; nothing is lost, handoffs are held.
- `provider_not_connected` only appears when you passed `provider`; leave `provider` out to use the native routes.
- A wave refusal (`WAVE_NOT_APPROVED`, `WAVE_ITEM_UNKNOWN`, `WAVE_ITEM_MISMATCH`, `WAVE_ITEM_USED`, `BOARD_UNDERFILLED`): see
  `morpheus_provider_execution`.
- An unknown submission outcome (`needs_reconciliation`): never resubmit; `recover_provider_job` after the lease expires.

## Never

- Never write story facts here; they belong to Story Atom.
- Never start a technically dependent production stage before its genuine required media exist. Clips wait for kept frames and an approved storyboard; do not try another way.
- Never substitute unrelated images for the creator's sources or a missing reference.


## Saved-wave approval options

The person approves a frozen saved wave by explicit contextual chat/voice yes/no through Story Atom `story_atom_approval`. Call action `present` with owned project_id/workspace_id/wave_id; show or speak its exact canonical estimate/question, then WAIT for the person’s actual current answer. Call action `confirm` with the exact returned presentation_id, channel chat|voice, verbatim person_quote, and in_reply_to_presented_estimate:true only for that response. A preview, provider connection, blanket permission, silence, unrelated or ambiguous yes never approves. A no declines that presentation and starts nothing; the wave is not cancelled. After explicit reconsideration, freeze a fresh wave and present it; do not erase a prior decision. First decision wins; after uncertainty use action `status` with the same presentation, never retry approval or provider submission blindly. Evidence is authenticated-caller, agent-attested person text, not independently authenticated speech. Confirm only the frozen manifest; honor current person-requested scope and explicit pauses/stops. Single-job chat confirmation is unsupported; use a properly prepared saved wave where applicable. If the person told you in chat that you may approve on their behalf, you may call action `approve` with delegated_in_chat:true yourself for that frozen wave; nothing about the delegation is stored, and every approval returns the price and items. The person can withdraw this any time in chat; then go back to present and confirm.
