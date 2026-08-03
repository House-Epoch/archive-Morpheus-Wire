{style_token_qualities} Prop reference render.
Subject: {prop.name} — {appearance}. Function: {function}.
Isolated on plain neutral background, three-quarter view, even lighting.

## state build (ONE grid for all states, img2img from the base render)
A prop's states are variations of a single object, so they render as one image
instead of one render per state — cheaper, and the states stay mutually
consistent because they are drawn in a single pass.
Render a single image laid out as a grid of {state_count} cells — different
views of this same prop, one cell per state, in the listed order. Every cell
shows the same object with consistent scale, material, and manufacture; only
the state differs.
States to showcase: {for each state} "{state.tag}": {description or appearance_delta}.
Clear separation between cells, no captions, labels, or readable text.
[if user_uploaded_base] Lead with the entity edit instruction: maintain the
pictured object's identity, replace background, surface, lighting, and camera
angle.
