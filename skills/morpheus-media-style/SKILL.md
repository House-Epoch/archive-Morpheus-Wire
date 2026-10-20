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
4. When they pick: the chosen images are uploaded to Morpheus Wire (the inline widget reserves and finalizes the upload)
   and linked with `link_node_media`: `role: "style_ref"`, `node` = the workspace id, `workspace_id` = the same, and a
   `slot` of `style_reference`. The service keeps the clean copy for the person and a STYLE REFERENCE ONLY tagged copy
   that generation receives, and hands the link to Story Atom.
5. Story Atom records the Media Style node and the workspace's `media_style` and `style_ref`; the first pick becomes the
   core default.

## Style transfer

When a workspace's style differs from the core default, its references are style-transferred from the core references
(never regenerated from text): `estimate_wave` with `wave: "references"` counts the `style_transfer` slots Story Atom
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
