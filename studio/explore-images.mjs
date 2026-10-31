// Film look exploration images, all on Replicate (Nik 2026-10-31): a sketch with no input image is Z-Image Turbo (prunaai/z-image-turbo);
// any sketch with an input image (an edit or a reference) is Nano Banana 2.1 (google/nano-banana-2.1) at 1K with Google web search and
// Google image search grounding on. No GPT Image 2 and no P-Image. Concept sketches for the chat only.
//   makeExploreImages({ person, project, prompts, replicateToken, fetchImpl, dir, store }) -> [{ id, url, prompt, label }]
//   exploreFilePath({ person, id, dir }) -> absolute path | null (the owner's files only, file backend)
//   exploreFile({ person, id, store }) -> { path, contentType } | { bytes, contentType } | null (any backend)
//   createFileExploreStore(dir) -> { usedToday, save, read }; the Supabase store is in db/money.mjs
// Never uploaded to Morpheus Wire, never linked, never a reference or job input. File storage is <repo>/.data/explore/<owner>/.
// Errors carry .code: explore_unavailable (no REPLICATE_API_TOKEN) | explore_failed (no daily cap; more than six prompts keeps the first six).
// The token never appears in logs or errors. Each picture's cost row is Replicate's published per-image price for what was asked
// (checked 2026-10-31 on the model pages): Z-Image Turbo $0.0025 up to 0.5 MP, $0.005 up to 1 MP; Nano Banana 2.1 1K $0.0336.
import { createHash, randomBytes } from 'node:crypto';
import { existsSync } from 'node:fs';
import { appendFile, mkdir, readFile, writeFile } from 'node:fs/promises';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { imageGate } from './image-gate.mjs';

export const Z_IMAGE = 'prunaai/z-image-turbo';
export const NANO_BANANA = 'google/nano-banana-2.1';
const predictionsOf = model => 'https://api.replicate.com/v1/models/' + model + '/predictions';
// No word that names a drawing medium ("sketch" made gpt-image-2 draw grey pencil): the medium comes from the prompt's chosen look.
const PREFIX = 'Visual frame from the story, faithful to the target medium (live action, animation, 3D/Unreal render, or stylistic art): ';
// Six: the style trial fills the six cells of the style reference sheet; other cards hold up to four.
const MAX_PER_CALL = 6;
// Images made at once. Provider submissions are never retried automatically.
const EXPLORE_PARALLEL = 3;
const ID = /^ex_[0-9a-f]{12}$/;
const DEFAULT_DIR = path.resolve(fileURLToPath(new URL('..', import.meta.url)), '.data', 'explore');

const explore = (code, message) => Object.assign(new Error(message), { code });
const ownerHash = person => createHash('sha256').update(String(person)).digest('hex').slice(0, 16);
const today = () => new Date().toISOString().slice(0, 10);

// Process-local count of images in flight per person (kept for the money records; there is no cap).
const pending = new Map();

/** File backend: PNGs under <dir>/<owner hash>/, one JSON row per image in <dir>/cost.log. */
export function createFileExploreStore(dir = DEFAULT_DIR) {
  return {
    async usedToday(person) {
      const hash = ownerHash(person);
      const text = await readFile(path.join(dir, 'cost.log'), 'utf8').catch(() => '');
      let n = 0;
      for (const line of text.split('\n')) {
        if (!line) continue;
        try { const row = JSON.parse(line); if (row.person_hash === hash && String(row.at).slice(0, 10) === today()) n++; }
        catch { /* a torn line is not a generation */ }
      }
      return n;
    },
    async save({ person, project, id, label, prompt, png, outputTokens, usd }) {
      const folder = path.join(dir, ownerHash(person));
      await mkdir(folder, { recursive: true });
      await writeFile(path.join(folder, id + '.png'), png);
      const row = JSON.stringify({ at: new Date().toISOString(), person_hash: ownerHash(person), project, id, ...(label ? { label } : {}), ...(prompt ? { prompt } : {}), output_tokens: outputTokens, usd }) + '\n';
      if (dir === DEFAULT_DIR && process.env.FILE_DIR) {
        try {
          const mirrorDir = path.join(process.env.FILE_DIR, 'explore');
          const mirror = path.join(mirrorDir, ownerHash(person));
          await mkdir(mirror, { recursive: true });
          await writeFile(path.join(mirror, id + '.png'), png);
          await appendFile(path.join(mirrorDir, 'cost.log'), row);
        } catch { /* best-effort mirror to FILE_DIR/explore */ }
      }
      await appendFile(path.join(dir, 'cost.log'), row);
    },
    async read({ person, id }) {
      const file = exploreFilePath({ person, id, dir });
      return file ? { path: file, contentType: 'image/png' } : null;
    },
  };
}

