// Preset prompts for the reference and storyboard steps. Source of truth: Figma section 413:2401, extracted to
// _audit/logs/figma-spec-413-2401.txt. Each export quotes its spec line; the wording is kept verbatim and only the
// [PLACEHOLDERS] are filled from arguments. Where the spec has no full sentence (prop grid, cast sheet, board edit),
// the function is composed from the spec's own fragments and says so in its comment (INFERRED).

const clean = s => String(s ?? '').trim();
// Falsy parts (0, false, '') are optional fragments and drop out before they can print as text.
const join = (...parts) => parts.filter(Boolean).map(clean).filter(Boolean).join(' ');
const tags = list => (list || []).map(clean).filter(Boolean).join(', ');

// Spec 168:2299, line 374, "STEP 1 · TOP-DOWN DRAFT · 16:9 · text only":
//   "PROMPT [STYLE LINE] + Dollhouse cutaway seen from exactly 90 degrees above: [LOCATION NAME], with the roof lifted off,
//    satellite-map style orthographic projection, every wall perfectly straight and parallel to the image edges, the whole
//    building fits inside the frame with margin. Contents: [GRAPH CONTENTS TAGS]. Neutral overcast light, no shadows, no
//    people, plain white surround, no labels."
// INFERRED: the spec's "+" joins the style line to the prompt; it is a space here, not a literal "+".
// INFERRED: with no contents, the "Contents: ." sentence is dropped rather than left empty.
export function locationDraftPrompt({ style_line, name, contents = [] }) {
  const c = tags(contents);
  return join(style_line,
    `Dollhouse cutaway seen from exactly 90 degrees above: ${clean(name)}, with the roof lifted off, satellite-map style orthographic projection, every wall perfectly straight and parallel to the image edges, the whole building fits inside the frame with margin.`,
    c && `Contents: ${c}.`,
    'Neutral overcast light, no shadows, no people, plain white surround, no labels.');
}

// Spec 168:2304, line 379, "STEP 2 · PERSPECTIVE = ICON · 1:1 · input: STEP 1":
//   "PROMPT The reference image is a top-down floor plan of [LOCATION NAME]. Render a perspective view at eye level inside
//    this exact space, matching the floor plan's layout and object placement. [GRAPH CONTENTS TAGS]. Crisp detail, rich
//    real textures, [LIGHTING], no people, no text."
// INFERRED: an empty contents list or missing lighting drops that fragment; the rest of the sentence stays verbatim.
export function locationPerspectivePrompt({ name, contents = [], lighting }) {
  const c = tags(contents);
  return join(`The reference image is a top-down floor plan of ${clean(name)}.`,
    "Render a perspective view at eye level inside this exact space, matching the floor plan's layout and object placement.",
    c && `${c}.`,
    'Crisp detail, rich real textures,',
    clean(lighting) && `${clean(lighting)},`,
    'no people, no text.');
}

// Spec 168:2309, line 384, "STEP 3 · FINAL TOP-DOWN · 16:9 · image 1 = STEP 2, image 2 = STEP 1 · STATIC PROMPT":
//   "PROMPT Edit image 2. Keep the dollhouse cutaway exactly the same: same layout, walls, objects and placement, seen from
//    exactly 90 degrees above. Match quality to image 1: same texture, material detail, clarity and liveliness."
// Spec line 385 RULES: "Step 3 prompt never changes." So this is a constant, never filled.
export const LOCATION_FINAL_PROMPT = 'Edit image 2. Keep the dollhouse cutaway exactly the same: same layout, walls, objects and placement, seen from exactly 90 degrees above. Match quality to image 1: same texture, material detail, clarity and liveliness.';
// Spec line 382: image 1 = STEP 2 (perspective), image 2 = STEP 1 (draft).
export const LOCATION_FINAL_INPUTS = Object.freeze(['perspective', 'draft']);
export function locationFinalPrompt() { return LOCATION_FINAL_PROMPT; }

// Spec 168:2311 RULES, line 385: "Fallback: if step 3 drifts the layout, use step 1 alone."
// Returns the top-down to use. The drift check itself is not in this module; the caller passes `drifted`.
export function chooseLocationTopdown({ final, draft, drifted }) {
  if (!drifted) {
    if (!final) throw new Error('location_final_missing');
    return { source: 'final', image: final };
  }
  if (!draft) throw new Error('location_draft_missing');
  return { source: 'draft', image: draft };
}

// Spec 168:2385-2424 and sticky 168:2425: "cols = ceil(√N) · rows = ceil(N ÷ cols) · canvas = cols × rows squares";
// "pads with white cells so the cut lines stay exact".
export function gridShape(n) {
  if (!Number.isInteger(n) || n < 1) throw new Error('grid_states_required');
  const cols = Math.ceil(Math.sqrt(n));
  const rows = Math.ceil(n / cols);
  return { cols, rows, padding: cols * rows - n };
}

