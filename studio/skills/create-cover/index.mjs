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
  '7. Step C — Main Place & Cover Image: Once the Style Reference Sheet and every main character\'s identity picture + details are locked, confirm/lock the main cover location look (and optional concept image), then call cover sketch to generate portrait cover options from the locked Style Sheet, main cast identity pictures, and main place. Show the cover options, iterate if requested, and when the person approves one, call cover set to lock the cover.',
  '8. Done when: Style Reference Sheet is set, every main character\'s identity picture and details are locked, main place is set, and the cover is approved and set. Only then move on to remaining secondary gaps and Morpheus Wire production waves (references, storyboards, video).',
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
  description: 'Puts a cover on a story: the look, genre and tone, the main characters, props and places, then the approved cover picture. Works through the cover tool and fill_fields.',
  steps: COVER_STEPS,
};
