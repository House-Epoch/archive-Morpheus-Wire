// Bidirectional vendor & sync utility between morpheuswire-homepage (studio/ + src/studio) and Local Studio (operator/ + src/cloud-studio).
//   node scripts/studio-sync.mjs status       -> JSON status (base commit, upstream HEAD, byte-identical vs locally adapted files)
//   node scripts/studio-sync.mjs pull         -> 3-way git merge-file from SOURCE.txt commit to upstream HEAD + update SOURCE.txt
//   node scripts/studio-sync.mjs export-patch -> unified git diff rewritten to morpheuswire-homepage paths (studio/, src/...) for git apply
import { execFileSync } from 'node:child_process';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const APP_ROOT = path.resolve(fileURLToPath(new URL('..', import.meta.url)));
const resolveExistingRepo = (...candidates) => candidates.map(c => c ? path.resolve(c) : null).find(p => p && fs.existsSync(path.join(p, '.git'))) || path.resolve(candidates.find(Boolean));
export const DEFAULT_UPSTREAM = resolveExistingRepo(process.env.STUDIO_UPSTREAM_ROOT, path.resolve(APP_ROOT, '../../../cloud-studio'), path.resolve(APP_ROOT, '../../../_source/morpheuswire-homepage'));
export const DEFAULT_STORY_ATOM_UPSTREAM = resolveExistingRepo(process.env.STORY_ATOM_UPSTREAM_ROOT, path.resolve(APP_ROOT, '../../../story-atom'), path.resolve(APP_ROOT, '../../../_source/story-atom'));
export const DEFAULT_SPATIALLANG_UPSTREAM = resolveExistingRepo(process.env.SPATIALLANG_UPSTREAM_ROOT, path.resolve(APP_ROOT, '../../../SpatialLang'), path.resolve(APP_ROOT, '../../../_source/SpatialLang'));

export const STUDIO_PATH_MAP = Object.freeze([
  { upstream: 'studio', local: 'operator', isDir: true, excludeLocal: new Set(['local', 'SOURCE.txt']) },
  { upstream: 'src/studio', local: 'src/cloud-studio/studio', isDir: true, excludeLocal: new Set(['LocalDesktopWorkspace.tsx', 'ConnectMorpheusButton.tsx']) },
  { upstream: 'src/vendor', local: 'src/cloud-studio/vendor', isDir: true, excludeLocal: new Set() },
  { upstream: 'src/brand.ts', local: 'src/cloud-studio/brand.ts', isDir: false },
  { upstream: 'src/hosts.ts', local: 'src/cloud-studio/hosts.ts', isDir: false },
  { upstream: 'src/MediaProviders.tsx', local: 'src/cloud-studio/MediaProviders.tsx', isDir: false },
  { upstream: 'src/ConnectorGrid.tsx', local: 'src/cloud-studio/ConnectorGrid.tsx', isDir: false },
  { upstream: 'src/styles.css', local: 'src/cloud-studio/styles.css', isDir: false },
  { upstream: 'src/studio-room.css', local: 'src/cloud-studio/studio-room.css', isDir: false },
]);

export function parseSourceCommit(text) {
  const m = /^Commit:\s+([0-9a-f]{7,40})\b/m.exec(String(text ?? ''));
  return m ? m[1] : null;
}

const normLf = buf => Buffer.from(buf).toString('utf8').replace(/\r\n/g, '\n');
const git = (cwd, args) => execFileSync('git', ['-C', cwd, ...args], { encoding: 'utf8' }).trim();

function walkFiles(dir, excludeTop = new Set(), prefix = '') {
  if (!fs.existsSync(dir)) return [];
  const out = [];
  for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
    if (!prefix && excludeTop.has(entry.name)) continue;
    const rel = prefix ? `${prefix}/${entry.name}` : entry.name;
    const full = path.join(dir, entry.name);
    if (entry.isDirectory()) out.push(...walkFiles(full, excludeTop, rel));
    else out.push(rel);
  }
  return out;
}

export function collectMappedPairs({ upstreamRoot = DEFAULT_UPSTREAM, appRoot = APP_ROOT } = {}) {
  const pairs = [];
  for (const mapping of STUDIO_PATH_MAP) {
    if (!mapping.isDir) {
      pairs.push({ upstreamRel: mapping.upstream, localRel: mapping.local });
      continue;
    }
    const upDir = path.join(upstreamRoot, mapping.upstream);
    const locDir = path.join(appRoot, mapping.local);
    const rels = new Set([
      ...walkFiles(upDir, mapping.excludeLocal),
      ...walkFiles(locDir, mapping.excludeLocal),
    ]);
    for (const r of [...rels].sort()) {
      pairs.push({
        upstreamRel: `${mapping.upstream}/${r}`,
        localRel: `${mapping.local}/${r}`,
      });
    }
  }
  return pairs;
}

