// Skill: fill-media-fields. The chat's Tier-2 how-to. The check result returns FILL_STEPS as `steps`, so the chat reads it when a picture needs details.
// The field contract and the writes live in studio/chat-tools/fill-fields.mjs; this file is text only (no imports, no cycle).

/** Plain steps for the chat agent. Under 1200 characters: the check result returns it verbatim. */
export const FILL_STEPS = [
  'How to fill the details a picture needs:',
  '1. Start with check. Its tell says what is missing; say it in plain words.',
  '2. Ask about one missing item at a time. The checklist is a prompt, not a form.',
  '3. Offer 2 or 3 concrete options for it, drawn from the story where you can, plus "something else".',
  '4. When the person wants to see them, call explore with one option per entry (label and prompt). Show them as quick sketches, not final pictures.',
  '5. The person picks one or edits a word. Write only what they chose. Each age is its own entry ("8: ...; 30: ..."), even for one age.',
  '6. Call write once with the chosen details, then call receipt once for the note id.',
  '7. After receipt, repeat only its tell. Never restate the choices from memory. If it did not land, offer to write it again once.',
  '8. Call check again. When nothing is missing, say it is ready for its picture. With has_image true, ask only per-age and state items.',
  'If write says building, do not write again: the detail waits for the build. A look takes style_line, genre and tone.',
  'The images show on a card by themselves; never write links, image addresses or ids.',
  'Never say ids, levels or field names. Background work stays silent.',
].join('\n');

export const FILL_MEDIA_FIELDS = {
  name: 'fill-media-fields',
  description: 'Fills the details a character, place or prop needs before its picture: check, explore examples, write the picked details through Graph Note, receipt.',
  steps: FILL_STEPS,
};
