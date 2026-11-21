// Clean, fast in-place updater for an already-installed Local Studio.
// Preserves ~/.morpheuswire/*.sqlite3, Connect Morpheus tokens, and ~/Morpheus Studio projects.
//   node scripts/studio-update.mjs status  -> check if local-studio or upstream Web Studio has updates
//   node scripts/studio-update.mjs apply   -> pull updates, sync upstream if present, install deps if lockfile changed, rebuild dist
import crypto from 'node:crypto';
import { execFileSync } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { computeSyncStatus, pullFromUpstream, DEFAULT_UPSTREAM as SYNC_DEFAULT_UPSTREAM, syncVendorStoryAtom, syncVendorSpatialLang } from './studio-sync.mjs';

const APP_ROOT = path.resolve(fileURLToPath(new URL('..', import.meta.url)));
const DEFAULT_REPO_ROOT = path.resolve(APP_ROOT, '../..');
const DEFAULT_UPSTREAM = SYNC_DEFAULT_UPSTREAM;

function git(cwd, args, timeout = 15_000) {
  return execFileSync('git', ['-C', cwd, ...args], {
    encoding: 'utf8',
    stdio: ['ignore', 'pipe', 'pipe'],
    timeout,
  }).trim();
}

function fileSha256(filePath) {
  if (!fs.existsSync(filePath)) return null;
  return crypto.createHash('sha256').update(fs.readFileSync(filePath)).digest('hex');
}

export function checkUpdateStatus({
  repoRoot = DEFAULT_REPO_ROOT,
  appRoot = APP_ROOT,
  upstreamRoot = DEFAULT_UPSTREAM,
  fetchRemote = true,
} = {}) {
  const hasGit = fs.existsSync(path.join(repoRoot, '.git'));
  const pkgPath = path.join(appRoot, 'package.json');
  const version = fs.existsSync(pkgPath) ? JSON.parse(fs.readFileSync(pkgPath, 'utf8')).version : null;

  if (!hasGit) {
    return {
      ok: true,
      mode: 'packaged',
      version,
      upToDate: true,
      commitsBehind: 0,
      commitsAhead: 0,
      currentCommit: null,
      latestCommit: null,
      latestSubject: null,
      upstreamStudio: null,
    };
  }

  let fetchError = null;
  if (fetchRemote) {
    try {
      git(repoRoot, ['fetch', 'origin', '--quiet'], 12_000);
    } catch (e) {
      fetchError = e.message;
    }
  }

  const branch = (() => {
    try { return git(repoRoot, ['rev-parse', '--abbrev-ref', 'HEAD']); } catch { return 'main'; }
  })();
  const currentCommit = git(repoRoot, ['rev-parse', 'HEAD']);
  const targetRef = (() => {
    try {
      git(repoRoot, ['rev-parse', '--verify', `origin/${branch}`]);
      return `origin/${branch}`;
    } catch {
      try {
        git(repoRoot, ['rev-parse', '--verify', 'origin/main']);
        return 'origin/main';
      } catch {
        return 'HEAD';
      }
    }
  })();

  const latestCommit = git(repoRoot, ['rev-parse', targetRef]);
  const latestSubject = git(repoRoot, ['log', '-1', '--format=%s', targetRef]);
  const commitsBehind = Number(git(repoRoot, ['rev-list', '--count', `HEAD..${targetRef}`])) || 0;
  const commitsAhead = Number(git(repoRoot, ['rev-list', '--count', `${targetRef}..HEAD`])) || 0;

  let upstreamStudio = null;
  if (upstreamRoot && fs.existsSync(path.join(upstreamRoot, '.git'))) {
    if (fetchRemote) {
      try { git(upstreamRoot, ['fetch', 'origin', '--quiet'], 12_000); } catch { /* offline ok */ }
    }
    try {
      const sync = computeSyncStatus({ upstreamRoot, appRoot });
      upstreamStudio = {
        baseCommit: sync.baseCommit,
        upstreamHead: sync.upstreamHead,
        upToDateWithUpstream: sync.upToDateWithUpstream,
        newUpstreamFilesCount: sync.newUpstreamFiles.length,
      };
    } catch {
      upstreamStudio = null;
    }
  }

  const upToDate = commitsBehind === 0 && (!upstreamStudio || upstreamStudio.upToDateWithUpstream);
  return {
    ok: true,
    mode: 'git',
    version,
    branch,
    targetRef,
    currentCommit,
    latestCommit,
    latestSubject,
    commitsBehind,
    commitsAhead,
    upToDate,
    upstreamStudio,
    ...(fetchError ? { fetchError } : {}),
  };
}

