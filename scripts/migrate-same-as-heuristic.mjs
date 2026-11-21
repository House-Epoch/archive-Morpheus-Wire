#!/usr/bin/env node
// One-off WP1 migration (spec 2026-11-09): store the identity folds that the old read-time heuristics produced as explicit
// same_as relations (basis: migrated_heuristic), once per existing project. Behaviour stays the same; every fold becomes visible
// in reads and removable with story_atom_change op unalias.
//
//   node scripts/migrate-same-as-heuristic.mjs --project <project_id> [--project <id> ...]          dry run: prints the plan
//   node scripts/migrate-same-as-heuristic.mjs --project <project_id> --apply                       writes it
//   ... --skip <node id> [--skip <node id> ...]                                                      leaves those folds out
//
// It uses the store the service would use (service/sa/store/index.mjs: Supabase when SUPABASE_URL + SUPABASE_SECRET_KEY are set,
// else the local store). Dry run is the default. NOT run against any real store as part of the change that added it; the owner
// decides when to run it. Idempotent: a second --apply plans and writes nothing.
import { createStore } from '../service/sa/store/index.mjs';
import { migrateHeuristicSameAs } from '../service/sa/migrations/same-as-heuristic.mjs';

const args = process.argv.slice(2);
const projects = args.flatMap((a, i) => (a === '--project' && args[i + 1] ? [args[i + 1]] : []));
const apply = args.includes('--apply');
// --skip <node id> (repeatable): leave that node's planned fold out, for folds the owner judged wrong in the dry run
const skip = args.flatMap((a, i) => (a === '--skip' && args[i + 1] ? [args[i + 1]] : []));
if (!projects.length) {
  console.error('usage: node scripts/migrate-same-as-heuristic.mjs --project <project_id> [--apply]');
  process.exit(2);
}
const store = createStore(process.env, { log: () => {} });
for (const project_id of projects) {
  const r = await migrateHeuristicSameAs(store, project_id, { dryRun: !apply, skip });
  console.log(JSON.stringify({ project_id, dry_run: r.dry_run, skipped: skip, planned: r.planned.length, written: r.written.length,
    folds: r.planned.map(p => `${p.node} -> ${p.target}`) }, null, 2));
}