export function computeSyncStatus({ upstreamRoot = DEFAULT_UPSTREAM, appRoot = APP_ROOT } = {}) {
  const sourceTxtPath = path.join(appRoot, 'operator', 'SOURCE.txt');
  const baseCommit = fs.existsSync(sourceTxtPath) ? parseSourceCommit(fs.readFileSync(sourceTxtPath, 'utf8')) : null;
  const upstreamHead = execFileSync('git', ['-C', upstreamRoot, 'rev-parse', 'HEAD'], { encoding: 'utf8' }).trim();
  const pairs = collectMappedPairs({ upstreamRoot, appRoot });
  let identicalCount = 0;
  const localAdaptedFiles = [];
  const newUpstreamFiles = [];
  const localOnlyFiles = [];

  for (const { upstreamRel, localRel } of pairs) {
    const upFile = path.join(upstreamRoot, upstreamRel);
    const locFile = path.join(appRoot, localRel);
    const upExists = fs.existsSync(upFile);
    const locExists = fs.existsSync(locFile);
    if (upExists && !locExists) {
      newUpstreamFiles.push({ upstreamRel, localRel });
    } else if (!upExists && locExists) {
      localOnlyFiles.push({ upstreamRel, localRel });
    } else if (upExists && locExists) {
      if (normLf(fs.readFileSync(upFile)) === normLf(fs.readFileSync(locFile))) {
        identicalCount++;
      } else {
        localAdaptedFiles.push({ upstreamRel, localRel });
      }
    }
  }
  return {
    baseCommit,
    upstreamHead,
    upToDateWithUpstream: baseCommit === upstreamHead && newUpstreamFiles.length === 0,
    totalMappedFiles: pairs.length,
    identicalCount,
    localAdaptedCount: localAdaptedFiles.length,
    localAdaptedFiles,
    newUpstreamFiles,
    localOnlyFiles,
  };
}

export function pullFromUpstream({ upstreamRoot = DEFAULT_UPSTREAM, appRoot = APP_ROOT } = {}) {
  const status = computeSyncStatus({ upstreamRoot, appRoot });
  const { baseCommit, upstreamHead } = status;
  if (!baseCommit) throw new Error('missing_base_commit_in_SOURCE_txt');
  const tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), 'studio-sync-'));
  const merged = [], copied = [], conflicts = [];
  try {
    for (const { upstreamRel, localRel } of collectMappedPairs({ upstreamRoot, appRoot })) {
      const upFile = path.join(upstreamRoot, upstreamRel);
      const locFile = path.join(appRoot, localRel);
      if (!fs.existsSync(upFile)) continue;
      if (!fs.existsSync(locFile)) {
        fs.mkdirSync(path.dirname(locFile), { recursive: true });
        fs.writeFileSync(locFile, normLf(fs.readFileSync(upFile)), 'utf8');
        copied.push(localRel);
        continue;
      }
      let baseText = null;
      try {
        baseText = execFileSync('git', ['-C', upstreamRoot, 'show', `${baseCommit}:${upstreamRel}`], { encoding: 'utf8', stdio: ['ignore', 'pipe', 'ignore'] }).replace(/\r\n/g, '\n');
      } catch { baseText = null; }
      const theirsText = normLf(fs.readFileSync(upFile));
      const oursText = normLf(fs.readFileSync(locFile));
      if (baseText === null || baseText === theirsText || oursText === theirsText) {
        if (baseText !== null && baseText !== theirsText && oursText === baseText) {
          fs.writeFileSync(locFile, theirsText, 'utf8');
          merged.push(localRel);
        }
        continue;
      }
      const oursTmp = path.join(tmpDir, 'ours');
      const baseTmp = path.join(tmpDir, 'base');
      const theirsTmp = path.join(tmpDir, 'theirs');
      fs.writeFileSync(oursTmp, oursText, 'utf8');
      fs.writeFileSync(baseTmp, baseText, 'utf8');
      fs.writeFileSync(theirsTmp, theirsText, 'utf8');
      try {
        execFileSync('git', ['merge-file', oursTmp, baseTmp, theirsTmp], { stdio: 'ignore' });
      } catch {
        conflicts.push(localRel);
      }
      fs.writeFileSync(locFile, fs.readFileSync(oursTmp, 'utf8'), 'utf8');
      merged.push(localRel);
    }
    const subject = execFileSync('git', ['-C', upstreamRoot, 'log', '-1', '--format=%s', upstreamHead], { encoding: 'utf8' }).trim();
    const sourceTxtPath = path.join(appRoot, 'operator', 'SOURCE.txt');
    if (fs.existsSync(sourceTxtPath)) {
      const updated = fs.readFileSync(sourceTxtPath, 'utf8')
        .replace(/^Commit:\s+.*$/m, `Commit:        ${upstreamHead}`)
        .replace(/^Subject:\s+.*$/m, `Subject:       ${subject}`);
      fs.writeFileSync(sourceTxtPath, updated, 'utf8');
    }
    return { baseCommit, upstreamHead, merged, copied, conflicts };
  } finally {
    fs.rmSync(tmpDir, { recursive: true, force: true });
  }
}

