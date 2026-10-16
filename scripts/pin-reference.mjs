import { mkdir, readFile, writeFile } from 'node:fs/promises';
import { execFileSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import { dirname } from 'node:path';

// Re-pin reference/electron from a local Electron checkout, read-only: files come from the commit through
// `git cat-file --filters` (checkout form, matching the original Windows snapshot), never the working tree,
// and nothing is written to the Electron repository.
// Usage: node scripts/pin-reference.mjs <electron-repo> [--commit <sha>] [--add <path-or-dir> ...]
const args = process.argv.slice(2);
const repo = args.shift();
if (!repo) throw Error('Usage: node scripts/pin-reference.mjs <electron-repo> [--commit <sha>] [--add <path-or-dir> ...]');
const git = (...a) => execFileSync('git', ['-C', repo, ...a], { maxBuffer: 1 << 28 });
let commit = 'HEAD';
const additions = [];
for (let i = 0; i < args.length; i++) {
  if (args[i] === '--commit') commit = args[++i];
  else if (args[i] === '--add') while (args[i + 1] && !args[i + 1].startsWith('--')) additions.push(args[++i].replaceAll('\\', '/').replace(/\/$/, ''));
}
commit = git('rev-parse', commit).toString().trim();

const manifest = JSON.parse(await readFile('reference/manifest.json', 'utf8'));
const tracked = git('ls-tree', '-r', '--name-only', commit).toString().split('\n').filter(Boolean);
const paths = new Set(manifest.files.map(f => f.path));
for (const add of additions) {
  const matched = tracked.filter(p => p === add || p.startsWith(add + '/'));
  if (!matched.length) throw Error('Not tracked at ' + commit.slice(0, 8) + ': ' + add);
  matched.forEach(p => paths.add(p));
}

const files = [];
for (const path of [...paths].sort()) {
  if (!tracked.includes(path)) throw Error('Pinned file missing at ' + commit.slice(0, 8) + ': ' + path);
  const bytes = git('cat-file', '--filters', commit + ':' + path);
  await mkdir(dirname('reference/electron/' + path), { recursive: true });
  await writeFile('reference/electron/' + path, bytes);
  files.push({ path, sha256: createHash('sha256').update(bytes).digest('hex'), bytes: bytes.length });
}
await writeFile('reference/manifest.json', JSON.stringify({ ...manifest, source_commit: commit, files }, null, 2) + '\n');
console.log('Pinned ' + files.length + ' files at ' + commit.slice(0, 8) + ' (' + (files.length - manifest.files.length) + ' added).');