// The shapes a card asks for: square, portrait (a cover, 2:3), landscape (3:2), and 9:16 / 16:9.
export const EXPLORE_SIZES = ['1024x1024', '1024x1536', '1536x1024', '1:1', '9:16', '16:9'];
// Z-Image takes a pixel size: each shape at most 1 MP (multiples of 16), the $0.005 price step.
const Z_SIZES = { '1024x1024': [992, 992], '1:1': [992, 992], '1024x1536': [800, 1200], '1536x1024': [1200, 800], '9:16': [752, 1328], '16:9': [1328, 752] };
// Nano Banana 2.1 takes a ratio.
const NANO_RATIOS = { '1024x1024': '1:1', '1:1': '1:1', '1024x1536': '2:3', '1536x1024': '3:2', '9:16': '9:16', '16:9': '16:9' };
const usdZ = ([w, h]) => (w * h <= 500000 ? 0.0025 : w * h <= 1000000 ? 0.005 : 0.01);
const USD_NANO_1K = 0.0336;
// With reference pictures (EJ: every sketch after the look takes the style reference sheet, and the subject's own picture, as input)
// the pictures go in as image_input; the prompt says what to make from them.
// Reference pictures go in at most 1024 px on the long side (loop 7: a 1920 px sheet and a full portrait made three sketches take over
// 30 s, past the turn); a picture that cannot be read is sent as it is.
const REF_MAX_PX = 1024;
async function shrink(r) {
  try {
    const { default: sharp } = await import('sharp');
    const bytes = await sharp(r.bytes).resize(REF_MAX_PX, REF_MAX_PX, { fit: 'inside', withoutEnlargement: true }).jpeg({ quality: 88 }).toBuffer();
    return { bytes, type: 'image/jpeg', ext: 'jpg' };
  } catch { return { ...r, ext: 'png' }; }
}

// One Replicate prediction, waited for (Prefer: wait=60, then polled at its own read URL), and its picture as PNG.
// One submission per picture: a failed prediction is never resubmitted.
async function predict(token, fetchImpl, model, input) {
  let res;
  try {
    res = await fetchImpl(predictionsOf(model), { method: 'POST',
      headers: { Authorization: 'Bearer ' + token, 'Content-Type': 'application/json', Prefer: 'wait=60' }, body: JSON.stringify({ input }) });
  } catch { throw explore('explore_failed', 'The image could not be made.'); }
  if (!res.ok) throw Object.assign(explore('explore_failed', 'The image could not be made.'), { status: res.status });
  let body = await res.json().catch(() => null);
  for (let attempts = 0; (body?.status === 'starting' || body?.status === 'processing') && body?.urls?.get && attempts < 40; attempts++) {
    await new Promise(r => setTimeout(r, 1500));
    const poll = await fetchImpl(body.urls.get, { headers: { Authorization: 'Bearer ' + token } }).catch(() => null);
    if (poll?.ok) body = await poll.json().catch(() => body);
  }
  const output = Array.isArray(body?.output) ? body.output[0] : body?.output;
  if (body?.status !== 'succeeded' || typeof output !== 'string' || !output.startsWith('https://')) {
    throw Object.assign(explore('explore_failed', 'The image could not be made.'), { prediction: body?.id ?? null, status: body?.status ?? null });
  }
  const img = await fetchImpl(output);
  if (!img.ok) throw explore('explore_failed', 'The image could not be made.');
  const { default: sharp } = await import('sharp');
  return { png: await sharp(Buffer.from(await img.arrayBuffer())).png().toBuffer(), prediction: body.id ?? null, metrics: body.metrics ?? null };
}

