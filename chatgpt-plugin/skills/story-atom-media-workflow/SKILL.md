---
name: story-atom-media-workflow
description: Create or resume music videos, anime videos, films, storyboards and visual stories through the connected Story Atom and Morpheus Wire tools. Use when this plugin is selected for creative work or the user reports an interrupted graph or media workflow.
---

# Story Atom media workflow

OPERATOR FLOW (read first; every project, in this order)
0. STORY: add the source (story_atom_start), graph it with one story_atom_pregraph_start call, let enrichment run (story_atom_enrich_start), the person confirms the story (story_atom_projects confirm_story). Then the workspace (output, scope, aspect).
1. STYLE REFERENCE: ONE Z-Image picture with a diagonal STYLE REFERENCE ONLY banner (morpheus_generate_style_reference). Show it; the person confirms; link it on the media_style node (role style_ref). Not a wave.
2. COVER: after the style reference and before cast images. Make the cover pictures, the person picks one, set it with story_atom_projects action cover. There is no cover wave.
3. CAST IMAGES: cast and place references on nano-banana-2.1 (cast 2K, others 1K) in a references wave, or morpheus_generate_all for everything missing at one price. Review every item (REVIEW ASSIST below): keep, or redo with a reason.
4. STORYBOARDS: a storyboards wave of 4-cell boards (2K), one per time point (8 s each). Review every frame (REVIEW ASSIST below) and keep the good ones; then the storyboard is approved (morpheus_approve_storyboard).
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

Use this plugin's connected tools. Story Atom owns source, graph, forms,
workspaces and approvals; Morpheus Wire owns media, provider jobs and assembly.
This skill is the entry point; live skills and returned schemas define current
operations. Do not substitute an unrelated generator for the requested workflow.

## Keep conversation context small

Load each live skill once for the active task and deployed build. Re-read it only
after a build/schema change or when needed instructions are no longer available.
Fetch the current project's state, flags and next job before requesting a full
graph. Read only the media stage in use; do not preload every stage or repeatedly
dump tool catalogs. Keep a compact resume note containing project/workspace IDs,
accepted creative corrections, the current stage, saved job/wave/assembly IDs,
approval status and next action. Canonical service state remains authoritative.
After interruption, recover those receipts rather than reconstructing the story
from conversation memory. Summarize large outputs; retain exact IDs and errors.

## Enter the current conversation

1. Read `story_atom_skill` and `morpheus_get_skill` with
   `name: "morpheus_workflow_orchestrator"`. Inspect
   `get_workflow_contract` for the namespaced media tool map only when the current
   catalog or returned action does not establish the mapping.
2. List or open projects with `story_atom_projects` (`list`, `open`). Show progress as plain counts read from `story_atom_run` and `story_atom_graph_readback`. If `open_workspace` is offered and renders, call it once with the project id; if nothing is shown, continue without comment. A filename, title match or previous conversation is a recommendation,
   not permission to select a saved project.
3. Respect a project explicitly selected or authorized in this conversation.
   A request to create a new video/story plus a supplied brief authorizes starting
   that new work; do not require a second confirmation. Ask for project selection
   only when the intended saved project is genuinely ambiguous. Never create an
   empty project merely to show the picker. Preserve complete source wording. A short brief
   can be the source; do not invent lyrics, transcripts or missing scenes.
4. Treat follow-up messages and attachments as steering the active project.
   Keep accepted corrections. Do not restart or duplicate a project after an
   interruption. Establish whether an image is a character, style or composition
   reference before promoting it to an approved asset. State reasonable working
   assumptions and continue independent work while a creative choice is pending.

## Complete and verify the graph

After `story_atom_start` gives a project ID, build the graph with the one call below before further graph writes or delegation. Do the same before resuming an existing project.
Read the flag bucket and follow the live Story Atom skill.

Story first: with only an idea, interview the person (goal, audience, place, what
changes; one question per reply), then write the treatment (Title / The story
beat by beat / Cast / Places / Look and style / Key moments) and build only after
clear approval. A beat is one time point (about 25 tokens) and one time point is 8 seconds including music, so beats = runtime / 8 (30 s is 4 time points; the last may be 6 s). If the workspace states another value, the workspace wins.

