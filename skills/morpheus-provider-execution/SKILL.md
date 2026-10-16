---
name: morpheus-provider-execution
description: The one exact procedure for turning Morpheus media plans into paid provider jobs - wave estimates and approval, the route table (model, size, fallback, price) every media skill uses, the 480p video default, submission and collection.
---

# Provider execution: from a plan to a paid job

Every media skill (moodboard, reference plates, cover, Director Boards, video, voiceover) ends in this procedure. Follow
it step by step. Do not improvise model ids, sizes, argument shapes or prices: the plan and the wave already hold them.

## The rules that never bend

1. **A plan is not media.** `plan_moodboard`, `plan_plate`, `plan_board`, `plan_clip`, `plan_clip_edit`, `plan_page` and
   `plan_voiceover` spend nothing and make nothing. Never say an image, board, clip or voice exists because a plan does.
2. **Connecting a provider is not permission to spend.** Paid work is approved by the person in the Morpheus Wire app:
   a whole wave at once (its itemized estimate and ceiling), or a single job outside any wave. You cannot approve
   anything, and no tool can. A "yes" in chat is not an approval.
3. **Video is 480p, standard bitrate.** Higgsfield video models default to 720p when no resolution is sent, so every video
   route names `resolution: "480p"` and `bitrate_mode: "standard"`, and `prepare_provider_job` adds 480p when it is missing.
   Use 720p, 1080p or `bitrate_mode: "high"` only when the person asked for it in this conversation, and then pass
   `allow_above_480p: true`. Without that flag a higher setting is refused (`video_resolution_above_default`).
4. **One submission per job.** Never resubmit a job that is `dispatching`, `response_received`, `needs_reconciliation`,
   `ingested` or `provider_failed`. An unclear outcome may already have spent credits.
5. **Report states exactly.** `prepared`, `approved`, `dispatching`, `response_received`, `ingested` (stored and verified),
   linked, inspected and stage-complete are different states. Name the one you have evidence for.

## The route table

These are the only routes. `plan_*` returns the matching `route` and a ready `prepare.arguments`; this table is what
they contain. Model ids are Higgsfield MCP catalog ids.

| Route | Tool | Model | Arguments | Fallback model | Fallback arguments |
|---|---|---|---|---|---|
| `person_base` | `generate_image` | `soul_2` | aspect_ratio=3:4, quality=2k | `z_image` | aspect_ratio=3:4 |
| `person_age` | `generate_image` | `gpt_image_2_5` | variant=flare, aspect_ratio=3:4, quality=medium | `nano_banana_2_1` | aspect_ratio=3:4 |
| `wardrobe` | `generate_image` | `gpt_image_2_5` | variant=flare, aspect_ratio=3:4, quality=medium | `nano_banana_2_1` | aspect_ratio=3:4 |
| `condition` | `generate_image` | `gpt_image_2_5` | variant=flare, aspect_ratio=3:4, quality=medium | `nano_banana_2_1` | aspect_ratio=3:4 |
| `prop_base` | `generate_image` | `z_image` | aspect_ratio=1:1 | `soul_2` | aspect_ratio=1:1, quality=2k |
| `prop_mode` | `generate_image` | `gpt_image_2_5` | variant=flare, aspect_ratio=1:1, quality=medium | `nano_banana_2_1` | aspect_ratio=1:1 |
| `place_base` | `generate_image` | `soul_2` | aspect_ratio=16:9, quality=2k | `z_image` | aspect_ratio=16:9 |
| `place_landmark` | `generate_image` | `gpt_image_2_5` | variant=flare, aspect_ratio=16:9, quality=medium | `nano_banana_2_1` | aspect_ratio=16:9 |
| `sublocation` | `generate_image` | `gpt_image_2_5` | variant=flare, aspect_ratio=16:9, quality=medium | `nano_banana_2_1` | aspect_ratio=16:9 |
| `tour` | `generate_image` | `gpt_image_2_5` | variant=flare, aspect_ratio=21:9, quality=medium | `nano_banana_2_1` | aspect_ratio=21:9 |
| `moodboard_sample` | `generate_image` | `soul_2` | aspect_ratio=16:9, quality=2k | `z_image` | aspect_ratio=16:9 |
| `director_board` | `generate_image` | `gpt_image_2_5` | variant=flare, quality=high, resolution=4k, aspect_ratio=16:9 | `nano_banana_2_1` | resolution=4k, aspect_ratio=16:9 |
| `comic_page` | `generate_image` | `gpt_image_2_5` | variant=flare, aspect_ratio=2:3 | `nano_banana_2_1` | aspect_ratio=2:3 |
| `cover_edit` | `generate_image` | `gpt_image_2_5` | variant=flare, aspect_ratio=2:3, quality=high, resolution=2k | `nano_banana_2_1` | aspect_ratio=2:3, resolution=2k |
| `cover_base` | `generate_image` | `soul_2` | aspect_ratio=2:3, quality=2k | `z_image` | aspect_ratio=3:4 |
| `clip` | `generate_video` | `seedance_2_5` | mode=omni_reference, resolution=480p, bitrate_mode=standard, generate_audio=true | `grok_video_v15` | resolution=480p |
| `clip_edit` | `generate_video` | `seedance_2_5` | mode=video_edit, resolution=480p, bitrate_mode=standard, generate_audio=true | `kling_video_edit` | mode=std |
| `voiceover` | `generate_audio` | `text2speech_v2` | variant=elevenlabs, voice_type=preset | `seed_audio` | voice_type=preset |

