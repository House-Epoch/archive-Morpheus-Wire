// Copies the shared core from this repository (the canonical copy) into a sibling service repository.
//   node scripts/sync-core.mjs ../morpheuswire-cloud-sdk
// Writes src/core/SYNC.json with the source commit and a hash per file; tests/core-sync.test.js checks it.
import { cp, mkdir, readFile, readdir, rm, writeFile } from 'node:fs/promises';
import { createHash } from 'node:crypto';
import { execFileSync } from 'node:child_process';
import path from 'node:path';

const target = process.argv[2];
if (!target) throw Error('Usage: node scripts/sync-core.mjs <target repository>');
const SHARED = ['AGENTS.md', 'src/core', 'src/brand', 'migrations', 'reference', 'prompts', 'skills', 'scripts/pin-reference.mjs','scripts/build.mjs', 'scripts/sync-core.mjs', 'scripts/verify-reference-git.mjs',
  ...['agent-contract.test.js', 'agent-task-runner.test.js', 'agent-tasks.test.js', 'image-preparation.test.js', 'reference-assets.test.js', 'temporal-appearance.test.js', 'helpers.js', 'stack.js', 'database.test.js', 'security.test.js', 'router.test.js', 'graph.test.js', 'surfaces.test.js', 'mcp.test.js', 'story.test.js', 'oauth.test.js', 'providers.test.js', 'reference-git.test.js', 'core-sync.test.js', 'vault.test.js', 'plates.test.js', 'skills.test.js', 'execution.test.js', 'provider-io.test.js', 'project-list-repository.test.js', 'project-list.test.js', 'project-create-repository.test.js', 'project-create.test.js', 'waves.test.js'].map(f => 'tests/' + f)];

const commit = execFileSync('git', ['rev-parse', 'HEAD'], { encoding: 'utf8' }).trim();
const dirty = execFileSync('git', ['status', '--porcelain', '--', ...SHARED], { encoding: 'utf8' }).trim();
if (dirty) throw Error('Commit the shared files first:\n' + dirty);

for (const dir of ['src/core', 'reference', 'prompts', 'skills']) await rm(path.join(target, dir), { recursive: true, force: true });
for (const item of SHARED) {
  await mkdir(path.dirname(path.join(target, item)), { recursive: true });
  await cp(item, path.join(target, item), { recursive: true });
}

async function walk(dir) {
  const out = [];
  for (const entry of await readdir(dir, { withFileTypes: true })) {
    const p = path.posix.join(dir, entry.name);
    if (entry.isDirectory()) out.push(...await walk(p));
    else if (entry.name !== 'SYNC.json') out.push(p);
  }
  return out;
}
const files = {};
// Hashed with LF line endings so Windows checkouts (autocrlf) compare equal.
for (const file of (await walk('src/core')).sort()) files[file] = createHash('sha256').update((await readFile(file, 'utf8')).replace(/\r\n/g, '\n')).digest('hex');
await writeFile(path.join(target, 'src/core/SYNC.json'), JSON.stringify({ from: 'House-Epoch/morpheus-cloud-mcp', commit, files }, null, 2) + '\n');
console.log('Synced ' + SHARED.length + ' shared paths at ' + commit.slice(0, 8) + ' into ' + target);
