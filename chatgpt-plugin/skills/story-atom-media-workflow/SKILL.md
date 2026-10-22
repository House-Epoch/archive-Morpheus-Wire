---
name: story-atom-media-workflow
description: Create or resume music videos, anime videos, films, storyboards and visual stories through Test Touch 1's connected Story Atom and Morpheus Wire tools. Use when this plugin is selected for creative work or the user reports an interrupted graph or media workflow.
---

# Story Atom media workflow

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
2. On first entry show `open_workspace {}`, the unselected project picker.
   Supply `query` or `source_name` only if the current tool schema supports
   them. A filename, title match or previous conversation is a recommendation,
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

Immediately after `story_atom_start` gives a project ID, the parent calls
`open_workspace {project_id}` in the person's conversation, before further
graph writes or delegation. Do the same before resuming an existing project.
Read the flag bucket and follow the live Story Atom skill.

Keep one active graph writer. When sub-agents are available, the parent delegates
pregraph to one capable worker as required by the live skill. The worker follows
the saved project's `next_action` through all stages without redelegating.
Without sub-agents, complete the loop directly.

Use the nested next job after accepted submissions. Repair rejected forms in
the same project with current node versions. Finish graph work only at
`done:true` with `next_action.kind: "complete"`, then independently read
`get_project_state` and `story_atom_flags`. Report validation and unresolved
creative choices separately. Ingestion finishing, an open navigator or a
healthy connection does not establish graph completion or media readiness.

## Route the media work

Agree the workspace's output, ordered moments and style through Story Atom.
Load the relevant live Morpheus skill at each stage:

| Stage | Live skill name |
| --- | --- |
| Style selection and style reference | morpheus_media_style |
| Characters, locations and props | morpheus_generate_references |
| Storyboards and frame review | morpheus_director_boards |
| Video clips | morpheus_video |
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

Use native image generation for the free style trial as prescribed by the
style skill. A trial is not a completed video or approved character reference.
After the person's choice, import that actual file, link its ready media ID,
record the workspace style and read it back.

For attachments, follow the actual host upload interface. Pass an absolute
local path only when the tool parameter explicitly expects one; otherwise use
the supplied uploaded-file object. The server cannot read the host's local path.
Use `morpheus_import_audio` for a recording when exposed. Read back its ready
receipt before setting A1. Keep signed file URLs out of durable notes and logs.

## Approval and recovery

Prepare the required media wave. Present its exact frozen canonical estimate
through `story_atom_approval`, then wait for the person's actual current answer.
General permission to build, test or repair is not approval to spend media
credits. Confirm only with the precise presentation ID and verbatim contextual
response. Previewing, silence, a provider connection or a disconnected "yes"
does not approve spending.

After a timeout or lost response, read the saved job or assembly receipt with
the same project and IDs before retrying. Do not blindly restart ingestion,
redispatch provider work or create another project. Follow the returned recovery
action. Report an actual blocker with its saved resume point. Do not promise
background continuation unless a real server job is running.

Keep graph validation, provider acceptance, stored media, links, rendered UI
and the downloadable final video as separate verification results. Distinguish
ChatGPT host/tool-session failures from plugin errors; do not attribute a crash
without evidence.
