// The Python engine behind the studio: where it lives, which interpreter runs
// it, and the one-click setup that gives a fresh install its own environment.
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const { spawn } = require('node:child_process');
const { runJsonProcess } = require('./local-projects.cjs');

const ENGINE_DIR = path.join(os.homedir(), '.morpheuswire', 'engine');

/** Repo checkout in development; bundled `resources/backend` in an installed app. */
function backendRoot({ packaged, resourcesPath, devRoot }) {
  return packaged ? path.join(resourcesPath, 'backend') : devRoot;
}

function enginePython() {
  const exe = process.platform === 'win32'
    ? path.join(ENGINE_DIR, 'Scripts', 'python.exe')
    : path.join(ENGINE_DIR, 'bin', 'python');
  return fs.existsSync(exe) ? exe : null;
}

/** The Python the installer ships beside the backend (resources/python), packages included. */
function bundledPython(root) {
  const exe = path.join(root, '..', 'python', process.platform === 'win32' ? 'python.exe' : 'bin/python3');
  return fs.existsSync(exe) ? exe : null;
}

/** Settings override, then a dev repo venv, then the bundled engine, then the studio's own engine, then PATH. */
function findPython({ settings, root }) {
  const configured = settings?.servers?.pythonPath;
  if (configured && configured !== 'auto' && fs.existsSync(configured)) return configured;
  const repoVenv = path.join(root, '.venv', process.platform === 'win32' ? 'Scripts/python.exe' : 'bin/python');
  if (fs.existsSync(repoVenv)) return repoVenv;
  return bundledPython(root) || enginePython() || 'python';
}

/** Can this interpreter import the engine? Answers in a second or two. */
async function engineStatus({ python, root }) {
  try {
    const result = await runJsonProcess(python, ['-B', '-c',
      'import json, sys; import core.local_project, pipeline.llm.director_chat, pipeline.local_runner; '
      + 'print(json.dumps({"ok": True, "version": sys.version.split()[0]}))'], { cwd: root, timeoutMs: 60000 });
    return { ok: Boolean(result?.ok), python, version: result?.version ?? null, managed: python === enginePython() };
  } catch (error) {
    return { ok: false, python, version: null, managed: python === enginePython(), error: error instanceof Error ? error.message : String(error) };
  }
}

/** Create the studio's own Python environment and install the engine's packages. */
function setupScript(root) {
  const requirements = path.join(root, 'requirements.txt');
  const venvPython = path.join(ENGINE_DIR, 'Scripts', 'python.exe');
  const q = (value) => `'${String(value).replace(/'/g, "''")}'`;
  return [
    "$Host.UI.RawUI.WindowTitle = 'Morpheus - engine setup'",
    "Write-Host 'Setting up the Morpheus engine...' -ForegroundColor Cyan",
    `$engine = ${q(ENGINE_DIR)}`,
    // Prefer the Windows launcher, then any python on PATH.
    "if (Get-Command py -ErrorAction SilentlyContinue) { & py -3 -m venv $engine }",
    "elseif (Get-Command python -ErrorAction SilentlyContinue) { & python -m venv $engine }",
    "else { Write-Host 'Python 3.11+ is required. Install it from python.org, then run setup again.' -ForegroundColor Yellow; Start-Sleep 8; exit 2 }",
    "if ($LASTEXITCODE -ne 0) { Write-Host 'Could not create the engine environment.' -ForegroundColor Yellow; Start-Sleep 8; exit 2 }",
    `& ${q(venvPython)} -m pip install --upgrade pip`,
    `& ${q(venvPython)} -m pip install -r ${q(requirements)}`,
    "if ($LASTEXITCODE -ne 0) { Write-Host 'Package install failed; see above.' -ForegroundColor Yellow; Start-Sleep 8; exit 3 }",
    "Write-Host 'Engine ready. This window closes in a few seconds.' -ForegroundColor Green",
    'Start-Sleep -Seconds 4',
  ].join('\n');
}

function runEngineSetup(root, { spawnProcess = spawn } = {}) {
  if (process.platform !== 'win32') return Promise.reject(new Error('One-click engine setup is available on Windows.'));
  fs.mkdirSync(path.dirname(ENGINE_DIR), { recursive: true });
  const encoded = Buffer.from(setupScript(root), 'utf16le').toString('base64');
  return new Promise((resolve, reject) => {
    const child = spawnProcess('powershell.exe', ['-NoLogo', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-EncodedCommand', encoded],
      { detached: true, windowsHide: false, stdio: 'ignore' });
    child.once('error', (error) => reject(new Error(`Engine setup could not start: ${error.message}`)));
    child.once('exit', (code) => resolve({ ok: code === 0, exitCode: code }));
  });
}

/**
 * New projects need a writable home; an installed app never writes into its own folder.
 * On Windows this is always the local profile's Documents (C:\Users\<name>\Documents), built
 * from the profile folder, never the shell's Documents: OneDrive folder backup redirects that
 * into OneDrive, which marks the folders it syncs read-only and holds files mid-upload, so
 * project writes there fail with "Access is denied".
 */
function defaultProjectsDir({ packaged, documentsPath, platform = process.platform, homeDir = os.homedir() }) {
  if (!packaged) return null;
  if (platform === 'win32') return path.win32.join(homeDir, 'Documents', 'Morpheus Projects');
  return path.posix.join(documentsPath, 'Morpheus Projects');
}

module.exports = { ENGINE_DIR, backendRoot, bundledPython, enginePython, findPython, engineStatus, setupScript, runEngineSetup, defaultProjectsDir };
