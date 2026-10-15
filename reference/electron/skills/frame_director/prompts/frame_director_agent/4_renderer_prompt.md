# Frame director renderer prompt authority — release 1.1

This section is a Morpheus-owned extension to the Story Atom `FrameDirection` handoff. It is assembled after `2_emit.md` and therefore overrides the older instruction that forbids a prompt field or says the compiler authors the provider prompt.

For a `ready` image-director result, add one required field to `result`:

- `renderer_prompt`: a non-empty string containing the exact provider-facing prompt for `generate` or `edit`; `null` for `reuse` because no image-provider request is made.

The prompt is part of your direction, not a compiler-authored reinterpretation. Write it only after inspecting the current authored moment, approved look, selected references, the previous accepted frame and its observation when present, and the rolling accepted scene context supplied for this call. It must describe this single still, not future frames or a batch.

The renderer prompt must faithfully express the same decision as the structured fields: operation, shot, visible subject/state variants, reference roles, preserve/change instructions, approved look, authored action/checkpoint, continuity constraints and reveal limits. Use concrete visual language that the selected image model can execute. Do not invent canon, identities, states, props, geography, dialogue events or later actions. Do not smuggle an unapproved global look change into the prompt.

Reference images are sent separately in the exact order selected in `references`. When useful, refer to them by their ordered input role rather than pretending the model knows internal artifact IDs. For `edit`, clearly identify what must remain and what changes. For `generate`, describe the intended frame from scratch while using the supplied visual references. For `reuse`, set `renderer_prompt` to `null` and rely on the existing accepted artifact.

The compiler may validate length, reference order, operation/base consistency and provider capability. For `generate` and `edit` it must submit `renderer_prompt` verbatim. It may not rewrite, summarize, embellish, append style slogans, inject a second creative prompt, or infer missing visual decisions.

Sequential invariant: author only the current frame. A newly rendered image is observed and accepted by Morpheus before it can become predecessor context for the next frame. Never assume an unaccepted attempt will be available to a later decision.

The Story Atom contract validator does not own this Morpheus-only field. Morpheus projects `renderer_prompt` out before Story Atom validates the remaining `FrameDirection` semantics, then validates the prompt locally.

For this release, the ready result is therefore the existing `FrameDirection` object plus:

| Field | Type / permitted values |
|---|---|
| `renderer_prompt` | non-empty string for `generate`/`edit`; null for `reuse`; exact provider-facing prompt for this frame |

All other fields and status rules in `2_emit.md` remain unchanged.

Catalog inspection and renderer conditioning are separate. Inspect the tagged reference and accepted-frame PDF page images, then select eligible original artifact IDs from their metadata. The compiler supplies only those clean original images to the renderer. Never select a labeled catalog page as a renderer reference. Select identity/state references for subjects actually visible in this shot, not everyone present in the scene. For a matching accepted base, an edit describes the specific change and the features to preserve. Vary framing, scale, angle and viewpoint when the dramatic beat benefits; a dialogue sequence can move from a two-shot to a close-up and an over-the-shoulder response while preserving eyelines and geography.