Build the graph with one call: `story_atom_pregraph_start {project_id}` after
`story_atom_start` (ingest only), then poll `story_atom_run {run}` about every
5 seconds (a polling interval). Never window the script and never call `story_atom_next` or
`story_atom_submit`. Failed tasks: `story_atom_pregraph_retry {project_id}` once, which retries them all in one run;
a missing graph: `story_atom_pregraph_recover`; `RUN_INTERRUPTED`: wait about
30 seconds and start again, at most 3 times. Keep one active graph writer.

After the build, story details and corrections are Graph Notes
(`story_atom_graph_note_write`, or `story_atom_graph_note_inbox` for several);
new scenes are `story_atom_addsource_build`. Finish graph work only when the run
reports `graph_status: satisfied`. Then `story_atom_enrich_start {project_id}` and poll `story_atom_run {run}`; read the story back to the person and call `story_atom_projects {action:'confirm_story'}` only when they say yes. Then independently read
`get_project_state` and `story_atom_flags`. Report validation and unresolved
creative choices separately. Ingestion finishing or a
healthy connection does not establish graph completion or media readiness.

## Route the media work

Agree the workspace's output, ordered moments and style through Story Atom.
Load the relevant live Morpheus skill at each stage:

| Stage | Live skill name |
| --- | --- |
| Style reference | morpheus_media_style |
| Cover and cast images | morpheus_generate_references |
| Storyboards and frame review | morpheus_director_boards |
| Director board and video prompt | morpheus_director_boards |
| Clips | morpheus_video |
| Song, clip sound and final cut | morpheus_audio_and_assembly |
| Provider jobs and recovery | morpheus_provider_execution |

Live skills use native names. Call the `morpheus_<native_name>` counterpart
from this plugin's current catalog; leave provider tool names inside arguments
unchanged. If a required tool is missing, report its exact name and preserve
the project. Never invent a call or claim an unperformed operation.

For music videos, establish the actual recording and measured duration early.
Check authorized connected files for a named recording before asking for it again.
Keep proposed phonetic treatments separate from verified sung lyrics. Do not
default an unknown tempo or meter to 120 BPM / 4 beats.

Exploration pictures may use native image generation or `morpheus_explore_image`; they are never the style reference, cast images, storyboards, director boards or clips, which always use Morpheus Wire. After the person's choice, import that actual file (`import_exploration_image`, or `reserve_media_upload`, a PUT of the bytes and `finalize_media_upload`), link its ready media ID with `link_node_media`, write what the picture shows as a Graph Note correction, record the workspace style and read it back. The style reference is ONE picture (Z-Image, diagonal STYLE REFERENCE ONLY banner), made with `morpheus_generate_style_reference` and linked with role `style_ref`.

Media order: workspace (output, scope, aspect); style reference; cover (`story_atom_projects` action `cover`, no cover wave); cast images (references wave, or `morpheus_generate_all`); storyboards (4-cell boards, every frame kept, then `morpheus_approve_storyboard`); director board (the per-board video prompt); clips (Seedance on Morpheus Wire's own key by default; a clip waits for its kept frames and approved storyboard, by design); assembly. Each wave is priced by `request_wave_approval`. A provider is optional. Show every picture, frame, director board and clip inline with its link; final prompts are shown on request and on the approval. Text only: no widgets, cards or buttons.

For attachments, follow the actual host upload interface. Pass an absolute
local path only when the tool parameter explicitly expects one; otherwise use
the supplied uploaded-file object. The server cannot read the host's local path.
Use `morpheus_import_audio` for a recording when exposed. Read back its ready
receipt before setting A1. Keep signed file URLs out of durable notes and logs.

## Approval and recovery

Prepare the required media wave. Present its exact frozen canonical estimate
through `story_atom_approval`, then wait for the person's actual current answer (or approve it yourself with `delegated_in_chat:true` when the person delegated that in chat).
General permission to build, test or repair is not approval to spend media
credits. Confirm only with the precise presentation ID and verbatim contextual
response. Previewing, silence, a provider connection or a disconnected "yes"
does not approve spending. If the person told you in chat you may approve on their behalf, you may call story_atom_approval action approve yourself; every approval returns the price and items, and the person can withdraw this any time in chat.

After a timeout or lost response, read the saved job or assembly receipt with
the same project and IDs before retrying. Do not blindly restart ingestion,
redispatch provider work or create another project. Follow the returned recovery
action. Report an actual blocker with its saved resume point. Do not promise
background continuation unless a real server job is running.

Keep graph validation, provider acceptance, stored media, links, rendered UI
and the downloadable final video as separate verification results. Distinguish
ChatGPT host/tool-session failures from plugin errors; do not attribute a crash
without evidence.
