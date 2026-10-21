---
name: morpheus-workflow-orchestrator
description: Run the media side of a Story House project through Morpheus Wire - per workspace, after Story Atom holds the satisfied graph - media style, project cover, references, storyboards, video or comic pages, audio and assembly, with the APPROVE widget, flags, rebase choices and truthful job status.
---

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
  says it is stored (`ingested`) and linked. Never infer completion from the conversation or a widget.
- Tool availability depends on the host. Inline-only tools (uploads, previews, selection) exist only in the inline
  widget. Never call a tool that is not exposed; name what is missing instead.
- Connecting a provider is not permission to spend and a provider receipt is not stored media. A saved wave requires
  person approval through its APPROVE button or the separate contextual Story Atom chat/voice confirmation procedure.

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
| Media style (trial, free) | `morpheus_media_style` | the graph is satisfied in Story Atom |
| Project cover discovery | this skill, below | a natural conversation after style selection, often alongside cast exploration; never a required completion gate |
| References | `morpheus_generate_references` (with `morpheus_base_references`, `morpheus_state_references`) | the style is chosen, and the specific cast identities/states being made are confirmed; an unfinished cover does not block work |
| Storyboards | `morpheus_director_boards` | the references the boards need are linked |
| Video or comic pages | `morpheus_video`, or `morpheus_output_routing` for comics | every frame of a board is kept |
| Audio and assembly | `morpheus_audio_and_assembly` | the clips are kept |

Paid media comes in waves of one workspace (`references`, `cover`, `storyboards`, `output`, `rebuild`):
`estimate_wave` shows the items and the route-table estimate; `request_wave_approval` freezes them for the APPROVE
widget; `read_wave` tells you whether the person approved. `morpheus_provider_execution` is the procedure for every paid
job; load it before the first one.

## The project cover

Guide the person naturally toward a project cover, usually after choosing a style and while exploring the primary cast.
Ask open questions about tone, possible outcomes, characters and places; show exploratory images, discuss reactions,
and record confirmed story facts through Story Atom's forms. Use those conversations to discover satisfying primary-cast
identity references and let the person promote their favorite images. The cover is a 2:3 visual composition that, when
made, includes at least one state of each main cast member and story-inspired places or props. This is a creative goal,
**not a mandatory gate**: cast references can be proposed, approved and produced while the cover is still being explored.
Never demand cover completion, invent its approval, or withhold an otherwise-ready paid reference wave merely because the
cover has not been finalized. The person promotes only images they like; paid `cover_edit` (Nano Banana 2.1) edits those
promoted images under its own approved `cover` wave. A finalized cover is linked to the project node as `role: "cover"`.

## Changes and the editor

- A story change is made in Story Atom. Its stale set (born_from, upward from the changed node) comes back to Morpheus
  Wire; the REBASE FORM asks the person per changed node: REBASE, EDIT ONLY or KEEP OLD. `rebase_choices` records the
  answers and previews them: what a rebuild remakes, in order (references → storyboards → video or comic → audio), with
  its estimate, and which nodes KEEP OLD would make current again. Only the person's REBASE press (it reaches Morpheus
  Wire through Story Atom, which mints a one-time press Morpheus Wire verifies) restores KEEP OLD and starts that
  whole rebuild as an approved `rebuild` wave: the editor has no approval form, it is paid as it runs, and a later stage starts only after the earlier one has run. You never start it from chat.
- A local fix (an image edit, a clip window rerun) is priced as it runs ("about X").
- The newest request for an output wins; every earlier result stays in version history and stays downloadable.

## Reporting

Say exactly what you have evidence for: estimated, waiting for APPROVE, approved, submitted, rendering, stored, linked,
flagged. Name ids the person can act on. Never claim an image, clip, voice or cost a tool did not return. Never disclose
prompts, model routing or pricing logic beyond the estimate the APPROVE widget shows.

## Recovery

- `story_atom_unavailable`: wait; nothing is lost, handoffs are held.
- `provider_not_connected`: the person connects Higgsfield on the Connectors page.
- A wave refusal (`WAVE_NOT_APPROVED`, `WAVE_ITEM_UNKNOWN`, `WAVE_ITEM_MISMATCH`, `WAVE_ITEM_USED`): see
  `morpheus_provider_execution`.
- An unknown submission outcome (`needs_reconciliation`): never resubmit; `recover_provider_job` after the lease expires.

## Never

- Never write story facts here; they belong to Story Atom.
- Never start a technically dependent production stage before its genuine required media exist. The exploratory project-cover conversation is not such a dependency.
- Never substitute unrelated images for the creator's sources or a missing reference.


## Saved-wave approval options

A frozen saved wave may be approved either by the existing APPROVE button or by explicit contextual chat/voice yes/no through Story Atom `story_atom_approval`. Call action `present` with owned project_id/workspace_id/wave_id; show or speak its exact canonical estimate/question, then WAIT for the person’s actual current answer. Call action `confirm` with the exact returned presentation_id, channel chat|voice, verbatim person_quote, and in_reply_to_presented_estimate:true only for that response. A preview, provider connection, blanket permission, silence, unrelated or ambiguous yes never approves. A no declines that presentation and starts nothing; the wave is not cancelled. After explicit reconsideration, freeze a fresh wave and present it; do not erase a prior decision. First decision wins; after uncertainty use action `status` with the same presentation, never retry approval or provider submission blindly. Evidence is authenticated-caller, agent-attested person text, not independently authenticated speech or widget proof. Confirm only the frozen manifest; honor current person-requested scope and explicit pauses/stops. Widget approval remains available; single-job chat confirmation is unsupported—use a properly prepared saved wave where applicable.
