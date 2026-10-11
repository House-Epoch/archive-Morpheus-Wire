// One-click CLI setup: install or update a supported CLI with its vendor's own
// command, then start its browser sign-in. Runs in a visible PowerShell window
// so installer prompts and device codes stay in front of the person. Only the
// fixed recipes below can run; nothing from the renderer becomes a command.
const { spawn } = require('node:child_process');

const RECIPES = {
  claude: {
    label: 'Claude Code',
    install: 'irm https://claude.ai/install.ps1 | iex',
    update: 'claude update',
    login: 'claude auth login',
  },
  codex: {
    label: 'Codex',
    install: 'npm install -g @openai/codex@latest',
    update: 'npm install -g @openai/codex@latest',
    login: 'codex login',
  },
  agy: { label: 'Gemini CLI (Antigravity)', install: null, update: 'agy update', login: 'agy' },
  grok: { label: 'Grok CLI', install: null, update: 'grok update', login: 'grok login' },
  kimi: { label: 'Kimi Code', install: null, update: 'kimi upgrade', login: 'kimi login' },
  higgsfield: {
    label: 'Higgsfield CLI',
    install: 'npm install -g @higgsfield/cli@latest',
    update: 'npm install -g @higgsfield/cli@latest',
    login: 'higgsfield auth login',
  },
};

function recipeSummary() {
  return Object.fromEntries(Object.entries(RECIPES).map(([id, r]) => [id, {
    label: r.label, canInstall: Boolean(r.install), canUpdate: Boolean(r.update), canLogin: Boolean(r.login),
  }]));
}

/** Build the PowerShell script for one setup run. `step` is install | update | login. */
function setupScript(id, step) {
  const recipe = RECIPES[id];
  if (!recipe) throw new Error('Unknown CLI.');
  const first = step === 'install' ? recipe.install : step === 'update' ? recipe.update : null;
  if (step !== 'login' && !first) throw new Error(`${recipe.label} has to be installed from its vendor first.`);
  const lines = [
    "$Host.UI.RawUI.WindowTitle = 'Morpheus - " + recipe.label + " setup'",
    "$ErrorActionPreference = 'Continue'",
  ];
  if (first) {
    lines.push(
      `Write-Host '${step === 'install' ? 'Installing' : 'Updating'} ${recipe.label}...' -ForegroundColor Cyan`,
      first,
      "if (-not $?) { Write-Host 'The install step reported a problem; trying sign-in anyway.' -ForegroundColor Yellow }",
      // A fresh install changes PATH; reload it so the sign-in step finds the CLI.
      "$env:Path = [Environment]::GetEnvironmentVariable('Path','Machine') + ';' + [Environment]::GetEnvironmentVariable('Path','User')",
    );
  }
  if (recipe.login) {
    lines.push(
      `Write-Host 'Signing in to ${recipe.label} - finish in your browser.' -ForegroundColor Cyan`,
      recipe.login,
    );
  }
  lines.push("Write-Host 'Done. This window closes in a few seconds.' -ForegroundColor Green", 'Start-Sleep -Seconds 4');
  return lines.join('\n');
}

function encode(script) {
  return Buffer.from(script, 'utf16le').toString('base64');
}

/**
 * Run a setup step in its own console window and resolve when it closes.
 * `step` is 'install', 'update' or 'login'.
 */
function runSetup(id, step, { spawnProcess = spawn, timeoutMs = 20 * 60 * 1000 } = {}) {
  if (process.platform !== 'win32') return Promise.reject(new Error('One-click setup is available on Windows.'));
  if (!['install', 'update', 'login'].includes(step)) return Promise.reject(new Error('Unknown setup step.'));
  let script;
  try { script = setupScript(id, step); } catch (error) { return Promise.reject(error); }
  return new Promise((resolve, reject) => {
    // detached + not hidden gives the shell its own visible console window.
    const child = spawnProcess('powershell.exe', ['-NoLogo', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-EncodedCommand', encode(script)],
      { detached: true, windowsHide: false, stdio: 'ignore' });
    const timer = setTimeout(() => resolve({ ok: false, id, step, timedOut: true }), timeoutMs);
    child.once('error', (error) => { clearTimeout(timer); reject(new Error(`Setup could not start: ${error.message}`)); });
    child.once('exit', (code) => { clearTimeout(timer); resolve({ ok: code === 0, id, step, exitCode: code }); });
  });
}

module.exports = { RECIPES, recipeSummary, setupScript, runSetup };
