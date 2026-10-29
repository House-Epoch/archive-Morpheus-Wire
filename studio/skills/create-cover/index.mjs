// Skill: create-cover. The chat's Tier-2 how-to for the cover (the look, genre and tone, the main characters, props and places).
// The writes and the reads live in studio/chat-tools/create-cover.mjs and fill-fields.mjs; this file is text only (no I/O, no imports).

/** The interview, in order. Under 5000 characters in all: the cover plan's first call can return them. */
export const COVER_STEPS = [
  "1. Open with: \"Let's put a cover on it.\" Call cover plan. Follow the steps below in strict order — never skip ahead or start the next step until the current step is 100% locked.",
  '2. Step A — Style Reference Bootstrap (First Gate, 6-Image Style Sheet): If the person gives an image, ask if they want to reuse that styling; if so, analyze the image into a core aesthetic prompt (animation type & detail, or film camera/lens/lighting/color grading aesthetic) and practice replicating it first with fill_fields explore (node "the story look", candidate_style) on Z-Image, applying that aesthetic prompt to all images generated afterwards. If the prompt replication fails to get close enough to their sample(s), fall back to ChatGPT Image 2 (gpt-image-2) with the given sample(s) as input by calling fill_fields explore (node "the story look", candidate_style, use_sample_input: true). The Style reference card renders 6 images with Yes / No buttons. When the person clicks Yes (or says yes), call cover style_ref (with explore_ids: all six) to stitch all 6 images into a single 16:9 STYLE REFERENCE ONLY sheet and save style_line, genre, and tone. Do NOT move to characters until the Style Reference Sheet is locked.',
  '3. Step B — Main Characters\' Identities (One Character at a Time, 1 Single Standalone Image per Card): Go through each main character in main_cast one by one. For the current character: (a) if the person uploaded a photo for them, link it (media link, role icon) and confirm their age, outfit, and marks; (b) otherwise, confirm/propose their look, age, outfit, and marks (fill_fields write or cover hold while building) and immediately show 1 single standalone preview image with fill_fields explore (node: character name). Never generate a 4-panel character sheet during chat exploration — the card shows 1 single image titled with the character\'s name and Yes / No buttons (the 4-panel character reference sheet is only built later in the references wave after approval). First & fresh images come from Z-Image; when iterating on a prior image, pass explore_id so OpenAI gpt-image-2 edits from that image (or fresh: true if completely denied).',
  '4. Lock each character before moving on: when the person clicks Yes (or approves the single preview image), lock their identity picture onto their card with media link (name, explore_id, role icon) and save any updated details with fill_fields write. On a no, ask what should be different (age, build, hair, face, outfit), offer two concrete options (\"Do you picture them in their twenties, or older?\"), and re-sketch from the closest image (explore_id) or fresh: true. Never move to the next character or the cover until the current character has both their locked identity picture and details.',
  '5. While the graph is still building: save every stated detail with cover hold, and call cover progress on later turns to weave new character or place names into the conversation naturally.',
  '6. When the build finishes: call cover match first to write all held notes onto the story records. If match returns ask, ask the person to disambiguate before writing.',
  '7. Step C — Main Location Identity & Movie Cover Image: Confirm and lock the main cover location\'s look and single standalone identity picture (fill_fields write -> fill_fields explore -> media link, role icon). Then call cover sketch to generate portrait movie cover options with the project title written on the cover, drawn from the locked Style Sheet, main cast identity pictures, and main location. Show the movie cover options, iterate if requested, and when the person approves one, call cover set to lock the movie cover (which populates the project selection page).',
  '8. Step D — Remaining Cast & Location Identities (Hard Gate Before Final Output Movement): After the cover is set, walk through every remaining cast node and every remaining location node one by one (fill_fields write -> fill_fields explore (1 single image) -> media link, role icon) until 100% of cast and location nodes have a locked identity picture. Important props (recurring or plot-critical) get the same 1-image treatment; minor props are sliced by Morpheus Wire from the media style. You are FORBIDDEN from talking about final output movement (storyboard frames, camera motion, shots, or video) until ALL cast and location nodes have their identity locked.',
].join('\n');

/** What the cover still needs, in plain labels (the plan returns these while a build runs). */
export const COVER_NEEDS = [
  'style (look, palette, rendering)',
  'genre and tone',
  'the main characters\' looks',
  'notable props and places',
];

export const CREATE_COVER = {
  name: 'create-cover',
  description: 'Walks the person through the cover: the look, the genre and tone, the main characters and places, then sketches and sets the cover.',
  steps: COVER_STEPS,
  needs: COVER_NEEDS,
};
