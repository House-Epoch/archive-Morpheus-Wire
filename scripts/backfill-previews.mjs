// One-shot backfill of graph previews (the private WebP derivative of each ready image) for one owner's projects.
// Idempotent: only media with no preview is touched; originals are never changed. Dry run unless --apply.
//   node scripts/backfill-previews.mjs --owner <user_id> --project <project_id> [--project <project_id> ...] [--apply]
// Reads SUPABASE_URL and SUPABASE_SECRET_KEY from the environment. Prints counts and media ids only, never paths or links.
import { database, repository } from '../src/core/db.js';
import { isUserId } from '../src/core/ids.js';

const args = process.argv.slice(2);
const owner = args[args.indexOf('--owner') + 1];
const projects = args.flatMap((a, i) => a === '--project' ? [args[i + 1]] : []);
const apply = args.includes('--apply');
if (!args.includes('--owner') || !isUserId(owner) || !projects.length || projects.some(p => !/^[a-z0-9_]{1,160}$/.test(p ?? '')))
  throw Error('Usage: node scripts/backfill-previews.mjs --owner <user_id> --project <project_id> [--project ...] [--apply]');
const db = database(process.env);
if (!db) throw Error('SUPABASE_URL and SUPABASE_SECRET_KEY are required');
const repo = repository(db);

let total = 0;
for (const project of projects) {
  const missing = await repo.missingPreviews(owner, project);
  total += missing.length;
  console.log(JSON.stringify({ event: 'backfill_previews_missing', project_id: project, count: missing.length, media_ids: missing.map(m => m.media_id), apply }));
  if (!apply || !missing.length) continue;
  repo.warmPreviews(missing);
  await repo.previewsIdle();
  const left = await repo.missingPreviews(owner, project);
  console.log(JSON.stringify({ event: 'backfill_previews_done', project_id: project, made: missing.length - left.length, still_missing: left.map(m => m.media_id) }));
  if (left.length) process.exitCode = 1;
}
console.log(JSON.stringify({ event: 'backfill_previews_total', projects: projects.length, missing: total, apply }));
