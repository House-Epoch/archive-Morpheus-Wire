#!/usr/bin/env node
// Acceptance test reset (01 §8 step 9, 07): delete a test project's Morpheus Wire side by its Story Atom project id —
// media (and the stored files), links, jobs, waves, held flags and handoffs, rebase choices, workspace audio — so the
// end-to-end test can be rerun clean. Story Atom resets its own side (nodes, runs, flags).
//
//   node scripts/reset-acceptance.mjs --project project_julie [--owner user_julie_writer]          dry run: counts only
//   node scripts/reset-acceptance.mjs --project project_julie [--owner user_julie_writer] --yes    delete
//
// Reads SUPABASE_URL and SUPABASE_SECRET_KEY from the environment. Nothing is deleted without --yes.
import { pathToFileURL } from 'node:url';
import { STORY_ID, isUserId } from '../src/core/ids.js';

const BUCKET = 'mwcp-media';
const fail = message => Object.assign(Error(message), { status: 400 });

export function parseArgs(argv) {
  const out = { yes: false, project_id: null, owner: null };
  for (let i = 0; i < argv.length; i++) {
    const a = argv[i];
    if (a === '--yes') out.yes = true;
    else if (a === '--project') out.project_id = argv[++i] ?? null;
    else if (a === '--owner') out.owner = argv[++i] ?? null;
    else throw fail('unknown argument ' + a);
  }
  if (!out.project_id || !STORY_ID.test(out.project_id) || out.project_id.length > 160) throw fail('--project takes a Story Atom project id (full-word lowercase snake_case)');
  if (out.owner !== null && !isUserId(out.owner)) throw fail('--owner takes a Story Atom user id (user_<name>)');
  return out;
}

// db: a Supabase client (or a test double with the same rpc and storage calls).
export async function resetAcceptance(db, { project_id, owner = null, yes = false }) {
  const { data, error } = await db.rpc('mwcp_reset_project', { p_project: project_id, p_owner: owner, p_dry_run: !yes });
  if (error) throw Object.assign(Error('reset_failed: ' + (error.message || 'database error')), { cause: error });
  let removed = 0;
  if (yes) {
    // The rows are gone; now the stored files, in batches the Storage API accepts.
    const paths = data.storage_paths || [];
    for (let i = 0; i < paths.length; i += 100) {
      const batch = paths.slice(i, i + 100);
      const r = await db.storage.from(BUCKET).remove(batch);
      if (r.error) throw Object.assign(Error('storage_remove_failed after ' + removed + ' files'), { cause: r.error });
      removed += batch.length;
    }
  }
  return { project_id, owner_user_id: owner, dry_run: !yes, counts: data.counts, storage_files: (data.storage_paths || []).length, storage_removed: removed };
}

async function main() {
  const args = parseArgs(process.argv.slice(2));
  const { database } = await import('../src/core/db.js');
  const db = database(process.env);
  if (!db) throw fail('SUPABASE_URL and SUPABASE_SECRET_KEY are required');
  const result = await resetAcceptance(db, args);
  console.log(JSON.stringify(result, null, 2));
  if (!args.yes) console.log('Dry run: nothing deleted. Add --yes to delete.');
}

if (import.meta.url === pathToFileURL(process.argv[1] || '').href) main().catch(error => { console.error(error.message); process.exit(1); });