export function exportUpstreamPatch({ upstreamRoot = DEFAULT_UPSTREAM, appRoot = APP_ROOT } = {}) {
  const status = computeSyncStatus({ upstreamRoot, appRoot });
  const tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), 'studio-patch-'));
  const chunks = [];
  try {
    for (const { upstreamRel, localRel } of status.localAdaptedFiles) {
      const upFile = path.join(upstreamRoot, upstreamRel);
      const locFile = path.join(appRoot, localRel);
      const aTmp = path.join(tmpDir, 'a');
      const bTmp = path.join(tmpDir, 'b');
      fs.writeFileSync(aTmp, normLf(fs.readFileSync(upFile)), 'utf8');
      fs.writeFileSync(bTmp, normLf(fs.readFileSync(locFile)), 'utf8');
      let rawDiff = '';
      try {
        execFileSync('git', ['diff', '--no-index', '--unified=3', aTmp, bTmp], { encoding: 'utf8', stdio: ['ignore', 'pipe', 'ignore'] });
      } catch (e) {
        rawDiff = String(e.stdout || '');
      }
      if (!rawDiff.trim()) continue;
      const lines = rawDiff.split('\n');
      const rewritten = lines.map(line => {
        if (line.startsWith('diff --git ')) return `diff --git a/${upstreamRel} b/${upstreamRel}`;
        if (line.startsWith('--- ')) return `--- a/${upstreamRel}`;
        if (line.startsWith('+++ ')) return `+++ b/${upstreamRel}`;
        return line;
      }).join('\n');
      chunks.push(rewritten.trimEnd());
    }
    return chunks.join('\n') + (chunks.length ? '\n' : '');
  } finally {
    fs.rmSync(tmpDir, { recursive: true, force: true });
  }
}

function copyDirFiltered(srcDir, dstDir, filterFn) {
  if (!fs.existsSync(srcDir)) return 0;
  let count = 0;
  for (const entry of fs.readdirSync(srcDir, { withFileTypes: true })) {
    const srcPath = path.join(srcDir, entry.name);
    const dstPath = path.join(dstDir, entry.name);
    if (!filterFn(entry.name, srcPath, entry.isDirectory())) continue;
    if (entry.isDirectory()) {
      count += copyDirFiltered(srcPath, dstPath, filterFn);
    } else {
      fs.mkdirSync(path.dirname(dstPath), { recursive: true });
      fs.copyFileSync(srcPath, dstPath);
      count++;
    }
  }
  return count;
}

