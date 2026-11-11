---
name: morpheus-provider-execution
description: The one exact procedure for turning a workspace's required media into paid provider jobs - the person's go-ahead in chat, the route table (model, size, fallback, known costs as information) every media skill uses, the 720p video default, the job queue, collection and linking.
---

# Provider execution: from required media to a paid job

Every media skill (media style, references, cover, storyboards, video, comic pages, voiceover) ends in this procedure.
Follow it step by step. Do not improvise model ids, sizes, argument shapes or prices: the route table and the wave
already hold them. The story graph, the workspaces and the flag bucket live in Story Atom; Morpheus Wire prices, makes,
stores and links the media and hands every link back to Story Atom.

## The rules that never bend

1. **Nothing runs without the person's go-ahead.** No price blocks anything (owner decision 2026-11-09): a known cost comes back as
   information (`cost_info`), an unknown one says so, and neither is ever a condition. The person approves in chat (present then confirm
   with their words through Story Atom story_atom_approval, contextual to the frozen wave). If the person told you in chat you may approve on their
   behalf, call action approve yourself; every approval returns the items and any known cost, and the person can withdraw this
   any time in chat. A single job or a rebuild is approved the same way, through `story_atom_approval`.
   Never invent consent or treat a preview, generic permission or unrelated yes as approval.
2. **Connecting a provider is not permission to spend.** Costs are information only: the route-table cost when one is known,
   otherwise "not known". There is no budget ceiling, no credit tracking and no refusal for a missing or unknown price.
3. **Video is 720p by default (CLIP_RESOLUTION), standard bitrate, native audio, at most 30 seconds.** `prepare_provider_job` adds the
   configured resolution when it is missing; a resolution or bitrate the person asked for is used as given and never refused.
4. **One submission per job.** Never resubmit a job that is `dispatching`, `response_received`, `needs_reconciliation`,
   `ingested` or `provider_failed`. An unclear outcome may already have spent credits.
5. **Newest request wins.** A newer request for the same output cancels an older one still queued; one already running
   finishes and its result is kept in version history, never deleted.
6. **Every failure raises a flag.** A failed provider job, a refused output or an incomplete dialogue is flagged in the
   project's Story Atom flag bucket by the service; report what you raise with `raise_flag` yourself (a review finding
   before the person sees a result).
7. **Report states exactly.** `prepared`, `approved`, `dispatching`, `response_received`, `ingested` (stored and verified)
   and linked are different states. Name the one you have evidence for.

## The route table

These are the only routes. Route names are the slots Story Atom's `required_media` asks for. Model ids are Higgsfield
MCP catalog ids.

| Route | Tool | Model | Arguments | Fallback model | Fallback arguments |
|---|---|---|---|---|---|
| `cast_turnaround` | `generate_image` | `nano_banana_2_1` | thinking_level=high, resolution=2k, aspect_ratio=16:9 | — | — |
| `prop_base` | `generate_image` | `nano_banana_2_1` | thinking_level=high, resolution=1k, aspect_ratio=1:1 | — | — |
| `prop_grid` | `generate_image` | `nano_banana_2_1` | thinking_level=high, resolution=1k | — | — |
| `product_hero` | `generate_image` | `nano_banana_2_1` | thinking_level=high, resolution=1k | `gpt_image_2_5` | variant=flare, quality=high |

