---
name: morpheus-moodboard
description: Make the project's STYLE REFERENCE moodboard (six Soul 2 samples of different scenes in the project's media style, plus the creator's own images) that every later image borrows its palette, light and texture from.
---

# Style moodboard

The moodboard fixes how the project's one media style renders before any person, place or prop is drawn. Every later
plate, board and clip carries it as a style-only reference, so get it right and get a clear yes.

## When

- After the story stage is complete: all six Story Atom levels are confirmed and the person approved the graph
  (`get_project_state` shows `story` completed and `moodboard` eligible).
- Before any reference plate. `plan_plate` refuses every edit plate until a current `style_guide` exists.
- Again only when the person asks for a different look: a redo replaces the style for everything made after it.

## Inputs to settle first

1. **The media style.** It is the root span's `media_style` note (`fields.style_id`), one of `new_digital_anime`,
   `live_retro_grain`, `chiaroscuro_live`, `chiaroscuro_3d`, `chiaroscuro_anime`, `black_ink_anime`, `live_soft_light`,
   `live_clear`, `claymation`, `2d_animation`, `western_comic`. If the person wants a different style, change that note
   first; the service leads every prompt with that style's sentence and its power words.
2. **The look** (`look`, up to 400 characters): mood, palette, camera, texture. Not lighting for a scene, not time of day:
   those belong to scenes. Example: `muted sea-glass palette, overcast softness, salt-worn textures, handheld 35mm intimacy`.
3. **The creator's images** (up to three), when they dropped any. Look at each one and describe its styling in one
   compact paragraph: medium, palette, contrast, light quality, texture, line or grain (`visual_style`, up to 1200
   characters). Describe how it looks, never what it depicts.

## Run

1. `plan_moodboard` with `project_id`, `look` and `visual_style`. It returns six samples, each a different kind of scene
   (a wide exterior, an interior, people, nature, night light, a close detail), chosen deterministically from the
   project. The scenes are not the story's: they show how the style renders across subjects.
2. Each sample is one job on the `moodboard_sample` route: `soul_2`, 16:9, quality 2k, text only (Z Image if it fails).
   Six samples are six jobs.
3. Tell the person what will be made before preparing: six 16:9 Soul 2 stills, one per scene kind, in their style.
4. **Budget first.** The six samples and the reference plates belong to the `references` wave. Before the first render, `estimate_wave` with `wave: "references"`, show the person the items and credits, `request_wave_approval`, and give them the `approval_url`. Once `read_wave` says `approved`, prepare each job with `wave_id` and the plan's `prepare.item_key`: it is admitted at once. See `morpheus_provider_execution` for the refusals.
5. Prepare and submit each sample through `morpheus_provider_execution` (`get_skill`). Samples are text only: no
   `inputs`, and no `association` (a sample is never linked on its own). Keep every sample's job id.
6. `collect_provider_job` for each sample until it is `ingested`: the service stores the verified still as private
   project media and returns its `asset_id`. Never upload a sample by hand or ask the person to. Samples that were
   stored are kept when another fails; only the failed sample is prepared again.

## The grid

The moodboard is one grid: the six samples, then up to three creator images, three columns, stamped diagonally edge to
edge with **STYLE REFERENCE** in bold black with a white outline, so no model mistakes it for content.

- The cloud service does not compose or stamp the grid yet. The person (or the inline workspace) composes it from the
  six stored samples (`get_media_delivery` with each `asset_id`) and their own images. The composed, stamped grid is
  the person's own file, not a provider result, so it is the one file of this stage that is uploaded.
- Do not link a single unstamped sample as the style guide on your own. If the person chooses to use one sample as the
  style reference, say that it is weaker than the grid and link the stored sample (its `asset_id`) only on their word.

## Link and confirm

1. The composed grid is uploaded with `reserve_media_upload` and `finalize_media_upload` (inline workspace only). The
   samples themselves are never uploaded: the service already stored them.
2. `link_node_media` with `role: "style_guide"`, the grid's asset id and `cid` = the root span (the span with
   `fields.root: true`).
3. `verify_workspace`, then show the grid in chat and ask one question: does this look like the piece?
4. On a yes: `complete_stage` with `stage: "moodboard"`, `approved_by_user: true`, the asset id as `evidence.asset_id` and
   `expected_stage_version` from `get_project_state`.
5. On feedback: update `look` (and the `media_style` note if the medium itself changes), plan again and remake only the
   samples whose scene kind the feedback touches, unless the person asks for all six.

## Never

- Never put the story's characters or places in the samples.
- Never move on to references without the person's yes on this grid.
- Never call a plan or a provider receipt a moodboard.