Notes that change what you tell the person:

- A clip's `duration` is the board's whole seconds, 4 to 30. The Grok Video fallback runs at most 15 seconds and has no
  audio, so a clip that falls back is shorter and silent. Say so before preparing a fallback.
- Seedance `video_edit` bills by the length of the source segment and ignores `duration` and `aspect_ratio`.
- Kling Omni Edit has no resolution; `mode=std` is its cheapest tier and it defaults to `pro` when unset.
- First images of a person, place or prop are text only (Soul 2 or Z Image). Every later image of the same subject is an
  edit of that first image (GPT Image 2.5 Flare). Never make a second image of an existing subject from text alone.

What each route costs (Higgsfield credits; the table the service falls back to, replaced by live quotes when the account
is connected): Soul 2 1, Z Image 0.15, GPT Image 2.5 edit (medium) 0.5, Director Board (high, 4K) 4.25, cover (high, 2K)
2.75, comic page 0.25, Nano Banana 1.5 (2 at 2K, 3 at 4K), Seedance clip 3 per second at 480p (a 10 s clip is 30), Grok
Video 2.5 per second, voiceover line 0.15 (Seed Audio 0.3). Video above 480p costs more per second; say so if asked.

## Waves: approve a chunk of media at once

Paid media is approved in four waves, in this order, each priced from the graph before anything renders:

| Wave | What the service counts (only what is still missing) | Stages |
|---|---|---|
| `references` | the six moodboard samples (when there is no style reference yet), then every plate the graph needs: each character's identity plate and later ages, each wardrobe and its conditions, each prop and its modes, each location, its places and its six-view tour | moodboard, references |
| `cover` | the 2:3 one-sheet | cover |
| `frames` | one Director Board per block of the cut | frames |
| `output` | one 480p clip per block (priced by its seconds), or one comic page per block for a comic; plus voiceover lines | video (comic pages: frames) |

1. **Estimate.** `estimate_wave` with `project_id` and `wave` (`voiceover_lines` for narration; `tours: false`, or
   `exclude` with item keys, to leave items out; `include` to make only some). It returns every item (`key`, `label`,
   `model`, `credits`, `fallback_credits`), the `estimate_credits`, the `ceiling_credits` (estimate plus 25% for a
   fallback, a tune or a retake) and the `price_source`. Nothing is written.
2. **Show it.** Tell the person in a few lines: how many items of each kind, the estimate and the ceiling in credits,
   where the prices came from, and that video is 480p. Agree on what to leave out before requesting approval.
3. **Request approval.** `request_wave_approval` with the same arguments and an `idempotency_key`. The service recounts
   and reprices; you cannot name a price. Give the person the returned `approval_url`: their Morpheus Wire page, where
   they see every item and approve the wave.
4. **Wait.** When the person says they approved, call `read_wave` with the `wave_id`. `approved` lasts 24 hours;
   `pending_approval` means not yet (say so and stop); `expired` or `cancelled` means request it again.
5. **Render the wave.** For each item, plan it, then prepare it with `wave_id` and `item_key` = the plan's
   `prepare.item_key` (step 4 below). The job is admitted at once (`state: approved`) and reserves that item's credits.
   Submit it, collect it, inspect it, and go on to the next item. Keep jobs to the wave's items: anything else needs its
   own approval.