export function syncVendorStoryAtom({ storyAtomRoot = DEFAULT_STORY_ATOM_UPSTREAM, appRoot = APP_ROOT } = {}) {
  if (!storyAtomRoot || !fs.existsSync(path.join(storyAtomRoot, '.git'))) {
    return { synced: false, reason: 'upstream_not_found', root: storyAtomRoot };
  }
  const head = git(storyAtomRoot, ['rev-parse', 'HEAD']);
  const headDate = git(storyAtomRoot, ['show', '-s', '--format=%cs', head]);
  const vendorDir = path.join(appRoot, 'vendor', 'story-atom');
  const dirs = ['service', 'config', 'skill', 'pregraph', 'skills'];
  let filesCopied = 0;
  for (const d of dirs) {
    const targetSub = path.join(vendorDir, d);
    if (fs.existsSync(targetSub)) fs.rmSync(targetSub, { recursive: true, force: true });
    filesCopied += copyDirFiltered(path.join(storyAtomRoot, d), targetSub, (name) => !name.endsWith('.test.mjs') && !name.endsWith('.test.ts') && name !== 'node_modules' && name !== '.git');
  }
  if (fs.existsSync(path.join(storyAtomRoot, 'package.json'))) {
    fs.mkdirSync(vendorDir, { recursive: true });
    fs.copyFileSync(path.join(storyAtomRoot, 'package.json'), path.join(vendorDir, 'package.json'));
    filesCopied++;
  }
  const sourceTxt = [
    `Story Atom source vendored into apps/morpheus-studio/vendor/story-atom.`,
    `Repository: House-Epoch/story-atom`,
    `Commit:     ${head} (${headDate})`,
    `Included:   service/, config/, skill/, pregraph/, skills/, package.json (tests, docs, display, node_modules omitted)`,
    `Purpose:    Run Story Atom in-process on 127.0.0.1 for Local Studio with zero changes to engine or prompt files.`,
    ``,
  ].join('\n');
  fs.writeFileSync(path.join(vendorDir, 'SOURCE.txt'), sourceTxt, 'utf8');
  return { synced: true, commit: head, date: headDate, filesCopied };
}

export function syncVendorSpatialLang({ spatialRoot = DEFAULT_SPATIALLANG_UPSTREAM, appRoot = APP_ROOT } = {}) {
  if (!spatialRoot || !fs.existsSync(path.join(spatialRoot, '.git'))) {
    return { synced: false, reason: 'upstream_not_found', root: spatialRoot };
  }
  const head = git(spatialRoot, ['rev-parse', 'HEAD']);
  const headDate = git(spatialRoot, ['show', '-s', '--format=%cs', head]);
  const vendorDir = path.join(appRoot, 'vendor', 'spatiallang');
  const dirs = ['dist', 'dist-web', 'src', 'docs', 'public'];
  let filesCopied = 0;
  for (const d of dirs) {
    const targetSub = path.join(vendorDir, d);
    if (fs.existsSync(targetSub)) fs.rmSync(targetSub, { recursive: true, force: true });
    filesCopied += copyDirFiltered(path.join(spatialRoot, d), targetSub, (name) => !name.endsWith('.test.ts') && !name.endsWith('.test.mjs') && name !== 'node_modules' && name !== '.git');
  }
  const rootFiles = ['AGENTS.md', 'package.json', 'tsconfig.json', 'tsconfig.build.json', 'vite.config.ts', 'index.html', 'worlds.json'];
  fs.mkdirSync(vendorDir, { recursive: true });
  for (const f of rootFiles) {
    if (fs.existsSync(path.join(spatialRoot, f))) {
      fs.copyFileSync(path.join(spatialRoot, f), path.join(vendorDir, f));
      filesCopied++;
    }
  }
  const sourceTxt = [
    `SpatialLang source & compiled engine vendored into apps/morpheus-studio/vendor/spatiallang.`,
    `Repository: House-Epoch/SpatialLang`,
    `Commit:     ${head} (${headDate})`,
    `Included:   dist/, dist-web/, src/, docs/, public/, AGENTS.md, package.json, worlds.json`,
    `Purpose:    Run SpatialLang HTTP + MCP + 2D-to-3D viewport service locally inside Local Studio.`,
    ``,
  ].join('\n');
  fs.writeFileSync(path.join(vendorDir, 'SOURCE.txt'), sourceTxt, 'utf8');
  return { synced: true, commit: head, date: headDate, filesCopied };
}

if (process.argv[1] && path.resolve(process.argv[1]) === path.resolve(fileURLToPath(import.meta.url))) {
  const cmd = process.argv[2] || 'status';
  if (cmd === 'status') {
    console.log(JSON.stringify(computeSyncStatus(), null, 2));
  } else if (cmd === 'pull') {
    console.log(JSON.stringify({ ...pullFromUpstream(), storyAtom: syncVendorStoryAtom(), spatialLang: syncVendorSpatialLang() }, null, 2));
  } else if (cmd === 'vendor') {
    console.log(JSON.stringify({ storyAtom: syncVendorStoryAtom(), spatialLang: syncVendorSpatialLang() }, null, 2));
  } else if (cmd === 'export-patch') {
    process.stdout.write(exportUpstreamPatch());
  } else {
    console.error('Usage: node scripts/studio-sync.mjs <status|pull|export-patch>');
    process.exit(1);
  }
}
