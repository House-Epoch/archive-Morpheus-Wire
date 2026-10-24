// Skill: create-cover. The chat's Tier-2 how-to for the cover (the look, genre and tone, the main characters, props and places).
// The writes and the reads live in studio/chat-tools/create-cover.mjs and fill-fields.mjs; this file is text only (no I/O, no imports).

/** The interview, in order. Under 5000 characters in all: the cover plan's first call can return them. */
export const COVER_STEPS = [
  'How to put the cover on a story:',
  '1. Open with the cover: "Let\'s put a cover on it." Then say in one or two lines what the story is about and its feel.',
  '2. Ask for the look first: rendering, palette, light and era. Offer 2 or 3 concrete options. When the person is unsure, offer example pictures (fill_fields explore).',
  '3. Ask the genre and the overall tone, one question.',
  '4. Ask about the main characters one at a time, with the character checklist of fill-media-fields (age, look, outfit, marks). If the person gives a picture, that is the identity reference: ask nothing more about identity.',
  '5. Ask which props and places should be on the cover.',
  '6. Write each answer as soon as the person confirms it (fill_fields write). While the graph builds, hold it instead (cover hold).',
  '7. Draft the cover prompt from the answers and show it in plain words. On a yes, make the picture with generate_image; the person presses Approve. When they like it, cover set with its media_id.',
  '8. Done when: cover approved, style line and style reference set, main cast described. Then move on to the cast looks.',
  'During a build: ask the same questions from the script, hold every answer, ask one targeted question when progress shows a new name, never write, never start another build. When the build is done: cover match first, ask about any ambiguous name, then continue.',
  'Never say ids, levels, tool or field names. Background work stays silent.',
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
