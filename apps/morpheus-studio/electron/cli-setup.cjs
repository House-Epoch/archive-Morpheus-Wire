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
    // A long-lived subscription token; the studio saves it so Claude stays signed in.
    token: 'claude setup-token',
  },
  codex: {
    label: 'Codex',
    install: 'npm install -g @openai/codex@latest',
    update: 'npm install -g @openai/codex@latest',
    login: 'codex login',
  },
  agy: {
    label: 'Gemini CLI (Antigravity)',
    install: 'if (Test-Path "$env:LOCALAPPDATA\\agy\\bin\\agy.exe") { & "$env:LOCALAPPDATA\\agy\\bin\\agy.exe" install; & "$env:LOCALAPPDATA\\agy\\bin\\agy.exe" update } else { npm install -g @google/gemini-cli@latest }',
    update: 'if (Test-Path "$env:LOCALAPPDATA\\agy\\bin\\agy.exe") { & "$env:LOCALAPPDATA\\agy\\bin\\agy.exe" update } else { agy update }',
    login: 'agy',
  },
  grok: {
    label: 'Grok CLI',
    install: 'if (Test-Path "$HOME\\.grok\\bin\\grok.exe") { & "$HOME\\.grok\\bin\\grok.exe" update } elseif (Get-Command bash -ErrorAction SilentlyContinue) { curl.exe -fsSL https://x.ai/cli/install.sh | bash } else { irm https://x.ai/cli/install.ps1 | iex }',
    update: 'if (Test-Path "$HOME\\.grok\\bin\\grok.exe") { & "$HOME\\.grok\\bin\\grok.exe" update } else { grok update }',
    login: 'grok login --oauth 2>&1 | ForEach-Object { Write-Host $_; if (-not $grokBrowserOpened -and "$_" -match "(https://auth\\.x\\.ai/\\S+)") { $grokBrowserOpened = $true; Start-Process $Matches[1] } }',
  },
  kimi: {
    label: 'Kimi Code',
    install: 'if (Test-Path "$HOME\\.kimi-code\\bin\\kimi.exe") { & "$HOME\\.kimi-code\\bin\\kimi.exe" upgrade -y } elseif (Get-Command uv -ErrorAction SilentlyContinue) { uv tool install --upgrade kimi-cli } else { irm https://code.kimi.com/install.ps1 | iex }',
    update: 'if (Test-Path "$HOME\\.kimi-code\\bin\\kimi.exe") { & "$HOME\\.kimi-code\\bin\\kimi.exe" upgrade -y } else { kimi upgrade -y }',
    login: 'kimi login --region global',
  },
  higgsfield: {
    label: 'Higgsfield CLI',
    install: 'npm install -g @higgsfield/cli@latest',
    update: 'npm install -g @higgsfield/cli@latest',
    login: 'higgsfield auth login',
  },
};

const USER_CLI_BINS = '"$HOME\\.local\\bin;$HOME\\.grok\\bin;$HOME\\.kimi-code\\bin;$HOME\\.kimi\\bin;$env:APPDATA\\npm;$env:LOCALAPPDATA\\agy\\bin"';

// Codex, Higgsfield and the Gemini CLI install through npm. A fresh machine may have no Node.js:
// install the LTS with winget first, then reload PATH so npm is found in the same window.
const NODE_PREREQUISITE = [
  "if (-not (Get-Command npm -ErrorAction SilentlyContinue)) {",
  "  Write-Host 'Installing Node.js LTS (needed to install this CLI)...' -ForegroundColor Cyan",
  "  if (Get-Command winget -ErrorAction SilentlyContinue) { winget install -e --id OpenJS.NodeJS.LTS --accept-package-agreements --accept-source-agreements }",
  "  else { Write-Host 'Install Node.js LTS from https://nodejs.org, then press Install again.' -ForegroundColor Yellow }",
  "  $env:Path = [Environment]::GetEnvironmentVariable('Path','Machine') + ';' + [Environment]::GetEnvironmentVariable('Path','User')",
  "}",
].join('\n');

function recipeSummary() {
  return Object.fromEntries(Object.entries(RECIPES).map(([id, r]) => [id, {
    label: r.label, canInstall: Boolean(r.install), canUpdate: Boolean(r.update), canLogin: Boolean(r.login), canToken: Boolean(r.token),
  }]));
}