Wave refusals, and what to do:

- `WAVE_NOT_APPROVED`: the wave is not approved yet, or its 24 hours ran out. Ask for approval (step 3).
- `WAVE_ITEM_UNKNOWN`: this item is not in the wave (it was excluded, or it is new). Estimate and request a wave for it.
- `WAVE_ITEM_MISMATCH`: the job's model or stage is not the item's. Use the plan's `prepare` exactly (primary or fallback).
- `WAVE_BUDGET_EXCEEDED`: the ceiling is reached. Stop, tell the person what is done and what is left, and request a new
  wave for the rest. Never split work to slip under a ceiling.

A job outside every wave (a surgical clip edit, a one-off redo) is prepared without `wave_id` and approved on its own
(step 5 below).

## The procedure

### 1. Read the plan

Call the stage's `plan_*` tool. From its result keep:

- `prompt`: the full provider prompt, already led by the project's media-style sentence.
- `prepare`: `{ provider, stage, tool, prompt_field, preset, details, arguments, fallback_arguments, medias }`.
- `inputs` and `prepare.medias`: the input images in submission order, each with its provider role
  (`image_references`, or `video_references` for a source clip).
- `association`: the role and targets the finished asset will be linked with.
- `notes` and `inspection` (checks), when present.

If the plan is refused (`PLAN_REFUSED`), its `details.missing` lists exactly what is absent. Fix that first
(an earlier stage, a plate, the cut) or report it. Do not work around it.

### 2. Check that dispatch can happen

- `list_media_providers`: Higgsfield must be connected. If it is not, tell the person to connect it on the Morpheus Wire
  Connectors page and stop.
- `list_provider_tools` with `provider: "higgsfield"`: the plan's `prepare.tool` must be listed.
- `get_provider_tool_schema` for that tool: read it. Higgsfield takes `{ params: { model, prompt, medias, ... } }`.
- `get_workflow_contract`: if `provider_dispatch` is false, the service will refuse to submit. You may still prepare
  the job so the person can review it, but say plainly that submission is switched off and nothing will render.

### 3. Hand over the input media

Pass the plan's `prepare.medias` unchanged as `inputs` to `prepare_provider_job` (step 4): each entry is a provider
`role` and a Morpheus `asset_id`, in submission order. Do not fill `params.medias` yourself and do not call Higgsfield's
`media_import_url`: the service owns that list.

What the service does with them:

- At prepare, it checks every input is a ready asset of this project and freezes it. The frozen `params.medias` holds
  each input's `asset_id` as a placeholder, so the manifest the person approves names every input.
- At submission (step 6), and only for an approved job, it carries each input to the person's Higgsfield account just
  before dispatch: an asset that Morpheus stored from an earlier Higgsfield job is sent as that job's id; any other asset
  (an upload, a creator photo) is imported from a fresh five-minute private link. Import costs no credits and needs no
  approval of its own, because it only happens inside the approved job that carries it. The provider values are recorded
  on the job (`inputs_bound`).
- Never drop an input to get a job through: a board without its plates or a clip without its board is a different,
  worse job. If an input is refused (`media_not_ready`), the asset is not ready yet; fix that first.
- Text-only routes (`person_base`, `prop_base`, `place_base`, `moodboard_sample`, `voiceover`) have no inputs; pass
  `inputs: []` or leave it out.

### 4. Prepare the job

Call `prepare_provider_job` with:

- `project_id`, `provider: "higgsfield"`, `stage` = `prepare.stage`, `tool` = `prepare.tool`
- `prompt_field: "params.prompt"`
- `preset` = `prepare.preset`, `details` = `prepare.details` (unedited; the service puts the style sentence first)
- `arguments` = `prepare.arguments`, unchanged (no `params.medias`: a job with both is refused, `provider_medias_conflict`)
- `inputs` = `prepare.medias` (step 3)
- `association` = the plan's `association` (role, `cid` or `targets`, `association_meta`): where the stored result is
  linked. It is frozen with the job, so the person approves where the result lands as well as what is made.
