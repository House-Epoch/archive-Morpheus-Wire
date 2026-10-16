# Morpheus Reference Identity Tagging

## Purpose
Apply a deterministic, readable identity label to image ingredients used for Director Boards and video generation. The label tells the downstream model **which graph subject (character, place, or prop) an image represents**, not what dialogue to invent. This is an automated image-processing operation, not generative media.

## Activation
Activate after a base or state reference has been approved, when preparing a labeled reference sheet or passing multiple cast images to a Director Board or video job. Tag every approved character, location, and prop image individually **before** stitching sheets or composing provider image ingredients. For a changed state, reuse the same stable subject name, not the costume or state title as the identity label. For an intentional disguise, retain the canonical graph character ID internally and use the creator-approved visible name or disguise alias on the image when appropriate.

## Steps
1. From the approved graph node, read `cid`, subject kind (character, location, or prop), canonical display name and any creator-approved alias. Obtain the approved **source image bytes** and record source `asset_id`/revision; never infer identity from appearance or arbitrary filenames.
2. Use the deterministic raster utility `scripts/tag-reference-image.py` where a Python/Pillow runtime is available, or an equivalent server image processor. The reference pixels outside the label area must remain unchanged. Do not ask an image-generation model to print a label.
3. Place a **solid black rectangular label at the top right** with a black frame, bold **white** text horizontally and vertically centered inside the box. Keep a consistent margin and high legibility at the final provider input resolution. Text must be a literal approved subject name; escape and normalize input so it cannot become a prompt or path instruction. Handle long names by sizing/line-wrapping rather than clipping.
4. Write a **new derived tagged asset**, keeping the untagged approved canonical plate unchanged. Save its provenance (`source_asset_id`, source revision, `cid`, display name, tag parameters, processor version, content hash). Do not silently overwrite canonical references.
5. Inspect the result: top-right placement, centered white lettering, legibility, correct identity and no unintended crop. Verify the tagged asset actually exists and is accessible before passing its ID as an ingredient.
6. Construct downstream prompts using exactly the same graph character names as the tags: e.g. `JULIE speaks: "..."`, `EVAN responds: "..."`. Bind delivery, tone, voice and action to the speaker's graph node and corresponding tagged reference. Labels are a disambiguation aid, **not a guarantee** of model speaker accuracy.
7. Reuse already tagged assets if source asset revision, label and renderer version match. Regenerate tagged derivatives only when these inputs change. Link tagged derivatives as presentation/ingredient assets, never as base or state identity authority.

## Limits
Tag characters, locations and props by default; the names must match the graph. Do not stamp the style moodboard with a subject identity label; it uses its own STYLE REFERENCE marking. Provider input binding, graph linking and private media storage require the actual connected cloud tools; a standalone script by itself does not persist an asset into Morpheus.

## Mandatory completion gate
A reference-generation operation is **not ready for downstream production** merely because its untagged image has been approved. On approval of any base or state plate for a character, location or prop, trigger deterministic tagging as the final reference-output step. Verify a separate tagged derivative has actually been created, stored and associated with its source asset and graph cid. Only then mark the reference **ingredient-ready**. If tagging or persistence fails, keep the approved untagged reference, report a pending-label blocker, and prohibit its use in board/video ingredients; do not silently pass the raw asset. Re-tag changed sources idempotently. This requirement applies to supplied images approved as bases as well as newly generated images. 