// No input image: Z-Image Turbo. Any input image: Nano Banana 2.1 at 1K, both search groundings on (Nik 2026-10-31).
async function generate(token, fetchImpl, prompt, size = '1024x1024', references = []) {
  const shape = EXPLORE_SIZES.includes(size) ? size : '1024x1024';
  let model, input, usd;
  if (references.length) {
    const small = await Promise.all(references.map(shrink));
    model = NANO_BANANA;
    usd = USD_NANO_1K;
    input = { prompt, image_input: small.map(r => 'data:' + (r.type || 'image/png') + ';base64,' + Buffer.from(r.bytes).toString('base64')),
      aspect_ratio: NANO_RATIOS[shape], resolution: '1K', google_search: true, image_search: true, output_format: 'png' };
  } else {
    const [width, height] = Z_SIZES[shape];
    model = Z_IMAGE;
    usd = usdZ([width, height]);
    input = { prompt, width, height, output_format: 'png' };
  }
  // The request's settings in the log, never the prompt text, the pictures or the token.
  const { prompt: _text, image_input, ...shown } = input;
  console.log(JSON.stringify({ event: 'explore_replicate_submit', model, input: { ...shown, prompt_chars: prompt.length, ...(image_input ? { image_input: image_input.length } : {}) } }));
  const made = await predict(token, fetchImpl, model, input);
  console.log(JSON.stringify({ event: 'explore_replicate_done', model, prediction: made.prediction, usd, metrics: made.metrics }));
  return { png: made.png, outputTokens: null, usd, model, prediction: made.prediction };
}

/**
 * Makes up to six concept images for one person and one project. Saves each PNG under the owner's folder,
 * logs one cost row per image, and returns the records the chat card needs (URL, label, prompt).
 */
export async function makeExploreImages({ person, project, prompts: asked, replicateToken, fetchImpl = fetch, dir = DEFAULT_DIR, store = createFileExploreStore(dir) }) {
  if (!Array.isArray(asked) || asked.length < 1) throw explore('explore_failed', 'No options were given.');
  if (!replicateToken) throw explore('explore_unavailable', 'Image examples are not available right now.');
  // No daily cap (Nik 2026-10-25: exploration sketches are never restricted; they are the cheap low-quality images). One card holds up to six.
  const prompts = asked.slice(0, MAX_PER_CALL);
  const hash = String(person);
  const reserved = pending.get(hash) || 0;
  pending.set(hash, reserved + prompts.length);
  try {
    // Keep the existing concurrency cap. Each prompt gets one provider submission; successful sibling images are retained.
    const slots = Array.from({ length: Math.min(EXPLORE_PARALLEL, prompts.length) }, (_, i) => i);
    const results = new Array(prompts.length);
    let next = slots.length;
    const one = async ({ label, prompt, subject, iteration_of, size, references }) => {
      const full = PREFIX + String(prompt);
      const refs = Array.isArray(references) ? references.filter(r => r?.bytes?.length).slice(0, 4) : [];
      const made = await imageGate.run(() => generate(replicateToken, fetchImpl, full, size, refs));   // 6 at once, 10 s apart
      const { png, outputTokens, usd } = made;
      const id = 'ex_' + randomBytes(6).toString('hex');
      await store.save({ person, project, id, label, prompt: full, png, outputTokens, usd });
      return {
        id,
        url: '/studio-api/explore/' + id,
        prompt: full,
        label,
        ...(typeof subject === 'string' && subject ? { subject } : {}),
        ...(typeof iteration_of === 'string' && iteration_of ? { iteration_of } : {}),
      };
    };
    let firstError = null;
    await Promise.all(slots.map(async start => {
      for (let i = start; i < prompts.length; i = next++) {
        try { results[i] = await one(prompts[i]); } catch (err) { firstError ??= err; }
      }
    }));
    const made = results.filter(Boolean);
    if (!made.length) throw firstError ?? explore('explore_failed', 'The image could not be made.');
    return made;
  } finally {
    const left = (pending.get(hash) || 0) - prompts.length;
    if (left > 0) pending.set(hash, left); else pending.delete(hash);
  }
}

/**
 * Synthesizes 1–4 low-quality concept sketch prompts from current story/graph context
 * for visual-first Socratic elicitation (character, style, lighting, scene, or iterative refinement).
 */