`prop_grid` has no fixed aspect: `prepare_provider_job` sets the canvas to the cols × rows of its cells (base + states). It is an edit: its one input is the prop base (`step: "base"`), and it takes no style image.
| `identity_variant` | `generate_image` | `nano_banana_2_1` | thinking_level=high, resolution=2k, aspect_ratio=16:9 | `gpt_image_2_5` | variant=flare, quality=high, aspect_ratio=16:9 |
| `cast_state` | `generate_image` | `nano_banana_2_1` | thinking_level=high, resolution=2k, aspect_ratio=16:9 | `gpt_image_2_5` | variant=flare, quality=high, aspect_ratio=16:9 |
| `person_age` | `generate_image` | `nano_banana_2_1` | thinking_level=high, resolution=2k, aspect_ratio=16:9 | `gpt_image_2_5` | variant=flare, quality=high, aspect_ratio=16:9 |
| `wardrobe` | `generate_image` | `nano_banana_2_1` | thinking_level=high, resolution=2k, aspect_ratio=16:9 | `gpt_image_2_5` | variant=flare, quality=high, aspect_ratio=16:9 |
| `condition` | `generate_image` | `nano_banana_2_1` | thinking_level=high, resolution=2k, aspect_ratio=16:9 | `gpt_image_2_5` | variant=flare, quality=high, aspect_ratio=16:9 |
| `prop_mode` | `generate_image` | `nano_banana_2_1` | thinking_level=high, resolution=1k, aspect_ratio=1:1 | `gpt_image_2_5` | variant=flare, quality=high, aspect_ratio=1:1 |
| `location_draft` | `generate_image` | `nano_banana_2_1` | thinking_level=high, resolution=1k, aspect_ratio=16:9 | — | — |
| `location_icon` | `generate_image` | `nano_banana_2_1` | thinking_level=high, resolution=1k, aspect_ratio=1:1 | `gpt_image_2_5` | variant=flare, quality=high, aspect_ratio=1:1 |
| `location_final` | `generate_image` | `nano_banana_2_1` | thinking_level=high, resolution=1k, aspect_ratio=16:9 | `gpt_image_2_5` | variant=flare, quality=high, aspect_ratio=16:9 |
| `location_state` | `generate_image` | `nano_banana_2_1` | thinking_level=high, resolution=1k, aspect_ratio=16:9 | `gpt_image_2_5` | variant=flare, quality=high, aspect_ratio=16:9 |
| `place_landmark` | `generate_image` | `nano_banana_2_1` | thinking_level=high, resolution=1k, aspect_ratio=16:9 | `gpt_image_2_5` | variant=flare, quality=high, aspect_ratio=16:9 |
| `sublocation` | `generate_image` | `nano_banana_2_1` | thinking_level=high, resolution=1k, aspect_ratio=1:1 | `gpt_image_2_5` | variant=flare, quality=high, aspect_ratio=1:1 |
| `tour` | `generate_image` | `nano_banana_2_1` | thinking_level=high, resolution=1k, aspect_ratio=21:9 | `gpt_image_2_5` | variant=flare, quality=high, aspect_ratio=21:9 |
| `style_transfer` | `generate_image` | `nano_banana_2_1` | thinking_level=high, resolution=1k, aspect_ratio=16:9 | `gpt_image_2_5` | variant=flare, quality=high, aspect_ratio=16:9 |
| `board_frame` | `generate_image` | `nano_banana_2_1` | thinking_level=high, resolution=1k, aspect_ratio=16:9 | `gpt_image_2_5` | variant=flare, quality=high, aspect_ratio=16:9 |
| `frame_edit` | `generate_image` | `nano_banana_2_1` | thinking_level=high, resolution=1k | `gpt_image_2_5` | variant=flare, quality=high |
| `frame_regenerate` | `generate_image` | `nano_banana_2_1` | thinking_level=high, resolution=1k | `gpt_image_2_5` | variant=flare, quality=high |
| `comic_page` | `generate_image` | `nano_banana_2_1` | thinking_level=high, resolution=1k, aspect_ratio=2:3 | `gpt_image_2_5` | variant=flare, quality=high, resolution=2k, aspect_ratio=2:3 |
| `studio_image` | `generate_image` | `nano_banana_2_1` | thinking_level=high, resolution=1k | — | — |
| `image_edit` | `generate_image` | `nano_banana_2_1` | thinking_level=high, resolution=1k | — | — |
| `cast_edit` | `generate_image` | `nano_banana_2_1` | thinking_level=high, resolution=1k, aspect_ratio=1:1 | — | — |
| `clip` | `generate_video` | `seedance_2_5` | mode=omni_reference, resolution=720p, bitrate_mode=standard, generate_audio=true | — | — |
| `music_video_clip` | `generate_video` | `seedance_2_5` | mode=omni_reference, resolution=720p, bitrate_mode=standard, generate_audio=true | — | — |
| `clip_extend` | `generate_video` | `seedance_2_5` | mode=video_edit, resolution=720p, bitrate_mode=standard, generate_audio=true | — | — |
| `voiceover` | `generate_audio` | `text2speech_v2` | variant=elevenlabs, voice_type=preset | — | — |

