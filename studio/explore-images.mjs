// Film look exploration images (OpenAI gpt-image-2, low quality). Concept sketches for the chat only.
//   makeExploreImages({ person, project, prompts, key, fetchImpl, dir, store }) -> [{ id, url, prompt, label }]
//   exploreFilePath({ person, id, dir }) -> absolute path | null (the owner's files only, file backend)
//   exploreFile({ person, id, store }) -> { path, contentType } | { bytes, contentType } | null (any backend)
//   createFileExploreStore(dir) -> { usedToday, save, read }; the Supabase store is in db/money.mjs
// Never uploaded to Morpheus Wire, never linked, never a reference or job input. File storage is <repo>/.data/explore/<owner>/.
// Errors carry .code: explore_limit | explore_unavailable | explore_failed. The key never appears in logs or errors.
import { createHash, randomBytes } from 'node:crypto';
import { existsSync } from 'node:fs';
import { appendFile, mkdir, readFile, writeFile } from 'node:fs/promises';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const MODEL = 'gpt-image-2';
const ENDPOINT = 'https://api.openai.com/v1/images/generations';
const PREFIX = 'Quick concept sketch for a film look option, not final: ';
const MAX_PER_CALL = 4;
const MAX_PER_DAY = 24;
const USD_PER_OUTPUT_TOKEN = 30 / 1e6;
const ID = /^ex_[0-9a-f]{12}$/;
const DEFAULT_DIR = path.resolve(fileURLToPath(new URL('..', import.meta.url)), '.data', 'explore');

const explore = (code, message) => Object.assign(new Error(message), { code });
const ownerHash = person => createHash('sha256').update(String(person)).digest('hex').slice(0, 16);
const today = () => new Date().toISOString().slice(0, 10);

// Process-local reservations so two calls in flight cannot both pass the daily cap.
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
    async save({ person, project, id, png, outputTokens, usd }) {
      const folder = path.join(dir, ownerHash(person));
      await mkdir(folder, { recursive: true });
      await writeFile(path.join(folder, id + '.png'), png);
      await appendFile(path.join(dir, 'cost.log'), JSON.stringify({ at: new Date().toISOString(), person_hash: ownerHash(person), project, id, output_tokens: outputTokens, usd }) + '\n');
    },
    async read({ person, id }) {
      const file = exploreFilePath({ person, id, dir });
      return file ? { path: file, contentType: 'image/png' } : null;
    },
  };
}

async function generate(key, fetchImpl, prompt) {
  let res;
  try {
    res = await fetchImpl(ENDPOINT, {
      method: 'POST',
      headers: { Authorization: 'Bearer ' + key, 'Content-Type': 'application/json' },
      body: JSON.stringify({ model: MODEL, prompt, quality: 'low', size: '1024x1024', n: 1 }),
    });
  } catch { throw explore('explore_failed', 'The image could not be made.'); }
  if (!res.ok) throw explore('explore_failed', 'The image could not be made.');
  const body = await res.json().catch(() => null);
  const b64 = body?.data?.[0]?.b64_json;
  if (typeof b64 !== 'string' || !b64) throw explore('explore_failed', 'The image could not be made.');
  return { png: Buffer.from(b64, 'base64'), outputTokens: Number.isFinite(body?.usage?.output_tokens) ? body.usage.output_tokens : null };
}

/**
 * Makes up to four concept images for one person and one project. Saves each PNG under the owner's folder,
 * logs one cost row per image, and returns the records the chat card needs (URL, label, prompt).
 */
export async function makeExploreImages({ person, project, prompts, key, fetchImpl = fetch, dir = DEFAULT_DIR, store = createFileExploreStore(dir) }) {
  if (!Array.isArray(prompts) || prompts.length < 1) throw explore('explore_failed', 'No options were given.');
  if (prompts.length > MAX_PER_CALL) throw explore('explore_limit', 'Up to four options at a time.');
  if (!key) throw explore('explore_unavailable', 'Image examples are not available right now.');
  const hash = String(person);
  const reserved = pending.get(hash) || 0;
  pending.set(hash, reserved + prompts.length);
  try {
    if (await store.usedToday(person) + reserved + prompts.length > MAX_PER_DAY) throw explore('explore_limit', 'Daily limit reached for example images. Try again tomorrow.');
    return await Promise.all(prompts.map(async ({ label, prompt }) => {
      const full = PREFIX + String(prompt);
      const { png, outputTokens } = await generate(key, fetchImpl, full);
      const id = 'ex_' + randomBytes(6).toString('hex');
      const usd = outputTokens === null ? null : outputTokens * USD_PER_OUTPUT_TOKEN;
      await store.save({ person, project, id, png, outputTokens, usd });
      return { id, url: '/studio-api/explore/' + id, prompt: full, label };
    }));
  } finally {
    const left = (pending.get(hash) || 0) - prompts.length;
    if (left > 0) pending.set(hash, left); else pending.delete(hash);
  }
}

/** The PNG path for this owner's image, or null. Another person's id resolves to their own folder, where it does not exist. */
export function exploreFilePath({ person, id, dir = DEFAULT_DIR }) {
  if (typeof id !== 'string' || !ID.test(id)) return null;
  const file = path.join(dir, ownerHash(person), id + '.png');
  return existsSync(file) ? file : null;
}

/** The owner's image through any backend, or null. Another person's id never resolves to this person's image. */
export async function exploreFile({ person, id, store }) {
  if (typeof id !== 'string' || !ID.test(id)) return null;
  return store.read({ person, id });
}
