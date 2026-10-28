// Skill: create-cover. The chat's Tier-2 how-to for the cover (the look, genre and tone, the main characters, props and places).
// The writes and the reads live in studio/chat-tools/create-cover.mjs and fill-fields.mjs; this file is text only (no I/O, no imports).

/** The interview, in order. Under 5000 characters in all: the cover plan's first call can return them. */
export const COVER_STEPS = [
  "1. Open with: \"Let's put a cover on it.\" Call cover plan. Follow the steps below in strict order — never skip ahead or start the next step until the current step is 100% locked.",
  '2. Step A — Style Reference Sheet (First Gate): Confirm or propose the visual style/medium (live-action 35mm, 2D/3D animation, illustration), lighting, color grading, genre, and tone. Show 6 style exploration images at once with fill_fields explore (node "the story look", candidate_style). If the person wants adjustments, iterate with fill_fields explore (passing explore_id of the closest image so gpt-image-2 edits it, or fresh: true if they completely rejected it). Once they pick one, lock the 6-cell Style Reference Sheet with cover style_ref and save style_line, genre, and tone. Do NOT move to characters until the Style Reference Sheet is locked.',
  '3. Step B — Main Characters\' Identities (One Character at a Time, Visual-First): Go through each main character in main_cast one by one. For the current character: (a) if the person uploaded a photo for them, link it (media link, role icon) and confirm their age, outfit, and marks; (b) otherwise, confirm/propose their look, age, outfit, and marks (fill_fields write or cover hold while building) and immediately show concept images with fill_fields explore (node: character name). First & fresh images come from Z-Image; when iterating on a prior image, pass explore_id so OpenAI gpt-image-2 edits from that image (or fresh: true if completely denied).',
  '4. Lock each character before moving on: keep iterating on the current character\'s image and details until the person approves one, then lock their identity picture onto their card with media link (name, explore_id, role icon) and save any updated details with fill_fields write. Never move to the next character or the cover until the current character has both their locked identity picture and details.',
  '5. While the graph is still building: save every stated detail with cover hold, and call cover progress on later turns to weave new character or place names into the conversation naturally.',
  '6. When the build finishes: call cover match first to write all held notes onto the story records. If match returns ask, ask the person to disambiguate before writing.',
  '7. Step C — Main Location Identity & Movie Cover Image: Confirm and lock the main cover location\'s look and identity picture (fill_fields write -> fill_fields explore -> media link, role icon). Then call cover sketch to generate portrait movie cover options with the project title written on the cover, drawn from the locked Style Sheet, main cast identity pictures, and main location. Show the movie cover options, iterate if requested, and when the person approves one, call cover set to lock the movie cover (which populates the project selection page).',
  '8. Step D — Remaining Cast & Location Identities (Hard Gate Before Final Output Movement): After the cover is set, walk through every remaining cast node and every remaining location node one by one (fill_fields write -> fill_fields explore -> media link, role icon) until 100% of cast and location nodes have a locked identity picture. You are FORBIDDEN from talking about final output movement (storyboard frames, camera motion, shots, or video) until ALL cast and location nodes have their identity locked.',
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
  description: 'Puts a movie cover (with the project title written on it) on a story and locks every cast and location identity before final output movement. Works through the cover tool and fill_fields.',
  steps: COVER_STEPS,
};