export function applyUpdate({
  repoRoot = DEFAULT_REPO_ROOT,
  appRoot = APP_ROOT,
  upstreamRoot = DEFAULT_UPSTREAM,
  pullUpstream = true,
  buildUi = true,
  forceBuildUi = false,
} = {}) {
  const hasGit = fs.existsSync(path.join(repoRoot, '.git'));
  if (!hasGit) {
    return {
      ok: false,
      error: 'packaged_install_use_installer',
      message: 'This is a packaged build without a git checkout. Run the latest Morpheus-Wire-Setup.exe installer to update in place.',
    };
  }

  const lockPath = path.join(appRoot, 'package-lock.json');
  const beforeCommit = git(repoRoot, ['rev-parse', 'HEAD']);
  const beforeLockHash = fileSha256(lockPath);

  const statusBefore = checkUpdateStatus({ repoRoot, appRoot, upstreamRoot, fetchRemote: true });
  if (statusBefore.commitsBehind > 0) {
    git(repoRoot, ['merge', '--ff-only', statusBefore.targetRef], 30_000);
  }

  let studioSyncResult = null;
  if (pullUpstream && upstreamRoot && fs.existsSync(path.join(upstreamRoot, '.git'))) {
    try {
      git(upstreamRoot, ['pull', '--ff-only'], 20_000);
    } catch { /* keep current upstream worktree if offline */ }
    const syncStatus = computeSyncStatus({ upstreamRoot, appRoot });
    if (!syncStatus.upToDateWithUpstream) {
      studioSyncResult = pullFromUpstream({ upstreamRoot, appRoot });
    }
  }

  const afterCommit = git(repoRoot, ['rev-parse', 'HEAD']);
  const afterLockHash = fileSha256(lockPath);
  const codeChanged = beforeCommit !== afterCommit || Boolean(studioSyncResult);

  let npmInstalled = false;
  if (beforeLockHash !== afterLockHash) {
    const npmCmd = process.platform === 'win32' ? 'npm.cmd' : 'npm';
    execFileSync(npmCmd, ['install', '--no-audit', '--no-fund'], {
      shell: process.platform === 'win32', // Node refuses to spawn .cmd files without a shell (EINVAL).
      cwd: appRoot,
      stdio: 'inherit',
      timeout: 180_000,
    });
    npmInstalled = true;
  }

  let uiBuilt = false;
  const distIndex = path.join(appRoot, 'dist', 'index.html');
  if (buildUi && (codeChanged || forceBuildUi || !fs.existsSync(distIndex))) {
    const npmCmd = process.platform === 'win32' ? 'npm.cmd' : 'npm';
    execFileSync(npmCmd, ['run', 'build:web'], {
      shell: process.platform === 'win32',
      cwd: appRoot,
      env: { ...process.env, MORPHEUS_VITE_BASE: './' },
      stdio: 'inherit',
      timeout: 180_000,
    });
    uiBuilt = true;
  }

  return {
    ok: true,
    updated: codeChanged,
    beforeCommit,
    afterCommit,
    npmInstalled,
    uiBuilt,
    studioSyncResult,
  };
}

if (process.argv[1] && path.resolve(process.argv[1]) === path.resolve(fileURLToPath(import.meta.url))) {
  const cmd = process.argv[2] || 'apply';
  if (cmd === 'status' || cmd === 'check') {
    console.log(JSON.stringify(checkUpdateStatus(), null, 2));
  } else if (cmd === 'apply' || cmd === 'install') {
    const forceBuildUi = process.argv.includes('--build');
    console.log(JSON.stringify(applyUpdate({ forceBuildUi }), null, 2));
  } else {
    console.error('Usage: node scripts/studio-update.mjs <status|apply> [--build]');
    process.exit(1);
  }
}