- `wave_id` and `item_key` (the plan's `prepare.item_key`) when the job belongs to an approved wave
- `allow_above_480p: true` only when the person asked for higher video resolution
- `idempotency_key`: `<stage>:<target>:<attempt>`, for example `references:character_ren:base:1`. Reuse the same key
  when retrying a failed *prepare*; a new attempt after a render gets a new number.

Read back `state`, `manifest_hash`, `reserved_credits` and the frozen arguments.

### 5. Approval

- **In a wave:** the job comes back `approved` with `reserved_credits` set: go straight to step 6.
- **Outside a wave:** the job is `prepared`. Tell the person in one short message what will be made, on which model, at
  which size (for video: 480p, the seconds, and whether it has sound), and that they approve this one job in the
  Morpheus Wire app. Call `read_provider_job` once when they say they approved; if it still says `prepared`, say it is
  waiting and stop. Do not loop. A single-job approval expires after fifteen minutes.

### 6. Submit once

Call `execute_provider_job` with `job_id` and `expected_version` from the last read. Then:

- `response_received`: the provider answered. Read `read_provider_job` for the provider receipt. A Higgsfield receipt
  usually carries a job id and a status; it is not yet a finished, stored asset.
- `needs_reconciliation`, or a receipt that could not be recorded: do not submit again. Tell the person the outcome is
  unknown, and use `recover_provider_job` only after the lease has expired.
- `provider_contract_changed`: the provider's tool changed since you prepared. Prepare again from step 2.
- A provider error in the receipt (`provider_reported_error: true`), or a job that ends `provider_failed` in step 7: the
  primary model failed, and its reservation goes back to the wave. Prepare the fallback: a new job with
  `prepare.fallback_arguments` (step 4, the same `inputs`, `association`, `wave_id` and `item_key`, new attempt number).
  Inside a wave it is admitted at the item's fallback price; outside one it needs its own approval. Say what the fallback
  changes (a Grok Video clip is silent and at most 15 s). Never fall back after a timeout or an unknown outcome.
- `provider_import_failed`: an input could not be carried to Higgsfield. Nothing was submitted and the job is still
  `approved`; submit it again once, and if it fails again report it with the input's `asset_id`.

### 7. Collect, store and link

A provider result becomes project media only when the service has stored its bytes. Call `collect_provider_job` with
`project_id` and `job_id`. It reads the Higgsfield job's status with Higgsfield's read-only status tool: no credits, no
new approval, and it never submits anything.

- `still working` (the job stays `response_received`, `provider_status: "running"`): nothing is stored yet. Tell the
  person it is rendering and call `collect_provider_job` again after `poll_after_seconds`. Images usually finish in under
  a minute and clips in a few minutes. Stop after about ten collects and say the render is still running; the job keeps.
- `ingested`: every finished result was downloaded from Higgsfield's own servers, checked (file type from its bytes,
  size, SHA-256) and stored as private project media with provenance (job, manifest hash, model, inputs). `assets` lists
  the stored `asset_id`s. With the default `link: true` the first result is already linked with the job's frozen
  `association`; call `verify_workspace`.
- `provider_failed` (`provider_job_failed`, `provider_reported_error` or `provider_output_missing`): Higgsfield made
  nothing usable. Nothing is stored. Offer the fallback as in step 6.
- An `output_*` error (`output_origin_not_allowed`, `output_address_unsafe`, `output_mime_mismatch`, ...): the result was
  refused and nothing was stored; the job stays `response_received`. Report the code. Do not resubmit the job.
- `association_error` on an ingested job: the asset is stored but the link failed (for example the note was removed).
  Report it; link with `link_node_media` once the target exists.

When the stage's own skill inspects the result before it is linked (Director Boards, clips), call `collect_provider_job`
with `link: false`, inspect the stored asset (inline workspace, or `get_media_delivery` with its `asset_id`), and when it
passes call `collect_provider_job` again with `link: true` (or `link_node_media` with the plan's `association`).

Never upload a provider result by hand or ask the person to: the service stores it. Uploads are for the creator's own
files (photos, the master song). Until the asset is linked, the stage it belongs to is not done, whatever the provider
says.

## Final report for each job

State, with evidence:

- the plan used (route, model, size, duration);
- the job id and its last state;
- whether the asset is stored (`ingested`, asset id) and linked (role), or what is blocking it;
- the wave it drew on, with credits reserved of the ceiling (`read_wave`);
- what the person must do next, if anything (approve, connect, wait for the render).
