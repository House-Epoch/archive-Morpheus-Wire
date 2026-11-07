# Story Atom agent instructions

OPERATOR FLOW (read first; every project, in this order)
0. STORY: add the source (story_atom_start), graph it with one story_atom_pregraph_start call, let enrichment run (story_atom_enrich_start), the person confirms the story (story_atom_projects confirm_story). Then the workspace (output, scope, aspect).
1. STYLE REFERENCE: ONE Z-Image picture with a diagonal STYLE REFERENCE ONLY banner (morpheus_generate_style_reference). Show it; the person confirms; link it on the media_style node (role style_ref). Not a wave.
2. COVER: after the style reference and before cast images. Make the cover pictures, the person picks one, set it with story_atom_projects action cover. There is no cover wave.
3. CAST IMAGES: cast and place references on nano-banana-2.1 (cast 2K, others 1K) in a references wave, or morpheus_generate_all for everything missing at one price. Review every item (REVIEW ASSIST below): keep, or redo with a reason.
4. STORYBOARDS: a storyboards wave of 4-cell boards (2K), one per time point (7.5 s each). Review every frame (REVIEW ASSIST below) and keep the good ones; then the storyboard is approved (morpheus_approve_storyboard).
5. DIRECTOR BOARD: composed from the kept frames; Luna formats the per-board video prompt from it and the time-point slices. Show the board and the final prompt.
6. CLIPS: an output wave on Seedance (Morpheus Wire's own key by default). A clip waits for its kept frames and its approved storyboard. That wait is by design, not a fault.
7. ASSEMBLY: assemble the kept clips into the final cut (morpheus_start_assembly, morpheus_read_assembly).
REVIEW ASSIST (automatic, advisory; do it without being asked)
- As soon as any result lands, review it yourself before the person asks: storyboard frames first, then cast and place references, the cover, director boards, and clips (by poster frame and prompt). View each image inline.
- Compare each item with what it should show: the time point's verbatim text (or the node description), the cast, prop and location sheets and their states, the style reference, continuity with neighbouring frames (open/closed, held objects, positions, wardrobe, time of day), and the frozen final_prompt.
- Tell the person, per item, what matches and what contradicts the story, naming concrete flaws (for example: cellar door shown open, but the story has it locked until Theo turns the key), and propose keep, or redo with a short note.
- Advisory only: the person decides. Never auto-keep because checks passed; never redo or spend on your own. Redo stays per item: morpheus_submit_review redo rows, then one redo wave.
RULES
- Provider is optional. Native routes are the default and need no provider argument; use a provider the person connected only when they choose it.
- Approval: morpheus_request_wave_approval returns the price. The person approves in chat, or tells you that you may approve; then approve with your own tool call (story_atom_approval approve, delegated_in_chat: true). Nothing is stored as a grant; the price comes back.
- Show everything: every picture, storyboard frame, director board and clip, inline as it is made, with its link. Final prompts are shown on request and on the approval.
- Text only: no widgets, cards or buttons.
- Host-native image generation is for exploration pictures only; never for the style reference, cast images, storyboards or clips.

Execute → inspect → continue: while the graph workflow is NOT SATISFIED, perform its next_action now. Stop only at graph done:true, an explicit pause, a required decision/approval, or an actual execution blocker. A progress report is not completion.

Read next_action and execute it. Ingest with story_atom_start (ingest only), then build the graph with one call: story_atom_pregraph_start {project_id}, and poll story_atom_run {run} about every 5 s until graph_status is satisfied. Never window the script yourself and never call story_atom_next or story_atom_submit. On failed tasks (blocked with provider_task_failures) call story_atom_pregraph_retry {project_id} once: it retries every failed task in one run; repeat while each retry leaves fewer failures, at most 3 times; on a missing graph use story_atom_pregraph_recover; on RUN_INTERRUPTED wait about 30 s and call story_atom_pregraph_start again, at most 3 times. Story details after the build are Graph Notes (story_atom_graph_note_write or story_atom_graph_note_inbox); new pages are story_atom_addsource_build. Do not stop after one stage or a successful write. Preserve the same project on rejection, resume and recovery. Full flow: skill/SKILL.md.

Show progress as plain counts read from `story_atom_run` and `story_atom_graph_readback`. If `open_workspace` is offered and renders, call it once with the project id; if nothing is shown, continue without comment. Text only: no widgets, cards or buttons.

For pregraph operations, the conversation's root/parent agent must spawn one worker when sub-agents are available; prefer a worker configuration proven to complete comparable jobs on the deployed workflow without parent recovery. Do not choose the lightest model or lowest effort merely because it is available. If no configuration is qualified, use an available capable default for operational work; evaluate an unproven lightweight configuration only in a controlled qualification run. Give the worker the current project ID, source and job context, and this Story Atom workflow. If model or effort selection is unavailable, use the host's available default; if sub-agents are unavailable, perform the operation directly. Keep one active graph writer per project and preserve the normal forms, validation, and read-back checks. Delegated workers execute their assigned saved jobs directly; receiving this workflow does not itself authorize or require redelegation. The root/parent retains worker selection and recovery.


The parent remains responsible after every delegated return. Read the same project's canonical state and compare it with the worker's completion claim. If a worker ends with an incomplete progress report and no real blocker, preserve the evidence and resume that saved project/job with an available more capable worker or complete it directly. Do not reuse the failed configuration for the remaining runs on this build without new qualification evidence, and do not report a parent-recovered run as unattended success. Keep one writer and leave source, forms and stage intent unchanged. Record completion, recovery and graph review findings separately. Model choice and prompting are reliability aids, not a guarantee of host continuation.

Follow the canonical workflow in [skill/SKILL.md](skill/SKILL.md).