/** Build the PowerShell script for one setup run. `step` is install | update | login | token. */
function setupScript(id, step) {
  const recipe = RECIPES[id];
  if (!recipe) throw new Error('Unknown CLI.');
  if (step === 'token') {
    if (!recipe.token) throw new Error(`${recipe.label} has no long-lived token.`);
    return [
      "$Host.UI.RawUI.WindowTitle = 'Morpheus - " + recipe.label + " token'",
      `$env:Path = ${USER_CLI_BINS} + ';' + $env:Path`,
      `Write-Host 'Creating a long-lived ${recipe.label} token - finish in your browser.' -ForegroundColor Cyan`,
      recipe.token,
      "Write-Host ''",
      "Write-Host 'Copy the token above into Morpheus Settings > Models, then press Enter to close.' -ForegroundColor Green",
      "[void](Read-Host)",
    ].join('\n');
  }
  const first = step === 'install' ? recipe.install : step === 'update' ? recipe.update : null;
  if (step !== 'login' && !first) throw new Error(`${recipe.label} has to be installed from its vendor first.`);
  const lines = [
    "$Host.UI.RawUI.WindowTitle = 'Morpheus - " + recipe.label + " setup'",
    "$ErrorActionPreference = 'Continue'",
    `$env:Path = ${USER_CLI_BINS} + ';' + $env:Path`,
  ];
  if (first) {
    if (/\bnpm\b/.test(first)) lines.push(NODE_PREREQUISITE);
    lines.push(
      `Write-Host '${step === 'install' ? 'Installing' : 'Updating'} ${recipe.label}...' -ForegroundColor Cyan`,
      first,
      "if (-not $?) { Write-Host 'The install step reported a problem; trying sign-in anyway.' -ForegroundColor Yellow }",
      // A fresh install changes PATH; reload it so the sign-in step finds the CLI.
      `$env:Path = ${USER_CLI_BINS} + ';' + [Environment]::GetEnvironmentVariable('Path','Machine') + ';' + [Environment]::GetEnvironmentVariable('Path','User')`,
    );
  } else {
    lines.push(
      `$env:Path = ${USER_CLI_BINS} + ';' + [Environment]::GetEnvironmentVariable('Path','Machine') + ';' + [Environment]::GetEnvironmentVariable('Path','User')`,
    );
  }
  if (id === 'kimi') {
    lines.push(
      'if (Test-Path "$HOME\\.kimi-code\\config.toml") { (Get-Content "$HOME\\.kimi-code\\config.toml" -Raw).Replace("max_retries_per_step","max_attempts_per_step") | Set-Content "$HOME\\.kimi-code\\config.toml" -NoNewline }',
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

// Variables a Claude Code session leaves behind when it starts the studio. A CLI
// that inherits them borrows that session's sign-in, which stops working the
// moment the session ends; every CLI must run as the person instead.
const HOST_SESSION = /^(CLAUDECODE|CLAUDE_CODE_(?!OAUTH_TOKEN$)\w+|CLAUDE_AGENT_SDK\w*|CLAUDE_PID|CLAUDE_EFFORT|CLAUDE_PREVIEW\w*)$/;

function userEnv(env = process.env) {
  const out = { ...env };
  const leaked = 'CLAUDECODE' in out || 'CLAUDE_CODE_SESSION_ID' in out;
  for (const key of Object.keys(out)) if (HOST_SESSION.test(key)) delete out[key];
  if (leaked) delete out.ANTHROPIC_BASE_URL;
  return out;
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
  if (!['install', 'update', 'login', 'token'].includes(step)) return Promise.reject(new Error('Unknown setup step.'));
  let script;
  try { script = setupScript(id, step); } catch (error) { return Promise.reject(error); }
  return new Promise((resolve, reject) => {
    // detached + not hidden gives the shell its own visible console window.
    const child = spawnProcess('powershell.exe', ['-NoLogo', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-EncodedCommand', encode(script)],
      { detached: true, windowsHide: false, stdio: 'ignore', env: userEnv() });
    const timer = setTimeout(() => resolve({ ok: false, id, step, timedOut: true }), timeoutMs);
    child.once('error', (error) => { clearTimeout(timer); reject(new Error(`Setup could not start: ${error.message}`)); });
    child.once('exit', (code) => { clearTimeout(timer); resolve({ ok: code === 0, id, step, exitCode: code }); });
  });
}

/** Open a setup step in its own console and return the process without waiting. */
function openSetupWindow(id, step, { spawnProcess = spawn } = {}) {
  if (process.platform !== 'win32') throw new Error('One-click setup is available on Windows.');
  const script = setupScript(id, step);
  return spawnProcess('powershell.exe', ['-NoLogo', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-EncodedCommand', encode(script)],
    { detached: true, windowsHide: false, stdio: 'ignore', env: userEnv() });
}

module.exports = { RECIPES, recipeSummary, setupScript, runSetup, openSetupWindow, userEnv };
