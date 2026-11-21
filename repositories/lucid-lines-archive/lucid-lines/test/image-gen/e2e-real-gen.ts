/**
 * E2E Real Image Generation Test — Replicate Nano Banana 2
 *
 * Sends glyph-prompted requests directly to the Replicate API
 * and saves/inspects the output images.
 */

import { readFile, writeFile, mkdir, stat } from 'node:fs/promises';
import { dirname } from 'node:path';
import * as dotenv from 'dotenv';

dotenv.config({ path: '/home/nikoles16/Documents/Lucid Lines AI/.env' });

const REPLICATE_URL = 'https://api.replicate.com/v1/models/google/nano-banana-2/predictions';
const LEGEND_PATH = '/home/nikoles16/Documents/Glyphic_breadcrumb_rag/Core Legend/master_glyph.png';
const OUTPUT_DIR = '/home/nikoles16/Documents/Lucid Lines AI/test/image-gen/output';

const MEDIA_PRESET = '8k cinematic clarity, professional controlled lighting, masterpiece, photorealistic detail';
const PROMPT_SUFFIX = '\n--no text, no watermark, no glyph symbols, no legend overlay, no letters, no words, no writing visible in image';

const TOKEN = process.env.REPLICATE_API_TOKEN;
if (!TOKEN) {
  console.error('REPLICATE_API_TOKEN not set in .env');
  process.exit(1);
}

// ── helpers ──────────────────────────────────────────────────────────

async function loadLegendDataUri(): Promise<string> {
  const buf = await readFile(LEGEND_PATH);
  return `data:image/png;base64,${buf.toString('base64')}`;
}

async function callReplicate(
  prompt: string,
  legendUri: string,
  aspectRatio: string,
): Promise<Record<string, unknown>> {
  console.log(`\n→ Sending prediction request (aspect ${aspectRatio})…`);
  console.log(`  Prompt: ${prompt.replace(/\n/g, '\\n')}`);

  const resp = await fetch(REPLICATE_URL, {
    method: 'POST',
    headers: {
      'Authorization': `Bearer ${TOKEN}`,
      'Content-Type': 'application/json',
      'Prefer': 'wait',
    },
    body: JSON.stringify({
      input: {
        prompt,
        image_input: [legendUri],
        aspect_ratio: aspectRatio,
        output_format: 'jpg',
      },
    }),
    signal: AbortSignal.timeout(120_000),
  });

  const data = (await resp.json()) as Record<string, unknown>;
  console.log(`  HTTP ${resp.status} — status: ${data.status}`);

  // If still processing, poll
  if (data.status === 'starting' || data.status === 'processing') {
    const pollUrl = (data.urls as Record<string, string>)?.get;
    if (pollUrl) {
      console.log('  Prediction not ready yet, polling…');
      return await poll(pollUrl);
    }
  }

  return data;
}

async function poll(url: string): Promise<Record<string, unknown>> {
  for (let i = 0; i < 60; i++) {
    await new Promise(r => setTimeout(r, 2_000));
    const resp = await fetch(url, {
      headers: { Authorization: `Bearer ${TOKEN}` },
      signal: AbortSignal.timeout(30_000),
    });
    const data = (await resp.json()) as Record<string, unknown>;
    if (data.status === 'succeeded' || data.status === 'failed' || data.status === 'canceled') {
      console.log(`  Poll result: ${data.status}`);
      return data;
    }
    process.stdout.write('.');
  }
  throw new Error('Polling timed out');
}

function extractOutputUrl(data: Record<string, unknown>): string | null {
  const output = data.output;
  if (Array.isArray(output)) return output[0] ?? null;
  if (typeof output === 'string') return output;
  return null;
}

async function downloadImage(url: string, savePath: string): Promise<void> {
  await mkdir(dirname(savePath), { recursive: true });
  const resp = await fetch(url, { signal: AbortSignal.timeout(60_000) });
  if (!resp.ok) throw new Error(`Download failed: HTTP ${resp.status}`);
  const buf = Buffer.from(await resp.arrayBuffer());
  await writeFile(savePath, buf);
  const info = await stat(savePath);
  console.log(`  Saved: ${savePath} (${(info.size / 1024).toFixed(1)} KB)`);
}

// ── tests ────────────────────────────────────────────────────────────

async function testPortrait(legendUri: string): Promise<boolean> {
  console.log('\n══════════════════════════════════════════════════');
  console.log('TEST 1: Entity Portrait (1:1)');
  console.log('══════════════════════════════════════════════════');

  const prompt =
    `${MEDIA_PRESET}\n` +
    `◉ portrait:: ◈HlMd ∧ ◈BdAt ∧ ◈SkLt ∧ ◈CLmSk ∧ ◈KsMC ⇒ ◈Pi` + PROMPT_SUFFIX;

  const data = await callReplicate(prompt, legendUri, '1:1');
  console.log('  Full response:', JSON.stringify(data, null, 2));

  const url = extractOutputUrl(data);
  if (!url) {
    console.error('  FAILED — no output URL');
    return false;
  }

  console.log(`  Output URL: ${url}`);
  await downloadImage(url, `${OUTPUT_DIR}/test-portrait.jpg`);
  console.log('  PASSED');
  return true;
}

async function testScene(legendUri: string): Promise<boolean> {
  console.log('\n══════════════════════════════════════════════════');
  console.log('TEST 2: Scene Frame (16:9)');
  console.log('══════════════════════════════════════════════════');

  const prompt =
    `${MEDIA_PRESET}\n` +
    `◉ scene:: ◈Ein ∧ ◈Tmd ∧ ◈MOdr ∧ ◈HlLg ∧ ◈BdAt ∧ ◈SkMd ∧ ◈CLfm ∧ ◈KsWS ⇒ ◈Pi` + PROMPT_SUFFIX;

  const data = await callReplicate(prompt, legendUri, '16:9');
  console.log('  Full response:', JSON.stringify(data, null, 2));

  const url = extractOutputUrl(data);
  if (!url) {
    console.error('  FAILED — no output URL');
    return false;
  }

  console.log(`  Output URL: ${url}`);
  await downloadImage(url, `${OUTPUT_DIR}/test-scene.jpg`);
  console.log('  PASSED');
  return true;
}

// ── main ─────────────────────────────────────────────────────────────

async function main() {
  console.log('Loading Core Legend PNG…');
  const legendUri = await loadLegendDataUri();
  console.log(`Legend loaded (${(legendUri.length / 1024).toFixed(0)} KB base64)`);

  const portraitOk = await testPortrait(legendUri);

  if (portraitOk) {
    await testScene(legendUri);
  }

  console.log('\nDone.');
}

main().catch(err => {
  console.error('Fatal error:', err);
  process.exit(1);
});
