import sharp from 'sharp';

// OpenAI Images (EJ 2026-10-26: "each separate in low quality GPT Image 2.5, OpenAI API route"): the cast sheet cells are single
// pictures made here, not provider jobs. OPENAI_API_KEY; OPENAI_IMAGE_MODEL (default gpt-image-2.5-flare); quality low.
// With reference pictures the edits endpoint takes them as image[] in the order the prompt names them (image 1, image 2, ...).
// Not configured: null, and a route that needs it is refused (openai_images_not_configured).
import { OPENAI_GPT, providerModelId } from './routes.js';
// The default model id lives in the routes.js MODELS registry (Phase 8); OPENAI_IMAGE_MODEL (env) still overrides it.
export const OPENAI_IMAGE_MODEL = providerModelId(OPENAI_GPT, 'openai');

export const OPENAI_IMAGE_SIZES = Object.freeze({ square: '1024x1024', portrait: '1024x1536', landscape: '1536x1024' });
const GENERATE = 'https://api.openai.com/v1/images/generations', EDIT = 'https://api.openai.com/v1/images/edits';
const REF_MAX_PX = 1536;
const fail = (message, status = 502, details) => Object.assign(Error(message), { status, ...(details ? { details } : {}) });

// The supported size nearest a ratio (width / height).
export function sizeFor(ratio) {
  return ratio > 1.15 ? OPENAI_IMAGE_SIZES.landscape : ratio < 0.87 ? OPENAI_IMAGE_SIZES.portrait : OPENAI_IMAGE_SIZES.square;
}

export function openaiImages(env, fetchImpl = globalThis.fetch) {
  if (!env.OPENAI_API_KEY) return null;
  const model = env.OPENAI_IMAGE_MODEL || OPENAI_IMAGE_MODEL;
  const headers = { authorization: 'Bearer ' + env.OPENAI_API_KEY };
  // { prompt, size, references: [bytes] } -> { bytes, model, size, usage }
  return async ({ prompt, size = OPENAI_IMAGE_SIZES.square, references = [] }) => {
    let r;
    if (references.length) {
      const form = new FormData();
      form.append('model', model); form.append('prompt', prompt); form.append('quality', 'low'); form.append('size', size); form.append('n', '1');
      for (const [i, bytes] of references.entries()) {
        const small = await sharp(bytes).resize(REF_MAX_PX, REF_MAX_PX, { fit: 'inside', withoutEnlargement: true }).png().toBuffer();
        form.append('image[]', new Blob([small], { type: 'image/png' }), `image-${i + 1}.png`);
      }
      r = await fetchImpl(EDIT, { method: 'POST', headers, body: form, signal: AbortSignal.timeout(180000) });
    } else {
      r = await fetchImpl(GENERATE, { method: 'POST', headers: { ...headers, 'content-type': 'application/json' }, signal: AbortSignal.timeout(180000),
        body: JSON.stringify({ model, prompt, quality: 'low', size, n: 1 }) });
    }
    const data = await r.json().catch(() => null);
    if (!r.ok) throw fail('openai_image_failed', 502, { status: r.status, code: data?.error?.code ?? null });
    const b64 = data?.data?.[0]?.b64_json;
    if (!b64) throw fail('openai_image_empty');
    return { bytes: Buffer.from(b64, 'base64'), model, size, usage: data.usage ?? null };
  };
}
