---
name: morpheus-provider-execution
description: The one exact procedure for turning a workspace's required media into
  provider jobs - starting a frozen wave, the provider choice, the route table (model,
  size, fallback, known costs as information) every media skill uses, the 720p video
  default, the job queue, collection and linking.
permalink: luna-portal/repos/morpheus-media/skills/morpheus-provider-execution/skill
---

# Provider execution: from required media to a provider job

Every media skill (media style, references, cover, storyboards, video, comic pages, voiceover) ends in this procedure.
Follow it step by step. Do not improvise model ids, sizes or argument shapes: the route table and the wave
already hold them. The story graph, the workspaces and the flag bucket live in Story Atom; Morpheus Wire counts, makes,
stores and links the media and hands every link back to Story Atom.

## The rules that never bend

1. **Nothing waits on a price or a button press** (owner decisions 2026-11-09, 2026-11-11). A frozen wave starts with Story Atom
   `story_atom_approval` action approve: your own call, or the person's contextual yes in words, is enough; present then confirm is
   optional. A no or a stop from the person starts nothing. A known cost comes back as plain information (`cost_info`); an unknown one says so.
2. **The provider.** Left out, a job runs on the provider selected in the person's account (when the caller passes it), else on the
   Morpheus Wallet (the hosted routes). A named provider overrides it: higgsfield (a connected account) or morpheus_wallet.
   A missing or expired connection is refused with `provider_not_connected`; a provider this service cannot serve (Runway) with
   `provider_not_supported`; a rejected Wallet server key fails the job with `native_provider_auth_failed` and an `error_fix` sentence.
3. **Video is 720p by default (CLIP_RESOLUTION), standard bitrate, native audio, at most 30 seconds.** `prepare_provider_job` adds the
   configured resolution when it is missing; a resolution or bitrate the person asked for is used as given and never refused.
4. **One submission per job.** Never resubmit a job that is `dispatching`, `response_received`, `needs_reconciliation`,
   `ingested` or `provider_failed`. An unclear outcome may already have run at the provider.
5. **Newest request wins.** A newer request for the same output cancels an older one still queued; one already running
   finishes and its result is kept in version history, never deleted.
6. **Every failure raises a flag.** A failed provider job, a refused output or an incomplete dialogue is flagged in the
   project's Story Atom flag bucket by the service; put your own review findings there too (`story_atom_flags`) before the
   person sees a result.
7. **Report states exactly.** `prepared`, `approved` (admitted under a started wave), `dispatching`, `response_received`, `ingested` (stored and verified)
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
  `resolution=1k` except the character reference sheets (`cast_turnaround` and its edits) at `resolution=2k`; storyboard frames
  are `1k`. Higgsfield's `nano_banana_2_1` has no `quality` field.
- Where pictures run (owner rule, 2026-11-11): with Higgsfield as the provider (named, or selected in the account), every Nano Banana
  and Z-Image picture runs on the person's Higgsfield: jobs, `generate_style_reference`, `explore_image`. A shape Higgsfield lacks
  stays hosted, with warning higgsfield_unsupported_kept_hosted. The field dispatched_on says where each went.
- Morpheus Wallet only: its pictures run on Replicate (`google/nano-banana-2.1`, grounded; Z-Image Turbo), free to the person.
- The STYLE REFERENCE picture is the look: every image route takes it as an input when the workspace has one (several linked
  pictures go in as one stitched sheet with the STYLE REFERENCE band). The style line is optional text: a missing style line or
  descriptive field never blocks a job; the result names the node and field (warning graph_field_missing), or says the look is unanchored
  (`style_unanchored`) when there is neither a style reference nor a style line. Only a missing subject (a name) refuses.
- A cast member's base sheet in a wave is `cast_turnaround`: one Nano Banana 2.1 edit of the cast guide (image 1), with the style
  reference; a supplied portrait from any workspace of the project goes first, as image 1, ahead of the template.
- Nano Banana 2.1 makes the first image of a cast member (the turnaround sheet), a prop's base (`prop_base`, text only)
  and a location's step 1 draft (`location_draft`, text only unless the person picked an exploration picture of the place, which is then image 1). A prop's state grid (`prop_grid`) is an edit of the base.
  These have no fallback. Every other image of the same subject is an edit of an existing image on Nano Banana 2.1 (a connected provider may fall back where the table says so; native routes have no fallback). Never make a second image of an existing subject from text alone.
