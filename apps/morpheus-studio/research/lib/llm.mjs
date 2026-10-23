// One model call = one tool-free single call through cli-route (the same call shape the app's Stage 1 fan-out uses).
// Every call is logged with its stage, job, tokens and wall time. A failed or unreadable reply is retried; after the
// last attempt the job is submitted empty (the gap is visible in the log), never repaired.
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { cr } from '../../engine/deps.mjs';
import { parseForms } from '../../engine/pregraph.mjs';

const { CliRouter } = await cr('router.js');
const router = new CliRouter();

export const TRANSPORT = 'You have no tools in this call. Reply with only the JSON arguments you would pass to story_atom_submit: {"forms": {<form kind>: [entries]}}.';
export const approxTokens = s => Math.round(String(s).length / 3.6);

/**
 * ctx: {model: {provider, model, effort}, callsFile, attempts}
 * Returns {forms|null, text, usage, ms, attempts, error}.
 */
export async function callForms(ctx, { stage, job, system, user, timeoutMs = 20 * 60 * 1000 }) {
  const { provider, model, effort } = ctx.model;
  const scratch = fs.mkdtempSync(path.join(os.tmpdir(), 'morpheus-research-'));
  const userInput = typeof user === 'string' ? user : JSON.stringify(user);
  let last = { forms: null, text: '', usage: null, error: null };
  try {
    for (let attempt = 1; attempt <= (ctx.attempts || 3); attempt++) {
      const t0 = Date.now();
      let r = null, error = null;
      try {
        r = await router.call({ id: `research-${stage}`, provider, mode: 'single-call', lean: true, toolless: true, isolated: true, cwd: scratch,
          model, reasoningEffort: effort, systemInstruction: system + '\n\n' + TRANSPORT, timeoutMs }, { userInput });
        if (r.status !== 'ok') error = r.error?.message ?? r.status;
      } catch (err) { error = String(err?.message ?? err); }
      const forms = !error ? parseForms(r?.text) : null;
      if (!error && !forms) error = 'unreadable reply';
      const rec = { at: new Date().toISOString(), stage, job, provider, model, effort, attempt, ok: !error, error,
        input: r?.usage?.input ?? null, cached: r?.usage?.cached ?? null, output: r?.usage?.output ?? null,
        prompt_chars: system.length + userInput.length, reply_chars: r?.text?.length ?? 0, ms: Date.now() - t0 };
      fs.appendFileSync(ctx.callsFile, JSON.stringify(rec) + '\n');
      if (ctx.saveReplies) fs.appendFileSync(ctx.repliesFile, JSON.stringify({ stage, job, attempt, text: r?.text ?? null }) + '\n');
      last = { forms, text: r?.text ?? '', usage: r?.usage ?? null, error, attempts: attempt };
      if (!error) return last;
      if (r?.status === 'needs_auth') break;
    }
    return last;
  } finally { fs.rmSync(scratch, { recursive: true, force: true }); }
}
