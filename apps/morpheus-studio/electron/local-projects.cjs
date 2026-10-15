// Bounded local reads and identity/containment checks. No Electron dependency.
const fs = require('node:fs');
const path = require('node:path');
const { spawn } = require('node:child_process');

// Every engine process still running, so a restart or quit can stop them all.
const liveProcesses = new Set();

/** Stop a process and everything it started (engine runs spawn CLIs of their own). */
function stopProcessTree(proc) {
  if (!proc?.pid || proc.exitCode !== null || proc.signalCode !== null) return Promise.resolve();
  if (process.platform !== 'win32') { proc.kill('SIGTERM'); return Promise.resolve(); }
  return new Promise((resolve) => {
    const killer = spawn('taskkill', ['/PID', String(proc.pid), '/T', '/F'], { windowsHide: true, stdio: 'ignore' });
    killer.once('error', () => resolve());
    killer.once('close', () => resolve());
  });
}

/** Stop every engine process started through runJsonProcess. */
function stopAllProcesses() {
  return Promise.allSettled([...liveProcesses].map(stopProcessTree));
}

function runJsonProcess(python, args, options = {}) {
  const { cwd, spawnProcess = spawn, timeoutMs = 30000,
    maxStdoutBytes = 16 * 1024 * 1024, maxStderrBytes = 64 * 1024, input, env } = options;
  return new Promise((resolve, reject) => {
    let process;
    let timer;
    let settled = false;
    let stdoutBytes = 0;
    let stderrBytes = 0;
    const stdout = [];
    const finish = (error, value) => {
      if (settled) return;
      settled = true;
      clearTimeout(timer);
      if (error) reject(error); else resolve(value);
    };
    const stop = (message) => {
      finish(new Error(message));
      process?.kill();
    };
    try {
      process = spawnProcess(python, args, {
        cwd, shell: false, windowsHide: true,
        env: { ...global.process.env, PYTHONIOENCODING: 'utf-8', PYTHONDONTWRITEBYTECODE: '1', ...(env || {}) },
      });
      liveProcesses.add(process);
      timer = setTimeout(() => stop('Local project read timed out.'), timeoutMs);
      process.on('error', () => { liveProcesses.delete(process); finish(new Error('The local Python runtime could not start.')); });
      if (input !== undefined) {
        process.stdin.on('error', () => stop('Local project input could not be sent.'));
        process.stdin.end(input, 'utf8');
      }
      process.stdout.on('data', data => {
        stdoutBytes += data.length;
        if (stdoutBytes > maxStdoutBytes) return stop('Local project response exceeded the read limit.');
        stdout.push(Buffer.from(data));
      });
      process.stderr.on('data', data => {
        stderrBytes += data.length;
        if (stderrBytes > maxStderrBytes) stop('Local project diagnostics exceeded the read limit.');
      });
      process.on('close', code => {
        liveProcesses.delete(process);
        if (settled) return;
        const outText = Buffer.concat(stdout).toString('utf8').trim();
        if (outText) {
          try { return finish(null, JSON.parse(outText)); }
          catch {}
        }
        if (code !== 0) return finish(new Error('Local project recall failed. Existing files were not reinitialized.'));
        finish(new Error('Local project recall returned invalid data.'));
      });
    } catch {
      finish(new Error('The local Python runtime could not start.'));
    }
  });
}

function verifiedWorkspace(inspection, snapshot) {
  if (inspection?.outcome !== 'ok' || typeof inspection.path !== 'string' ||
      typeof inspection.identity?.projectId !== 'string' ||
      !snapshot?.project || snapshot.project.id !== inspection.identity.projectId) {
    throw new Error('Workspace identity does not match the selected project.');
  }
  return { ...snapshot, project: {
    ...snapshot.project, id: inspection.identity.projectId,
    name: inspection.display.name, localPath: inspection.path,
  } };
}

function registerVerifiedProject(activeDirs, inspection) {
  if (inspection?.outcome !== 'ok' || typeof inspection.identity?.projectId !== 'string' ||
      !inspection.identity.projectId || typeof inspection.path !== 'string') {
    throw new Error('Only an inspected existing project can be registered.');
  }
  const root = fs.realpathSync(inspection.path);
  if (!fs.statSync(root).isDirectory()) throw new Error('Project root is not a directory.');
  const aliases = new Set([root, inspection.identity.projectId, path.basename(root)]);
  if (inspection.identity.legacyProjectId) aliases.add(inspection.identity.legacyProjectId);
  // Check every alias before adding any. The basename serves existing file URLs;
  // it never replaces the canonical project ID.
  for (const alias of aliases) {
    const existing = activeDirs.get(alias);
    if (existing && path.relative(existing, root) !== '') {
      throw new Error('Another local folder already uses this project identity or media alias.');
    }
  }
  for (const alias of aliases) activeDirs.set(alias, root);
  return root;
}

function containedProjectFile(projectDir, relativePath) {
  if (typeof relativePath !== 'string' || !relativePath || /[\\:\u0000-\u001f\u007f]/.test(relativePath) ||
      path.isAbsolute(relativePath) || relativePath.split('/').some(p => !p || p === '.' || p === '..')) return null;
  try {
    const root = fs.realpathSync(projectDir);
    const target = fs.realpathSync(path.join(root, ...relativePath.split('/')));
    const relative = path.relative(root, target);
    if (!relative || path.isAbsolute(relative) || relative === '..' || relative.startsWith('..' + path.sep)) return null;
    return fs.statSync(target).isFile() ? target : null;
  } catch {
    return null;
  }
}

function localMediaFile(activeDirs, url) {
  try {
    new URL(url); // Validate the URL, but do not normalize dot segments before checking them.
    const rawPath = url.match(/^https?:\/\/[^/?#]+([^?#]*)/)?.[1];
    if (!rawPath) return null;
    const match = rawPath.match(/^\/api\/projects\/([^/]+)\/(?:file|thumbnail)\/(.+)$/);
    if (match) {
      const root = activeDirs.get(decodeURIComponent(match[1]));
      return root ? containedProjectFile(root, decodeURIComponent(match[2])) : null;
    }
    const cover = rawPath.match(/^\/bridge\/projects\/([^/]+)\/cover$/);
    if (cover) {
      const root = activeDirs.get(decodeURIComponent(cover[1]));
      if (root) return containedProjectFile(root, 'project_cover.png') ||
        containedProjectFile(root, 'reports/project_cover.png');
    }
  } catch { /* Invalid URL/encoding is not a local file. */ }
  return null;
}

module.exports = { runJsonProcess, stopProcessTree, stopAllProcesses, verifiedWorkspace, registerVerifiedProject, containedProjectFile, localMediaFile };
