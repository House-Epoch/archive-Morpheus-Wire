# Morpheus Base Reference Plates

## Purpose
Establish the first approved visual identity for a character/person, location, or prop that has no approved canonical base asset. This skill is the authority for **initial identity references**, not wardrobe, condition, age, time-of-day, or other derived visual-state edits.

## Activation
Activate after intent is known and the requested scope has a verified Story Atom/Vault graph. Use this skill when a required subject has no approved base. If the creator supplies a usable existing image, offer to establish that as the approved base rather than generating a replacement.

## Procedure
1. Read the active project, requested story scope, relevant node and its dependencies/relationships. Retrieve the project visual/media style from the authoritative project graph or its approved style node, including medium (live action, animation, etc.), art direction, textures, camera/lighting vocabulary, and consistency constraints. If style is not established and materially affects the output, clarify it before generation.
2. Inventory existing media associations and uploaded assets, including provenance and approval. Do not mistake the absence of a graph link for proof the creator has no image. Ask whether the creator wants to provide or use an existing reference.
3. For each missing character, location, or prop, synthesize a natural, subject-specific visual prompt from the **full relevant graph context**, canonical features, environment and visual style. Optimize clarity and appearance; avoid ungrounded rigid stock templates. Keep subject identity separate from transient states. For a person, establish recognizable anatomy/face/hair/permanent markings; for a place, defining layout/materials/landmarks; for a prop, shape/material/scale/recognizable details.
4. Select the available model route appropriate to base generation (current planner: Soul 2 for characters and locations, Z Image for props, with documented fallback routes). Inspect the actual provider catalog and constraints; do not invent or force an unavailable model.
5. Explain the intended reference and provider cost before any spending, using the approved job/budget authorization path. Prepare and execute only authorized media requests. No media should be generated merely by reading this skill.
6. Inspect the actual resulting image(s) with the creator. Ask for approval or targeted correction. Only approved results become canonical base media associated with the corresponding graph node. Record origin, provider/model, prompt, style source, revisions and linked asset ID.
7. Run workspace verification and report any missing links or unapproved assets. If correcting the base, mark dependent state plates, boards and videos stale; preserve history and regenerate only affected outputs after authorization.

## Invariants
- An approved base is the reference authority for later state edits, never an independently regenerated substitute.
- The story graph owns character/location/prop facts and project style; approved base media owns their realized visual identity.
- No unrelated external image searches or silent stand-ins for creator-provided media.
- If source, tools, style, or permissions are missing, explain the blocker rather than manufacture completion.

## Required finalization: tag before downstream use
After the creator approves a base/state reference for any character, location or prop, invoke `skills/morpheus_reference_identity_tagging/SKILL.md` and its deterministic raster step. This is mandatory for creator-uploaded and provider-generated source images alike. Keep the original approved image as authority; create, verify, and persist a separate subject-name-tagged derivative with graph cid and source revision. Only a verified tagged derivative is eligible as a Director Board/video ingredient. If image processing or persistence fails, the reference remains approved but **not ingredient-ready**. Do not bypass the tag or regenerate an unrelated substitute.