- Location steps 2 (`location_icon`, and a sub-location's `sublocation`) and 3 (`location_final`) are Nano Banana 2.1 edits.
- With 3D worlds on for the project, `location_draft` is skipped: `location_icon` (16:9) repaints the world's inside view and `location_final` repaints its view from above, with the perspective as image 2.
- `frame_edit` and `frame_regenerate` take the workspace's chosen aspect; their rows write no ratio, so prepare must supply it.
- `studio_image` and `cast_edit` are Studio-only routes; a host does not prepare them.
- A storyboard is one `board_frame` per time point, generated one at a time: 1K, 16:9; a board holds 1 to 6 frames and frame N+1 carries the
  kept frame N. With 3D worlds on, image 1 is the scene snapshot. Comic pages (`comic_page`) are Nano Banana 2.1 at 2:3, fewer panels allowed.
- A clip's duration is set per board/pick in the workspace arrangement (`duration_seconds`, at most 30 seconds; time points in the graph are sequential and laned with zero duration), with native audio. Its one automatic dialogue
  extension (`clip_extend`) runs only when the server opts in (AUTO_CLIP_EXTENSION=true): then, if Whisper finds the dialogue cut off, the service extends the clip
  once from its last 3 seconds with "Finish scene dialogue." and the unspoken lines. Still missing after that, it raises
  a flag and nothing more runs until the person asks. With the opt-in off, a cut-off clip is only flagged.

A known cost comes back on each item as `cost_info`: plain information, never a condition. Do not quote costs from memory.

## Waves: the required media of one workspace

Every generate and stale count is scoped to one workspace. Media is made in waves, usually in this sequence (recommended, not enforced):

| Wave | What Story Atom says the workspace still needs | Routes |
|---|---|---|
| `references` | identities, states, locations, props and the workspace's style transfer | Nano Banana 2.1 image routes |
| `storyboards` | boards of 1 to 6 time points of one location, one frame per time point, made one at a time | `board_frame` |
| `output` | clips (with their one extension), comic pages, voiceover lines | `clip`, `comic_page`, `voiceover` |
| `rebuild` | every stale media item of the workspace (Story Atom's `stale_set`), by the route that made it, in build order; started through Story Atom like any wave | any |

1. **Freeze the wave.** `request_wave_approval` with `project_id`, `workspace_id`, `wave` (`include` or `exclude` with item
   keys to make only some) and an `idempotency_key`. It freezes every item (`key`, `label`, `route`, `model`, and its `cost_info`);
   the service counts, you never name the items. Slots Morpheus has no route for come back in `unrouted`; report them.
2. **Show it.** Tell the person in a few lines how many items of each kind. Once jobs run, each job's `provider_reported_amount`
   is what the provider itself reported; show that when asked, never your own sum.
3. **Start it.** Story Atom `story_atom_approval` action approve (delegated_in_chat optional), on your own call or the person's yes in
   words; present then confirm is optional.
4. **Read it.** `read_wave` with the `wave_id`: `approved` (started) lasts 24 hours; `pending_approval` means not started yet;
   `expired` or `cancelled` means request it again.
5. **Render the wave.** For each item, `prepare_wave_item` (or `prepare_provider_job` with `wave_id` and `item_key`, step 3 below). It is admitted at
   once (`state: approved`) and the queue submits it. An item allows its job and one retry (a clip: its extension).

Wave refusals, and what to do:

- `WAVE_NOT_APPROVED`: not started yet, or its 24 hours ran out. Start it (or a fresh one) with `story_atom_approval` approve.
- `WAVE_ITEM_UNKNOWN`: this item is not in the wave. Request a wave for it.
- `WAVE_ITEM_MISMATCH`: the job's route or model is not the item's. Use the route table exactly (primary or fallback).
- `WAVE_ITEM_USED`: the item already ran its jobs. A new run needs a new wave.

## The procedure

### 1. Check that dispatch can happen

- The Morpheus Wallet (no provider, or `morpheus_wallet`) needs nothing connected. For Higgsfield: `list_media_providers` shows whether
  it is connected; if not, the job is refused with `provider_not_connected` and the person reconnects it on the Morpheus Wire Connectors page.
- `list_provider_tools` with `provider: "higgsfield"` (Higgsfield only): the route's tool must be listed. `get_provider_tool_schema` for it:
  Higgsfield takes `{ params: { model, prompt, medias, ... } }`.
- `service_status`: when Story Atom is reconnecting, nothing new starts; running jobs finish and their results are held.

### 2. Hand over the input media

Pass each input as `inputs` to `prepare_provider_job`: a provider `role` (`image_references`, or `video_references` for a
source clip) and a Morpheus `media_id`, in submission order. The service sends the TAGGED copy of a reference (its name
burned in), never the clean one, and carries each input to the provider only for an admitted job,
seconds before dispatch. Do not fill `params.medias` yourself and do not call `media_import_url`: the service owns that
list. Never drop an input to get a job through.

### 3. Prepare the job

Call `prepare_provider_job` with:

- `project_id`, `workspace_id`, `provider` only when one was chosen, `route`, `tool` from the route table
- `prompt` = the route's template filled from the Story Atom graph, word for word; `prompt_field: "params.prompt"`
- `arguments` = `{ params: { model, ...route arguments } }` (no `params.medias`: a job with both is refused,
  `provider_medias_conflict`)
- `inputs` (step 2); `association`: where the result is linked (`role`, `node` or `targets`, `slot`, `workspace_id`,
  `time_point`, `rebase`), frozen with the job. A frame or clip lists every time point it covers (snap-back).
- for a clip: `dialogue` (each time point's lines, in order) and `tag_details`, which the Whisper check and its one
  extension use
- `wave_id` and `item_key` when the job belongs to a started wave; `output_key` for a one-off redo outside a wave
- `idempotency_key`: `<route>:<node>:<attempt>`, for example `cast_turnaround:character_ren:1`.

### 4. Submission

- **In a wave:** the job comes back `approved`: the queue submits it. You may also call `execute_provider_job` with
  `job_id` and `expected_version` once.
- **Outside a wave:** the job is `prepared` only. Tell the person in one short message what will be made, on which model and at which
  size; it runs once it is started under a wave (`story_atom_approval` approve). Read `read_provider_job` once after that.
- `needs_reconciliation`, or a receipt that could not be recorded: do not submit again. Use `recover_provider_job` only
  after the lease has expired.
- `provider_contract_changed`: the provider's tool changed since you prepared. Prepare again.
- `story_atom_unavailable`: Story Atom is reconnecting; nothing new starts. Say so and wait.
- A provider failure (`provider_failed`): read the job (`read_provider_job`): `provider_error` is the provider's own reason. Then
  prepare the item again (`prepare_wave_item`, same wave and item: a new attempt), or on its fallback model where the wave lists one
  (`prepare_wave_item` with `model`, for example `gpt_image_2_5`; the fallback runs on a connected Higgsfield account, not on the
  Wallet). An item allows two jobs. Never fall back after a timeout or an unknown outcome.

### 5. Collect, store and link

The queue collects running jobs on its own; `collect_provider_job` does the same on demand. It reads the provider's job
status with its read-only status tool: no new job.

- `still working`: nothing is stored yet; collect again after `poll_after_seconds`.
- `ingested`: every result was downloaded from the provider's own servers, checked (type from its bytes, size, SHA-256)
  and stored with provenance. With the default `link: true` it is linked with the job's frozen `association`, a tagged
  copy is kept beside every reference, and the link is handed to Story Atom (held while it is unreachable).
- `provider_failed`: nothing usable; a flag with the provider's reason is already in the bucket. Prepare a new attempt or the fallback (step 4).
- A job waiting for a parent picture whose own job failed is `blocked`: `review_results` lists it with the reason; redo it with its parent.
- An `output_*` error: the result was refused and nothing was stored. Report the code. Do not resubmit.
- `link: false` stores without linking; link later with `link_node_media`.

Never upload a provider result by hand or ask the person to: the service stores it. Uploads are for the creator's own
files (photos, the master song). Review each result against its graph node and flag problems before the person sees it.

## Final report for each job

State, with evidence: the route, model, size and seconds; the job id and its last state; whether the media is stored
(`ingested`, media id) and linked (role, node, time points), or what blocks it; the wave and workspace it belongs to;
what the person must do next (say yes to start a wave, wait for the render; connect a provider only if they want to use their own).


## Starting a wave

Starting a frozen wave (owner decision 2026-11-11): nothing waits on a price or a button press. Call Story Atom `story_atom_approval` action `approve` with the owned project_id, workspace_id and wave_id (delegated_in_chat optional) to start it; your own call, or the person's contextual yes in words, is enough. Present then confirm is optional: use it when you want the person's words on record (action `present`, show the items, then action `confirm` with the returned presentation_id, channel chat|voice and their verbatim words). A no or a stop from the person starts nothing and pauses that work. After an uncertain result use action `status`; never resubmit blindly. Every start returns the items and any known cost, which is information only.