export function buildContextualExplorePrompts({
  subject = '',
  node = null,
  storyStyle = '',
  lighting = '',
  sceneSummary = '',
  iterationNote = '',
  mode = 'character',
} = {}) {
  const f = node?.fields ?? {};
  const name = String(subject || node?.name || 'Story concept').trim();
  const rawFacts = [
    node?.description,
    f.appearance,
    f.wardrobe ? `wearing ${f.wardrobe}` : '',
    f.lighting || lighting ? `lighting: ${f.lighting || lighting}` : '',
    f.style_line || storyStyle ? `style: ${f.style_line || storyStyle}` : '',
    sceneSummary ? `scene: ${sceneSummary}` : '',
  ].map(x => String(x ?? '').trim()).filter(Boolean).join('. ');
  const facts = rawFacts ? `The story says: ${rawFacts}.` : 'The story gives no detailed description yet; keep it plain and grounded.';
  const tweak = String(iterationNote ?? '').trim();
  const iterClause = tweak ? ` Refinement to test: ${tweak}.` : '';
  const tail = ' Show only what the story states; invent no extra traits, logos or text.';

  if (mode === 'style') {
    const look = String(storyStyle || f.style_line || name).trim();
    return [
      { label: 'Key frame', prompt: `${name}, key frame in ${look} visual style. ${facts}${iterClause}${tail}` },
      { label: 'Character in style', prompt: `${name}, character portrait rendered in ${look} visual style. ${facts}${iterClause}${tail}` },
      { label: 'Place in style', prompt: `${name}, environment shot rendered in ${look} visual style. ${facts}${iterClause}${tail}` },
    ];
  }
  if (mode === 'lighting') {
    const lightBase = String(lighting || f.lighting || 'natural story light').trim();
    return [
      { label: 'Story lighting', prompt: `${name}, lit by ${lightBase}. ${facts}${iterClause}${tail}` },
      { label: 'High contrast', prompt: `${name}, dramatic high-contrast key and shadow lighting. ${facts}${iterClause}${tail}` },
      { label: 'Warm atmospheric', prompt: `${name}, warm practical and atmospheric glow. ${facts}${iterClause}${tail}` },
    ];
  }
  if (mode === 'scene') {
    const scene = String(sceneSummary || node?.description || name).trim();
    return [
      { label: 'Establishing wide', prompt: `${name}, wide establishing concept of ${scene}. ${facts}${iterClause}${tail}` },
      { label: 'Character moment', prompt: `${name}, medium shot in the scene (${scene}). ${facts}${iterClause}${tail}` },
      { label: 'Key detail', prompt: `${name}, close atmospheric detail of the scene (${scene}). ${facts}${iterClause}${tail}` },
    ];
  }
  if (mode === 'iterate') {
    return [
      { label: 'Refined concept', prompt: `${name}, updated low-quality concept sketch.${iterClause} ${facts}${tail}` },
      { label: 'Closer variation', prompt: `${name}, head-and-shoulders variation with the requested adjustment.${iterClause} ${facts}${tail}` },
      { label: 'In another scene', prompt: `${name}, shown in an alternate story moment to test the look.${iterClause} ${facts}${tail}` },
    ];
  }
  return [
    // Character profile pictures are a close-up face or a front full body on a plain background, never a scene, and always a solo
    // subject (Nik 2026-10-30).
    { label: 'Close-up face', prompt: `Solo subject: only this one person in the frame, no other people. ${name}, a character. close-up facial portrait, head and shoulders, facing the camera, plain non-distracting background. ${facts}${iterClause}${tail}` },
    { label: 'Front full body', prompt: `Solo subject: only this one person in the frame, no other people. ${name}, a character. front-facing full-body shot, head to toe, standing, plain non-distracting background. ${facts}${iterClause}${tail}` },
  ];
}

/**
 * One picture made elsewhere (a cast edit on the person's Higgsfield account, server.mjs castEdit) kept as this person's exploration
 * image, so it shows on a card and is approved like any sketch. Stored as PNG, the same as every sketch.
 */
export async function keepExploreImage({ person, project, label, prompt, bytes, usd = null, store = createFileExploreStore() }) {
  if (!bytes?.length) throw explore('explore_failed', 'The image could not be made.');
  const { default: sharp } = await import('sharp');
  const png = await sharp(bytes).png().toBuffer();
  const id = 'ex_' + randomBytes(6).toString('hex');
  await store.save({ person, project, id, label, prompt, png, outputTokens: null, usd });
  return { id, url: '/studio-api/explore/' + id, prompt, label };
}

/** The PNG path for this owner's image, or null. Another person's id resolves to their own folder, where it does not exist. */
export function exploreFilePath({ person, id, dir = DEFAULT_DIR }) {
  if (typeof id !== 'string' || !ID.test(id)) return null;
  const rel = path.join(ownerHash(person), id + '.png');
  const file = path.join(dir, rel);
  if (existsSync(file)) return file;
  if (dir === DEFAULT_DIR && process.env.FILE_DIR) {
    for (const extra of [path.join(process.env.FILE_DIR, 'explore'), path.resolve(process.env.FILE_DIR, '..', '.data', 'explore')]) {
      const alt = path.join(extra, rel);
      if (existsSync(alt)) return alt;
    }
  }
  return null;
}

/** The owner's image through any backend, or null. Another person's id never resolves to this person's image. */
export async function exploreFile({ person, id, store }) {
  if (typeof id !== 'string' || !ID.test(id)) return null;
  return store.read({ person, id });
}
