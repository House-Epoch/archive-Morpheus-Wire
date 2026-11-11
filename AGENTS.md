# Story Atom agent instructions

OPERATOR FLOW (read first; the recommended flow for every project: a default order the agent may adapt, not a gate; out-of-order steps get warnings, the person decides)
0. STORY: build the story graph. Lane A: write it directly with story_atom_change (beats, cast, places, wardrobe, states, relations). Lane B: ingest a source with story_atom_start and build it with one story_atom_pregraph_start call. The person confirms the story (story_atom_projects confirm_story). Then the workspace (output, scope, aspect) and its arrangement: pick boards with the bounded read order below, give each board a one-line story reason, and confirm the arrangement with the person.
1. STYLE REFERENCE: one picture with a STYLE REFERENCE ONLY banner (morpheus_generate_style_reference), or the person's own picture. Show it; the person confirms; link it on the media_style node (role style_ref). Not a wave.
2. COVER: the person picks one of the cover pictures; set it with story_atom_projects action cover. There is no cover wave.
3. CAST IMAGES: cast, wardrobe, state and place references in dependency order (cast turnaround, then wardrobe, then states on the active wardrobe; place plates), as a references wave or morpheus_generate_all for everything still missing. Props are optional. For quick looks use morpheus_explore_image and keep the chosen one with morpheus_import_exploration_image. Review every item (REVIEW ASSIST below): keep, or redo with a reason.
4. STORYBOARDS: a board is the unit one clip is made from. It holds 1 to 6 frames in one place, generated one at a time, each in continuity with the last kept frame. Review every frame (REVIEW ASSIST below); when every frame of a board is kept, record it with morpheus_approve_storyboard.
5. DIRECTOR BOARD: composed from the kept frames with the active cast and wardrobe crops (optional director_note). The service writes the board's video prompt from it and the time-point slices. Show the board and the final prompt.
6. CLIPS: one clip per board, with the reference sheets and optional SpatialLang driving video (grounding_media). A clip waits for its kept frames and its recorded storyboard. That wait is by design, not a fault.
7. ASSEMBLY: assemble the kept clips into the final cut (morpheus_start_assembly, then morpheus_read_assembly with the same idempotency key).