Notes that change what you tell the person:
- Not ready by default: only `clip_extend` (`clip` is ready when the server has its Higgsfield key). `cast_state`, `person_age`, `wardrobe`, `condition`, `frame_edit`, `frame_regenerate`, and `comic_page` are active and ready by default unless overridden in `ROUTES_NOT_READY`.
  If a route is in `routes_not_ready`, a wave lists its slots in `unrouted` with reason `route_not_ready`, and preparing
  one is refused with `route_not_ready`. Tell the person that step comes later; never try it another way. `get_workflow_contract` lists any disabled routes in `routes_not_ready`.

- Every image route is Nano Banana 2.1 with `thinking_level=high` (owner rule, 2026-10-29: every image except exploration), at
  `resolution=1k` except the character reference sheets (`cast_turnaround` and its edits) and storyboards at `resolution=2k`
  (owner rule, 2026-10-31). Higgsfield's `nano_banana_2_1` has no `quality` field. With the service's Replicate key set, every
  Nano Banana 2.1 image is made on Replicate `google/nano-banana-2.1` with Google web search and image search grounding on
  (owner rule, 2026-10-31); the job, its approval and its price are the same.
- A cast member's base sheet in a wave is `cast_turnaround`: one Nano Banana 2.1 edit of the cast guide (image 1), with the style
  reference; a supplied portrait from any workspace of the project goes first, as image 1, ahead of the template.
- Nano Banana 2.1 makes the first image of a cast member (the turnaround sheet), a prop's base (`prop_base`, text only)
  and a location's step 1 draft (`location_draft`, text only unless the person picked an exploration picture of the place, which is then image 1). A prop's state grid (`prop_grid`) is an edit of the base.
  These have no fallback. Every other image of the same subject is an edit of an existing image on Nano Banana 2.1 (a connected provider may fall back where the table says so; native routes have no fallback). Never make a second image of an existing subject from text alone.
