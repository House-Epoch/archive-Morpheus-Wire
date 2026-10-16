---
name: morpheus-provider-execution
description: The one exact procedure for turning a Morpheus media plan into a paid provider job, with the route table (model, size, fallback) every media skill uses and the 480p video default.
---

# Provider execution: from a plan to a paid job

Every media skill (moodboard, reference plates, Director Boards, video, voiceover) ends in this procedure. Follow it
step by step. Do not improvise model ids, sizes or argument shapes: the plan already holds them.

## The rules that never bend

1. **A plan is not media.** `plan_moodboard`, `plan_plate`, `plan_board`, `plan_clip`, `plan_clip_edit`, `plan_page` and
   `plan_voiceover` spend nothing and make nothing. Never say an image, board, clip or voice exists because a plan does.
2. **Connecting a provider is not permission to spend.** Every paid job is frozen with `prepare_provider_job` and approved
   by the person, for that exact job, in the Morpheus Wire app. You cannot approve a job, and no tool can.
3. **Video is 480p, standard bitrate.** Higgsfield video models default to 720p when no resolution is sent, so every video
   route names `resolution: "480p"` and `bitrate_mode: "standard"`, and `prepare_provider_job` adds 480p when it is missing.
   Use 720p, 1080p or `bitrate_mode: "high"` only when the person asked for it in this conversation, and then pass
   `allow_above_480p: true`. Without that flag a higher setting is refused (`video_resolution_above_default`).
4. **One submission per job.** Never resubmit a job that is `dispatching`, `response_received` or `needs_reconciliation`.
   An unclear outcome may already have spent credits.
5. **Report states exactly.** `prepared`, `approved`, `dispatching`, `response_received`, persisted, linked, inspected and
   stage-complete are different states. Name the one you have evidence for.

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

### 3. Fill the input media

`params.medias` is a list of `{ role, value }`. `role` comes from `prepare.medias[i].role`, in the same order.
`value` must be a **Higgsfield** media id (from Higgsfield's `media_import_url`) or the Higgsfield `job_id` of the
generation that made that image. A Morpheus `asset_id` is not accepted there.

- When an input was itself generated through Higgsfield, use that generation's job id.
- When an input has no Higgsfield id, the job cannot carry it yet. Stop and report which input is missing on the
  provider side (by its `role` and `asset_id`). Never drop an input to get a job through: a board without its plates
  or a clip without its board is a different, worse job.
- Text-only routes (`person_base`, `prop_base`, `place_base`, `moodboard_sample`, `voiceover`) have no inputs.

### 4. Prepare the job

Call `prepare_provider_job` with:

- `project_id`, `provider: "higgsfield"`, `stage` = `prepare.stage`, `tool` = `prepare.tool`
- `prompt_field: "params.prompt"`
- `preset` = `prepare.preset`, `details` = `prepare.details` (unedited; the service puts the style sentence first)
- `arguments` = `prepare.arguments` with `params.medias` filled from step 3
- `allow_above_480p: true` only when the person asked for higher video resolution
- `idempotency_key`: `<stage>:<target>:<attempt>`, for example `references:character_ren:base:1`. Reuse the same key
  when retrying a failed *prepare*; a new attempt after a render gets a new number.

Read back `manifest_hash`, `state` (`prepared`) and the frozen arguments. Then tell the person, in one short message:
what will be made, on which model, at which size (for video: 480p, the duration in seconds and whether it has sound),
how many jobs, that the cost is not quoted by the service, and that they approve it in the Morpheus Wire app.

### 5. Wait for the person's approval

Approval happens in the person's signed-in Morpheus Wire session, not in chat. A "yes" in chat is not an approval
record. Call `read_provider_job` once when the person says they approved. If it still says `prepared`, tell them it is
waiting and stop. Do not loop on `read_provider_job`. Approvals expire after fifteen minutes; an expired job is prepared
again with a new idempotency key.

### 6. Submit once

Call `execute_provider_job` with `job_id` and `expected_version` from the last read. Then:

- `response_received`: the provider answered. Read `read_provider_job` for the provider receipt. A Higgsfield receipt
  usually carries a job id and a status; it is not yet a finished, stored asset.
- `needs_reconciliation`, or a receipt that could not be recorded: do not submit again. Tell the person the outcome is
  unknown, and use `recover_provider_job` only after the lease has expired.
- `provider_contract_changed`: the provider's tool changed since you prepared. Prepare again from step 2.
- A provider error in the receipt (`provider_reported_error: true`): the primary model failed. Offer the fallback:
  prepare a new job with `prepare.fallback_arguments` (step 4, new attempt number) and get a new approval. Never fall back
  after a timeout or an unknown outcome.

### 7. Persist and link

A provider result becomes project media only when its bytes are stored in Morpheus Wire. The service does not yet fetch
provider outputs itself. The person (or the inline workspace) saves the finished file with `reserve_media_upload` and
`finalize_media_upload`; those tools exist only inside the inline workspace. Then call `link_node_media` with the
plan's `association` (role, targets and `association_meta`), and `verify_workspace`.

Until the asset is linked, the stage it belongs to is not done, whatever the provider says.

## Final report for each job

State, with evidence:

- the plan used (route, model, size, duration);
- the job id and its last state;
- whether the asset is persisted and linked (asset id and role), or what is blocking it;
- what the person must do next, if anything (approve, connect, upload).