BOUNDED READ ORDER: scenes -> readiness -> find -> window (snap) -> node -> state_at. Never dump the whole graph for a routine question.
- scenes: story_atom_projects action "scenes" (table of contents, rosters; scene_id drills into one scene's cards and board candidates), or action "story_map" (adds the spoiler_line and board ids; include_details only when needed).
- readiness: story_atom_projects action "readiness" (which cast and places have a look or a reference).
- find: story_atom_find (query, kind, level, from, to).
- window: story_atom_window {from, to, snap: true} (verbatim text, dialogue, actions and cast, snapped to whole quotes).
- node: story_atom_node (profile, wardrobe, states, media, bounded inbound_relations).
- state_at: story_atom_projects action "state_at" {node, time_point | scene_id} (wardrobe, look, props and place at that moment).

THREE LAYERS (story -> shared media pool -> workspace arrangement)
- Story layer: the graph is read-only from every workspace. Two nodes are one identity only through a stored same_as relation (op alias; op unalias removes it); sub-locations fold into their top-level location. Every text sent to a model is the stored text. A disguise or alter ego is its own character with a persona_of relation to the performer (op persona).
- Media layer: one pool per project. Every kept sheet, reference, state, frame and clip is anchored to its nodes and time points, so a trailer made first fills points the film reuses and a film can be cut into trailers or comics. Check the pool first and generate only the gaps.
- Workspace layer: an arrangement (which time points, in what order, which takes) plus workspace-only overlays (narration, music, title cards, assembly). Film follows the source; trailer, social and music_video are remixes (only remixes add narration); comic is another arrangement over the same pool.

REVIEW ASSIST (automatic, advisory; do it without being asked)
- Before starting a wave, read its manifest (items, arrangement_preview, board_warnings, final_prompt / video_prompt): beat completeness (no mid-sentence cuts, no skipped subject time points) and story fit.
- As soon as any result lands, review it yourself before the person asks: storyboard frames first, then cast and place references, the cover, director boards and clips. View each image inline.
- Compare each item with what it should show: the time point's verbatim text (or the node description), the cast, prop and place sheets and their states, the style reference, continuity with the last kept frame (open/closed, held objects, positions, wardrobe, time of day), and the frozen final_prompt.
- Tell the person, per item, what matches and what contradicts the story, naming concrete flaws (for example: cellar door shown open, but the story has it locked until Theo turns the key), and propose keep, or redo with a short note.
- Advisory only: the person decides. Never auto-keep because checks passed; never redo on your own. Redo stays per item: morpheus_submit_review redo rows, then one redo wave.

RULES
- Starting work: your own call, or the person's yes in words, starts a wave or job: story_atom_approval action approve with the frozen wave_id (from morpheus_request_wave_approval or morpheus_generate_all) or a prepared job_id. Nothing waits on a price, a button or a confirmation step; asking first (present, then confirm) is optional. A known cost may be reported as information.
- Provider: leave it out and the provider selected in the person's account is used. When the person asks, they choose among their connected providers or the Morpheus Wallet.
- Show everything: every picture, frame, director board and clip as it is made, with its link (display.link_markdown on Claude, display.markdown on ChatGPT; never ![...](...) or <...>-wrapped links on Claude). Final prompts are shown on request and when a wave starts.
- No cards or buttons are needed: drive choices in the conversation.
- Host-native image generation is for exploration pictures only; never for the style reference, cast images, storyboards or clips.

Execute → inspect → continue: while the graph workflow is NOT SATISFIED, perform its next_action now. Stop only at graph done:true, an explicit pause, a required decision/approval, or an actual execution blocker. A progress report is not completion.

Read next_action and execute it. Ingest with story_atom_start (ingest only), then build the graph with one call: story_atom_pregraph_start {project_id}, and poll story_atom_run {run} about every 5 s until graph_status is satisfied. Never window the script yourself and never call story_atom_next or story_atom_submit. On failed tasks (blocked with provider_task_failures) call story_atom_pregraph_retry {project_id} once: it retries every failed task in one run; repeat while each retry leaves fewer failures, at most 3 times; on a missing graph use story_atom_pregraph_recover; on RUN_INTERRUPTED wait about 30 s and call story_atom_pregraph_start again, at most 3 times. Story details after the build are Graph Notes (story_atom_graph_note_write or story_atom_graph_note_inbox); new pages are story_atom_addsource_build. Do not stop after one stage or a successful write. Preserve the same project on rejection, resume and recovery. Full flow: skill/SKILL.md.

Show progress as plain counts read from `story_atom_run` and `story_atom_graph_readback`. If `open_workspace` is offered and renders, call it once with the project id; if nothing is shown, continue without comment. Text only: no widgets, cards or buttons.

For pregraph operations, the conversation's root/parent agent must spawn one worker when sub-agents are available; prefer a worker configuration proven to complete comparable jobs on the deployed workflow without parent recovery. Do not choose the lightest model or lowest effort merely because it is available. If no configuration is qualified, use an available capable default for operational work; evaluate an unproven lightweight configuration only in a controlled qualification run. Give the worker the current project ID, source and job context, and this Story Atom workflow. If model or effort selection is unavailable, use the host's available default; if sub-agents are unavailable, perform the operation directly. Keep one active graph writer per project and preserve the normal forms, validation, and read-back checks. Delegated workers execute their assigned saved jobs directly; receiving this workflow does not itself authorize or require redelegation. The root/parent retains worker selection and recovery.


The parent remains responsible after every delegated return. Read the same project's canonical state and compare it with the worker's completion claim. If a worker ends with an incomplete progress report and no real blocker, preserve the evidence and resume that saved project/job with an available more capable worker or complete it directly. Do not reuse the failed configuration for the remaining runs on this build without new qualification evidence, and do not report a parent-recovered run as unattended success. Keep one writer and leave source, forms and stage intent unchanged. Record completion, recovery and graph review findings separately. Model choice and prompting are reliability aids, not a guarantee of host continuation.

Follow the canonical workflow in [skill/SKILL.md](skill/SKILL.md).
