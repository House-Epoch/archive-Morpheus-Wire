---
name: morpheus-media-style
description: Settle a workspace's media style - ONE style reference picture the person confirms, stored as the STYLE REFERENCE every later image borrows its palette, light and texture from - and the style transfer of core references when a workspace's style differs from the core default.
---

# Media style (the style reference)

The media style fixes how a workspace renders before any reference, storyboard or clip is made. It is the FIRST media
step after the story and the workspace: STYLE REFERENCE, then the cover, then cast images.

## Who does what

- **Story Atom** keeps the truth: the L6 Media Style node (preset words and description), the workspace's `media_style`
  and `style_ref`, and the core default (the first pick). Write those through Story Atom's forms.
- **The style reference is free and native.** `generate_style_reference` makes ONE Z-Image picture from a description
  of the look; the person looks at it and confirms or asks for a change. No approval and no paid job is involved.
- **Morpheus Wire** stores the chosen images, links them to the workspace as its `style_ref`, keeps the tagged copy of
  each (a diagonal yellow band reading STYLE REFERENCE ONLY) for generation, and runs the paid style transfer of core
  references when the workspace's style differs from the core default.

## When

- After the graph is satisfied and the workspace is set. Then the cover, then cast images.
- Again when a new workspace picks a style that is not yet in the project's style library, or the person asks for a
  different look. A changed style marks style-dependent media stale in Story Atom; rebuild it through the `rebuild` wave.

## Run

1. Describe the look in plain words from the story (genre, tone, the creator's reference images).
2. Call `generate_style_reference` with `project_id`, `workspace_id`, `look` (and `context` if useful) and an
   `idempotency_key`. It makes ONE picture, free. Show it inline with its link. The diagonal STYLE REFERENCE ONLY band
   is stamped on the generation copy when the picture is linked.
3. If the person wants a change, call it again with `note`, `regenerate_of` (the previous media id) and a new
   `idempotency_key`. Nothing is paid.
4. When the person confirms, link it with `link_node_media`: `role: "style_ref"`, `node` = the workspace id,
   `workspace_id` = the same, and `slot: "style_reference"`. In the SDK, native media names use the `morpheus_` prefix.
5. Story Atom records the chosen L6 Media Style node. Use `story_atom_workspace` action `style` to set both the real
   `media_style` node id and the clean `style_ref` media id; the first pick becomes the core default. Read back the
   workspace and its media links before starting the next stage. The generated picture, the confirmed picture, the
   linked style reference and the configured workspace are separate states. The tagged STYLE REFERENCE ONLY copy feeds
   generation; show the person the clean copy.
6. If the person already has a picture of the look (a host file), `import_style_reference` stores it instead:
   `{project_id, workspace_id, file, selected_by_person: true, idempotency_key}`. Give `file` the picture's cloud-workspace
   path in a host that uploads files; never send a server-local path or invent a file URL. Inspect the receipt for
   `status: "ready"`, the clean `media_id` and `tagged_media_id`, then link it as in step 4. If the host exposes neither tool,
   report that concrete blocker; do not invent a media id or proceed without a stored and linked style reference.

## Style transfer

When a workspace's style differs from the core default, its references are style-transferred from the core references
(never regenerated from text): `request_wave_approval` with `wave: "references"` freezes the `style_transfer` slots Story Atom
asks for, priced on Nano Banana 2.1 (1.5 credits each). After approval, `prepare_style_transfer` prepares one job per core
reference (the reference as image 1, the workspace's style reference as image 2, a fixed edit prompt) under the wave;
a cast turnaround sheet (`turnaround: true`) is cut again at its known lines. Follow `morpheus_provider_execution` for
collecting. Each result is stored as that workspace's style variant of the reference; the core reference is
never replaced.

## How the style reference is used later

- References (identities, states, locations, props) carry the style line in their prompt and the style reference as an
  input where the route takes images.
- Storyboards take the style reference as the LAST input; it is the only place the style image is used there.
- Clips take the style reference as input 5, after the prop sheet; they lead with the director board.

## Never

- Never use the host's own image generation for the style reference; exploration pictures are for exploring only.
- Never run a paid job for the style reference, and never move on to the cover or cast images without the person's confirmation.
- Never call an exploration picture a reference: only promoted, linked images are references.
- Never link an unconfirmed image as the style reference.


## Saved-wave approval options

The person approves a frozen saved wave by explicit contextual chat/voice yes/no through Story Atom `story_atom_approval`. Call action `present` with owned project_id/workspace_id/wave_id; show or speak its exact canonical estimate/question, then WAIT for the person’s actual current answer. Call action `confirm` with the exact returned presentation_id, channel chat|voice, verbatim person_quote, and in_reply_to_presented_estimate:true only for that response. A preview, provider connection, blanket permission, silence, unrelated or ambiguous yes never approves. A no declines that presentation and starts nothing; the wave is not cancelled. After explicit reconsideration, freeze a fresh wave and present it; do not erase a prior decision. First decision wins; after uncertainty use action `status` with the same presentation, never retry approval or provider submission blindly. Evidence is authenticated-caller, agent-attested person text, not independently authenticated speech. Confirm only the frozen manifest; honor current person-requested scope and explicit pauses/stops. Single-job chat confirmation is unsupported; use a properly prepared saved wave where applicable. If the person told you in chat that you may approve on their behalf, you may call action `approve` with delegated_in_chat:true yourself for that frozen wave; nothing about the delegation is stored, and every approval returns the price and items. The person can withdraw this any time in chat; then go back to present and confirm.
