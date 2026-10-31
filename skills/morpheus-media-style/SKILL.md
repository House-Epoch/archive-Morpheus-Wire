---
name: morpheus-media-style
description: Settle a workspace's media style - the explored style trial the person picks, stored as the STYLE REFERENCE every later image borrows its palette, light and texture from - and the style transfer of core references when a workspace's style differs from the core default.
---

# Media style (the style trial)

The media style fixes how a workspace renders before any reference, storyboard or clip is made. It is the FIRST thing
confirmed after the graph, and it is chosen by looking, not by describing.

## Who does what

- **Story Atom** keeps the truth: the L6 Media Style node (preset words and description), the workspace's `media_style`
  and `style_ref`, and the core default (the first pick). Write those through Story Atom's forms.
- **The style trial is free and native.** Candidates are explored in the conversation with the host's own image
  abilities: 3–4 candidate styles, each rendered across the SAME four test scenes (a person doing an action, two people
  interacting, an interior, an exterior), so the person judges coverage, not one lucky image. No APPROVE widget and no
  Morpheus paid job is involved in the trial.
- **Morpheus Wire** stores the chosen images, links them to the workspace as its `style_ref`, keeps the tagged copy of
  each (a diagonal yellow band reading STYLE REFERENCE ONLY) for generation, and runs the paid style transfer of core
  references when the workspace's style differs from the core default.

## When

- After the graph is satisfied, before GATHER PROJECT COVER and GENERATE REFERENCES.
- Again when a new workspace picks a style that is not yet in the project's style library, or the person asks for a
  different look. A changed style marks style-dependent media stale in Story Atom; rebuild it through the `rebuild` wave.

## Run

1. Offer 3–4 candidate presets drawn from the story (genre, tone, the creator's reference images). Describe each in
   plain words the person can swap or mix.
2. Render each candidate across the four test scenes natively in the conversation. Show them side by side.
3. The person picks, swaps words or mixes, and reruns as often as they like. Nothing is paid.
4. When they pick, import only the chosen image with `import_style_reference`:
   `{project_id, workspace_id, file, selected_by_person: true, idempotency_key}`. In a host that supports file uploads,
   give `file` the chosen image's absolute cloud-workspace path; the host uploads it and sends a file object with
   `download_url` and `file_id`. Never send a server-local path or invent a file URL. Keep the idempotency key stable
   for a retry of this choice; changed image bytes require a new intentional choice/key.
5. Inspect the returned receipt: require `status: "ready"`, the clean `media_id`, and `tagged_media_id`. Import stores
   and verifies the image; it does not link it or update the workspace. Follow the returned `next_action` to
   `link_node_media`: `role: "style_ref"`, `node` = the workspace id, `workspace_id` = the same, and
   `slot: "style_reference"`. In the SDK, native media names use the `morpheus_` prefix.
6. Story Atom records the chosen L6 Media Style node. Use `story_atom_workspace` action `style` to set both the real
   `media_style` node id and the imported clean `style_ref` media id; the first pick becomes the core default.
   Read back the workspace and its media links before starting the next stage. The chosen image, ready stored media,
   linked style reference, and configured workspace are separate states. The tagged STYLE REFERENCE ONLY copy feeds
   generation; show the person the clean copy.
7. If the host does not expose `import_style_reference` or cannot upload the selected file, report that concrete
   blocker. Do not claim an inline upload UI exists, substitute a paid trial, invent a media id, or proceed without a
   stored and linked style reference.

## Style transfer

When a workspace's style differs from the core default, its references are style-transferred from the core references
(never regenerated from text): `request_wave_approval` with `wave: "references"` freezes the `style_transfer` slots Story Atom
asks for, priced on Nano Banana 2.1 (1.5 credits each). After APPROVE, `prepare_style_transfer` prepares one job per core
reference (the reference as image 1, the workspace's style reference as image 2, a fixed edit prompt) under the wave;
a cast turnaround sheet (`turnaround: true`) is cut again at its known lines. Follow `morpheus_provider_execution` for
collecting. Each result is stored as that workspace's style variant of the reference; the core reference is
never replaced.

## How the style reference is used later

- References (identities, states, locations, props) carry the style line in their prompt and the style reference as an
  input where the route takes images.
- Storyboards take the style reference as the LAST input; it is the only place the style image is used there.
- Clips never take the style reference; they follow the director board and the reference sheets.

## Never

- Never put the story's characters or places in the trial scenes.
- Never run a paid job for the trial, and never move on to references without the person's pick.
- Never call a trial image a reference: only promoted, linked images are references.
- Never link an unchosen image as the style reference.


## Saved-wave approval options

The person approves a frozen saved wave by default, with the existing APPROVE button or by explicit contextual chat/voice yes/no through Story Atom `story_atom_approval`. Call action `present` with owned project_id/workspace_id/wave_id; show or speak its exact canonical estimate/question, then WAIT for the person’s actual current answer. Call action `confirm` with the exact returned presentation_id, channel chat|voice, verbatim person_quote, and in_reply_to_presented_estimate:true only for that response. A preview, provider connection, blanket permission, silence, unrelated or ambiguous yes never approves. A no declines that presentation and starts nothing; the wave is not cancelled. After explicit reconsideration, freeze a fresh wave and present it; do not erase a prior decision. First decision wins; after uncertainty use action `status` with the same presentation, never retry approval or provider submission blindly. Evidence is authenticated-caller, agent-attested person text, not independently authenticated speech or widget proof. Confirm only the frozen manifest; honor current person-requested scope and explicit pauses/stops. Widget approval remains available; single-job chat confirmation is unsupported—use a properly prepared saved wave where applicable. If the person told you in chat that you may approve on their behalf, you may call action `approve` with delegated_in_chat:true yourself for that frozen wave; nothing about the delegation is stored, and every approval returns the price and items. The person can withdraw this any time in chat; then go back to present and confirm.