- Location steps 2 (`location_icon`, and a sub-location's `sublocation`) and 3 (`location_final`) are Nano Banana 2.1 edits.
- With 3D worlds on for the project, `location_draft` is skipped: `location_icon` (16:9) repaints the world's inside view and `location_final` repaints its view from above, with the perspective as image 2.
- `frame_edit` and `frame_regenerate` take the workspace's chosen aspect; their rows write no ratio, so prepare must supply it.
- `studio_image` and `cast_edit` are Studio-only routes; a host does not prepare them.
- With 3D worlds on, a storyboard is one `board_frame` per time point: 1K, 16:9, image 1 the scene snapshot, then the cast, the style reference, and the location last.
- Without worlds, a storyboard is one 16:9 generation of four frames (2016×1134 recorded as its source size; generated at 2k), dissected by code;
  comic pages (`comic_page`) are Nano Banana 2.1 at 2:3, fewer panels allowed.
- A clip's duration is set per board/pick in the workspace arrangement (`duration_seconds`, at most 30 seconds; time points in the graph are sequential and laned with zero duration), with native audio. Its one automatic dialogue
  extension (`clip_extend`) runs only when the server opts in (AUTO_CLIP_EXTENSION=true): then, if Whisper finds the dialogue cut off, the service extends the clip
  once from its last 3 seconds with "Finish scene dialogue." and the unspoken lines. Still missing after that, it raises
  a flag and nothing more runs until the person asks. With the opt-in off, a cut-off clip is only flagged.

What each route is known to cost (Higgsfield credits, the route table; information only, never a condition): Nano Banana 2.1 at 1k 1.5 for every image route, storyboards
and comic pages included (the table still prices 2K at 2 and 4K at 3), Seedance 3 per second at 480p (a 30 s
clip is 90); 720p and other resolutions have no table price, so their cost is reported as not known. Voiceover line 0.15.

## Waves: the required media of one workspace

Every generate, cost and stale count is scoped to one workspace. Paid media is approved in waves, usually in this sequence (recommended, not enforced):

| Wave | What Story Atom says the workspace still needs | Routes |
|---|---|---|
| `references` | identities, states, locations, props and the workspace's style transfer | Nano Banana 2.1 image routes |
| `storyboards` | one board per four time points of one location; a board staged in a world is one image per time point | `storyboard`, or `board_frame` with a world |
| `output` | clips (with their one extension), comic pages, voiceover lines | `clip`, `comic_page`, `voiceover` |
| `rebuild` | every stale media item of the workspace (Story Atom's `stale_set`), by the route that made it, in build order; started and approved by the person's confirmation through Story Atom | any |

1. **Request approval.** `request_wave_approval` with `project_id`, `workspace_id`, `wave` (`include` or `exclude` with item
   keys to make only some) and an `idempotency_key`. It freezes every item (`key`, `label`, `route`, `model`, `credits`,
   `fallback_credits`) and the `estimate_credits`; the service counts and prices, you cannot name a price. Slots Morpheus
   has no route for come back in `unrouted`; report them.
2. **Show it.** Tell the person in a few lines: how many items of each kind and the amount in credits. Once jobs run,
   each job's `provider_reported_amount` is what the provider itself reported spending; show that, never your own sum.
3. **Approve.** Use Story Atom story_atom_approval present to show its canonical estimate and the items and price, and obtain a contextual person yes/no through confirm. If the person told you in chat you may approve for them, call story_atom_approval action approve yourself; it returns the price and items. No approval occurs on preview (NOT YET leaves it waiting).
4. **Wait.** When the person approved, call `read_wave` with the `wave_id`. `approved` lasts 24 hours;
   `pending_approval` means not yet (say so and stop); `expired` or `cancelled` means request it again.
5. **Render the wave.** For each item, prepare its job with `wave_id` and `item_key` (step 3 below). It is admitted at
   once (`state: approved`) and the queue submits it. An item allows its job and one retry (a clip: its extension).

Wave refusals, and what to do:

- `WAVE_NOT_APPROVED`: not approved yet, or its 24 hours ran out. Ask for approval again.
- `WAVE_ITEM_UNKNOWN`: this item is not in the wave. Estimate and request a wave for it.
- `WAVE_ITEM_MISMATCH`: the job's route or model is not the item's. Use the route table exactly (primary or fallback).
- `WAVE_ITEM_USED`: the item already ran its approved jobs. A new run needs a new APPROVE.

## The procedure

### 1. Check that dispatch can happen

- `list_media_providers`: Higgsfield must be connected. If it is not, tell the person to connect it on the Morpheus Wire
  Connectors page and stop.
- `list_provider_tools` with `provider: "higgsfield"`: the route's tool must be listed. `get_provider_tool_schema` for it:
  Higgsfield takes `{ params: { model, prompt, medias, ... } }`.
- `service_status`: when Story Atom is reconnecting, nothing new starts; running jobs finish and their results are held.

### 2. Hand over the input media

Pass each input as `inputs` to `prepare_provider_job`: a provider `role` (`image_references`, or `video_references` for a
source clip) and a Morpheus `media_id`, in submission order. The service sends the TAGGED copy of a reference (its name
burned in), never the clean one, and carries each input to the person's Higgsfield account only for an approved job,
seconds before dispatch. Do not fill `params.medias` yourself and do not call `media_import_url`: the service owns that
list. Never drop an input to get a job through.

### 3. Prepare the job

Call `prepare_provider_job` with:

- `project_id`, `workspace_id`, `provider: "higgsfield"`, `route`, `tool` from the route table
- `prompt` = the route's template filled from the Story Atom graph, word for word; `prompt_field: "params.prompt"`
- `arguments` = `{ params: { model, ...route arguments } }` (no `params.medias`: a job with both is refused,
  `provider_medias_conflict`)
- `inputs` (step 2); `association`: where the result is linked (`role`, `node` or `targets`, `slot`, `workspace_id`,
  `time_point`, `rebase`), frozen with the job. A frame or clip lists every time point it covers (snap-back).
- for a clip: `dialogue` (each time point's lines, in order) and `tag_details`, which the Whisper check and its one
  extension use
- `wave_id` and `item_key` when the job belongs to an approved wave; `output_key` for a one-off redo outside a wave
- `idempotency_key`: `<route>:<node>:<attempt>`, for example `cast_turnaround:character_ren:1`.

### 4. Approval and submission

- **In a wave:** the job comes back `approved`: the queue submits it. You may also call `execute_provider_job` with
  `job_id` and `expected_version` once.
- **Outside a wave:** the job is `prepared` and waits for approval (`story_atom_approval`). Tell the person in one short message what
  will be made, on which model, at which size, and the estimate. Read `read_provider_job` once after they approved.
- `needs_reconciliation`, or a receipt that could not be recorded: do not submit again. Use `recover_provider_job` only
  after the lease has expired.
- `provider_contract_changed`: the provider's tool changed since you prepared. Prepare again.
- `story_atom_unavailable`: Story Atom is reconnecting; nothing new starts. Say so and wait.
- A provider failure (`provider_failed`): prepare the fallback model of the same route (a new attempt). Never fall back
  after a timeout or an unknown outcome.

### 5. Collect, store and link

The queue collects running jobs on its own; `collect_provider_job` does the same on demand. It reads the provider's job
status with its read-only status tool: no credits, no new approval.

- `still working`: nothing is stored yet; collect again after `poll_after_seconds`.
- `ingested`: every result was downloaded from the provider's own servers, checked (type from its bytes, size, SHA-256)
  and stored with provenance. With the default `link: true` it is linked with the job's frozen `association`, a tagged
  copy is kept beside every reference, and the link is handed to Story Atom (held while it is unreachable).
- `provider_failed`: nothing usable; a flag is already in the bucket. Offer the fallback.
- An `output_*` error: the result was refused and nothing was stored. Report the code. Do not resubmit.
- `link: false` stores without linking; link later with `link_node_media`.

Never upload a provider result by hand or ask the person to: the service stores it. Uploads are for the creator's own
files (photos, the master song). Review each result against its graph node and flag problems before the person sees it.

## Final report for each job

State, with evidence: the route, model, size and seconds; the job id and its last state; whether the media is stored
(`ingested`, media id) and linked (role, node, time points), or what blocks it; the wave and workspace it belongs to;
what the person must do next (approve in chat, wait for the render; connect a provider only if they want to use their own).


## Saved-wave approval options

The person approves a frozen saved wave by explicit contextual chat/voice yes/no through Story Atom `story_atom_approval`. Call action `present` with owned project_id/workspace_id/wave_id; show or speak its exact canonical estimate/question, then WAIT for the person’s actual current answer. Call action `confirm` with the exact returned presentation_id, channel chat|voice, verbatim person_quote, and in_reply_to_presented_estimate:true only for that response. A preview, provider connection, blanket permission, silence, unrelated or ambiguous yes never approves. A no declines that presentation and starts nothing; the wave is not cancelled. After explicit reconsideration, freeze a fresh wave and present it; do not erase a prior decision. First decision wins; after uncertainty use action `status` with the same presentation, never retry approval or provider submission blindly. Evidence is authenticated-caller, agent-attested person text, not independently authenticated speech. Confirm only the frozen manifest; honor current person-requested scope and explicit pauses/stops. Single-job chat confirmation is unsupported; use a properly prepared saved wave where applicable. If the person told you in chat that you may approve on their behalf, you may call action `approve` with delegated_in_chat:true yourself for that frozen wave; nothing about the delegation is stored, and every approval returns the price and items. The person can withdraw this any time in chat; then go back to present and confirm.
