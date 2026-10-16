# Morpheus Reference Identity Tagging

## Purpose
Apply a deterministic, readable identity label to image ingredients used for Director Boards and video generation. The label tells the downstream model **which graph character an image represents**, not what dialogue to invent. This is an automated image-processing operation, not generative media.

## Activation
Activate after a base or state reference has been approved, when preparing a labeled reference sheet or passing multiple cast images to a Director Board or video job. Tag character images individually **before** stitching sheets or composing provider image ingredients. For a changed state, reuse the same stable character name, not the costume or state title as the identity label. For an intentional disguise, retain the canonical graph character ID internally and use the creator-approved visible name or disguise alias on the image when appropriate.

## Steps
1. From the approved graph node, read `cid`, display name and any creator-approved alias. Obtain the approved **source image bytes** and record source `asset_id`/revision; never infer identity from appearance or arbitrary filenames.
2. Use the deterministic raster utility `scripts/tag-reference-image.py` where a Python/Pillow runtime is available, or an equivalent server image processor. The reference pixels outside the label area must remain unchanged. Do not ask an image-generation model to print a label.
3. Place a **solid black rectangular label at the top right** with a black frame, bold **white** text horizontally and vertically centered inside the box. Keep a consistent margin and high legibility at the final provider input resolution. Text must be a literal approved subject name; escape and normalize input so it cannot become a prompt or path instruction. Handle long names by sizing/line-wrapping rather than clipping.
4. Write a **new derived tagged asset**, keeping the untagged approved canonical plate unchanged. Save its provenance (`source_asset_id`, source revision, `cid`, display name, tag parameters, processor version, content hash). Do not silently overwrite canonical references.
5. Inspect the result: top-right placement, centered white lettering, legibility, correct identity and no unintended crop. Verify the tagged asset actually exists and is accessible before passing its ID as an ingredient.
6. Construct downstream prompts using exactly the same graph character names as the tags: e.g. `JULIE speaks: "..."`, `EVAN responds: "..."`. Bind delivery, tone, voice and action to the speaker's graph node and corresponding tagged reference. Labels are a disambiguation aid, **not a guarantee** of model speaker accuracy.
7. Reuse already tagged assets if source asset revision, label and renderer version match. Regenerate tagged derivatives only when these inputs change. Link tagged derivatives as presentation/ingredient assets, never as base or state identity authority.

## Limits
Do not stamp the style moodboard with cast identity labels; it uses its own STYLE REFERENCE marking. For environments or props, use canonical descriptive tags only when useful and requested. Provider input binding, graph linking and private media storage require the actual connected cloud tools; a standalone script by itself does not persist an asset into Morpheus.