// Spec 168:2321 "1:1 · isolated · 3/4 view" (base prop), 168:2343 "every state in ONE image · no labels",
// 168:2381 "ONE IMAGE, ONE 1:1 CELL PER STATE", sticky 168:2425 "pads with white cells".
// INFERRED: the spec has no full grid sentence. This is composed from those fragments; the cell list is the states in order.
export function propGridPrompt({ style_line, name, look, states = [] }) {
  const { cols, rows, padding } = gridShape(states.length);
  return join(style_line,
    `${clean(name)}: ${clean(look)}.`,
    `One image, one 1:1 cell per state, ${cols} columns by ${rows} rows.`,
    padding && `White padding cells fill the spare space so the cut lines stay exact.`,
    'Each cell: the prop isolated · 3/4 view.',
    `Cells in reading order: ${states.map((s, i) => `${i + 1} ${clean(s)}`).join(', ')}.`,
    'Every state in ONE image · no labels.');
}

// Spec 420:2381 (CAST STEP 1), verbatim, filled from the graph. Source: _media/runs/spec-round2-verbatim.md.
// The bracketed fields are CHARACTER NAME, APPEARANCE, AGE, WARDROBE, NOTABLE MARK (optional, with its own sentence) and the
// project's STYLE LINE. Each sentence of the spec is one line. The photo line is added only when image 3 (the person's
// own photo) is sent, and goes straight after the character line.
const CAST_MARK_SENTENCE = 'Replace the bottom-right strip with one close-up of';
const CAST_PHOTO_LINE = 'Match the person in image 3 exactly.';
export function castTurnaroundPrompt({ style_line, name, appearance, age, wardrobe, mark, photo = false }) {
  const notable = clean(mark) && clean(mark) !== 'none' ? clean(mark) : null;
  return [
    `Edit image 1. Image 1 is a character reference-sheet template: a white canvas divided by black grid lines into labeled cells. Paint ONE character, ${clean(name)}, into the cells. Keep every grid line and cell boundary exactly where it is and fill each cell edge to edge.`,
    `Character: ${clean(appearance)}. Age ${clean(age)}. Wearing ${clean(wardrobe)}.`,
    photo && CAST_PHOTO_LINE,
    'Cell A (left): full-body FRONT view, standing, neutral pose, arms relaxed, head to feet inside the cell.',
    'Cell B (middle): full-body BACK view, same pose and same scale as A.',
    'Cell C (right, large): three-quarter face portrait, head and shoulders, on pure white.',
    'Cell D (top-right strip): close-up of both eyes.',
    'Bottom-right strip: E1 left profile of the head, E2 right profile of the head, E3 back of the head.',
    notable && `${CAST_MARK_SENTENCE} ${notable}.`,
    'Same person, same face, same proportions and same wardrobe in every cell. Cells A, B, D and E on a soft white-to-grey gradient; cell C on pure white. Even neutral studio light. No text, labels, numbers, borders or watermarks inside the cells.',
    `Match the art style, palette and rendering of image 2 exactly. ${clean(style_line)}`,
  ].filter(Boolean).map(clean).join('\n').trim();
}

// Spec 168:2773, line 165: "Input 1 = template · then tagged references (cast, location, props) · style sentence.
// Preset prompt + agent's form → all six scenes painted into the cells in ONE image." Frame fields: spec line 276
// "block · seconds · per frame: action, shot, line+speaker"; dialogue format line 185 'EVAN: "Dialogue line for this beat."'.
// INFERRED: the spec has no full edit sentence. This is composed from those fragments; a board can have 1 to 6 frames.
// A frame's dialogue is a list of { speaker, line } (a storyboard's text bands), or the single speaker/line pair.
export function boardEditPrompt({ frames = [] }) {
  if (frames.length < 1 || frames.length > 6) throw new Error('board_frames_out_of_range');
  const scenes = frames.map((f, i) => join(
    `Scene ${i + 1}${f.shot ? ` (${clean(f.shot)})` : ''}: ${clean(f.action)}.`,
    join(...(f.dialogue ?? (f.speaker && f.line ? [{ speaker: f.speaker, line: f.line }] : [])).map(d => (d.speaker ? `${clean(d.speaker)}: "${clean(d.line)}"` : `"${clean(d.line)}"`)))));
  return join(`Edit image 1. Paint all ${frames.length} scenes into the cells of the template in ONE image, one scene per cell, in order.`,
    ...scenes);
}

// Spec line 279 (E · FLOW step 2): "template + tagged references + style sentence + PRESET edit prompt". Input order per line 165.
// Returns the image inputs in that order. The style is returned as text, not as an image.
export function boardInputOrder({ template, cast = [], location, props = [], style_line }) {
  if (!template) throw new Error('board_template_required');
  return {
    images: [template, ...cast, ...(location ? [location] : []), ...props],
    style_sentence: clean(style_line),
  };
}
