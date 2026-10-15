// One-click CLI setup on Windows, run in an invisible native CMD terminal:
//   1. download / update the CLI with its vendor's command (Node.js LTS first for npm CLIs)
//   2. verify the binary really exists, and persist its folder on the user PATH
//   3. run the CLI's own browser sign-in, opening the sign-in page it prints
// Each run is written to temporary .cmd files: `cmd /c` only executes the first line of
// a multi-line argument, and a .cmd that calls another .cmd without `call` never returns.
// Only the fixed recipes below can run; nothing from the renderer becomes a command.
const { spawn, spawnSync } = require('node:child_process');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');

let electronShell = null;
try {
  electronShell = require('electron').shell;
} catch {
  // Outside the Electron runtime (node tests, the standalone dev server)
}

const HOME = os.homedir();
const APPDATA = process.env.APPDATA || path.join(HOME, 'AppData', 'Roaming');
const LOCALAPPDATA = process.env.LOCALAPPDATA || path.join(HOME, 'AppData', 'Local');
const NPM_DIR = path.join(APPDATA, 'npm');
const NODE_DIR = path.join(process.env.ProgramFiles || 'C:\\Program Files', 'nodejs');
const USER_NODE_DIR = path.join(LOCALAPPDATA, 'Programs', 'nodejs');
const LOCAL_BIN = path.join(HOME, '.local', 'bin');

/** installer/deps/prepare-deps.cmd: shipped in resources/deps, or in the repo during development. */
function depsScript() {
  const candidates = [
    process.resourcesPath && path.join(process.resourcesPath, 'deps', 'prepare-deps.cmd'),
    path.join(__dirname, '..', 'installer', 'deps', 'prepare-deps.cmd'),
  ].filter(Boolean);
  return candidates.find((p) => fs.existsSync(p)) || candidates.at(-1);
}

// Vendors that publish only a PowerShell installer are still launched from the CMD script.
const vendorPs1 = (url) => `powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -Command "irm ${url} | iex"`;

const RECIPES = {
  claude: {
    label: 'Claude Code',
    bin: 'claude',
    dirs: [LOCAL_BIN],
    install: 'curl -fsSL https://claude.ai/install.cmd -o install.cmd && install.cmd && del install.cmd',
    update: 'claude update',
    launch: 'claude --dangerously-skip-permissions',
    login: 'claude auth login',
    // A long-lived subscription token; the studio saves it so Claude stays signed in.
    token: 'claude setup-token',
  },
  codex: {
    label: 'Codex',
    bin: 'codex',
    node: true,
    dirs: [NPM_DIR, USER_NODE_DIR, LOCAL_BIN],
    install: 'npm install -g @openai/codex@latest',
    update: 'npm install -g @openai/codex@latest',
    launch: 'codex --sandbox danger-full-access',
    login: 'codex login',
  },
  agy: {
    label: 'Gemini CLI (Antigravity)',
    bin: 'agy',
    node: true,
    dirs: [path.join(LOCALAPPDATA, 'agy', 'bin'), path.join(HOME, '.gemini', 'antigravity', 'bin'), NPM_DIR, USER_NODE_DIR],
    install: 'npm install -g @google/gemini-cli@latest',
    update: 'npm install -g @google/gemini-cli@latest',
    launch: 'agy',
    login: 'agy',
  },
  grok: {
    label: 'Grok CLI',
    bin: 'grok',
    dirs: [path.join(HOME, '.grok', 'bin')],
    // x.ai publishes no install.cmd (404); its PowerShell installer is the only Windows route.
    install: vendorPs1('https://x.ai/cli/install.ps1'),
    update: 'grok update',
    launch: 'grok',
    login: 'grok login --oauth',
    // auth.x.ai can end on "Copy the code below into Grok Build"; the studio takes it instead.
    pasteCode: true,
  },
  kimi: {
    label: 'Kimi Code',
    bin: 'kimi',
    dirs: [path.join(HOME, '.kimi-code', 'bin'), LOCAL_BIN, path.join(HOME, '.kimi', 'bin')],
    // code.kimi.com/install.cmd serves a bash script, so CMD cannot run it.
    install: `where uv >nul 2>nul && uv tool install --upgrade kimi-cli || ${vendorPs1('https://code.kimi.com/install.ps1')}`,
    update: 'kimi upgrade -y',
    launch: 'kimi --yolo',
    login: 'kimi login --region global',
  },
  higgsfield: {
    label: 'Higgsfield CLI',
    bin: 'higgsfield',
    node: true,
    dirs: [NPM_DIR, USER_NODE_DIR],
    install: 'npm install -g @higgsfield/cli@latest',
    update: 'npm install -g @higgsfield/cli@latest',
    launch: 'higgsfield',
    login: 'higgsfield auth login',
  },
};

// Every folder a supported CLI installs its launcher into.
const USER_CLI_DIRS = [...new Set(Object.values(RECIPES).flatMap((r) => r.dirs))];

function userCliBinsCmd() {
  return USER_CLI_DIRS.join(';');
}

const normalizeDir = (dir) => expandEnv(dir).trim().replace(/[\\/]+$/, '').toLowerCase();

function expandEnv(value, env = process.env) {
  return String(value).replace(/%([^%]+)%/g, (whole, name) => {
    const key = Object.keys(env).find((k) => k.toLowerCase() === name.toLowerCase());
    return key ? env[key] : whole;
  });
}

function splitPath(value) {
  return String(value || '').split(';').map((p) => p.trim()).filter(Boolean);
}

/** The PATH key of an env object: Windows spells it `Path`, and a copied env keeps that case. */
function pathKey(env) {
  return Object.keys(env).find((k) => k.toLowerCase() === 'path') || 'PATH';
}

function prependPath(env, dirs) {
  const key = pathKey(env);
  const current = splitPath(env[key]);
  const have = new Set(current.map(normalizeDir));
  const add = dirs.filter((d) => !have.has(normalizeDir(d)));
  if (add.length) env[key] = [...add, ...current].join(';');
  return env;
}

const runSyncDefault = (cmd, args, options = {}) => spawnSync(cmd, args, { encoding: 'utf8', windowsHide: true, timeout: 10000, ...options });

/** Read a PATH value from the registry with reg.exe. Returns { value, type } (value unexpanded). */
function readRegistryPath(key, { runSync = runSyncDefault } = {}) {
  const res = runSync('reg.exe', ['query', key, '/v', 'Path']);
  const match = res && res.status === 0 && /^\s*Path\s+(REG_EXPAND_SZ|REG_SZ)\s+(.*)$/im.exec(res.stdout || '');
  return match ? { value: match[2].trim(), type: match[1].toUpperCase() } : { value: '', type: 'REG_EXPAND_SZ' };
}

/** The PATH a freshly opened CMD window would get: machine PATH, then user PATH, both expanded. */
function freshWindowsPath(options = {}) {
  const machine = readRegistryPath('HKLM\\SYSTEM\\CurrentControlSet\\Control\\Session Manager\\Environment', options).value;
  const user = readRegistryPath('HKCU\\Environment', options).value;
  return [...splitPath(machine), ...splitPath(user)].map((p) => expandEnv(p)).join(';');
}

/**
 * Persist `dirs` on the user PATH (HKCU\Environment\Path) with the native reg.exe and setx,
 * so every CMD window opened afterwards finds the CLI. Existing entries keep their order and
 * spelling; only folders that exist and are missing are appended. Returns the added folders.
 */
function ensureWindowsUserPath(dirs = USER_CLI_DIRS, { runSync = runSyncDefault, exists = fs.existsSync } = {}) {
  if (process.platform !== 'win32') return [];
  const wanted = [...new Set(dirs)].filter((d) => exists(d));
  prependPath(process.env, wanted);

  const { value, type } = readRegistryPath('HKCU\\Environment', { runSync });
  const entries = splitPath(value);
  const have = new Set(entries.map(normalizeDir));
  const missing = wanted.filter((d) => !have.has(normalizeDir(d)));
  if (!missing.length) return [];

  const updated = [...entries, ...missing].join(';');
  const write = runSync('reg.exe', ['add', 'HKCU\\Environment', '/v', 'Path', '/t', type, '/d', updated, '/f']);
  if (!write || write.status !== 0) return [];
  // reg.exe does not announce the change; setx does (WM_SETTINGCHANGE), so new windows see it at once.
  runSync('setx.exe', ['MORPHEUS_PATH_REFRESH', '1']);
  runSync('reg.exe', ['delete', 'HKCU\\Environment', '/v', 'MORPHEUS_PATH_REFRESH', '/f']);
  return missing;
}

/** Where the CLI really is on disk now, or null. Checks its install folders, then a fresh PATH. */
function locateCli(id, { runSync = runSyncDefault, exists = fs.existsSync } = {}) {
  const recipe = RECIPES[id];
  if (!recipe) return null;
  for (const dir of recipe.dirs) {
    for (const ext of ['.exe', '.cmd', '.bat']) {
      const candidate = path.join(dir, recipe.bin + ext);
      if (exists(candidate)) return candidate;
    }
  }
  if (process.platform !== 'win32') return null;
  const env = prependPath({ ...process.env }, recipe.dirs);
  env[pathKey(env)] = `${env[pathKey(env)]};${freshWindowsPath({ runSync })}`;
  const res = runSync('where.exe', [recipe.bin], { env });
  const first = res && res.status === 0 ? splitPath((res.stdout || '').replace(/\r?\n/g, ';'))[0] : null;
  return first || null;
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
  return prependPath(out, USER_CLI_DIRS);
}

function recipeSummary() {
  return Object.fromEntries(Object.entries(RECIPES).map(([id, r]) => [id, {
    label: r.label,
    installCommand: r.install,
    updateCommand: r.update,
    launchCommand: r.launch || r.login,
    loginCommand: r.login,
    canInstall: Boolean(r.install),
    canUpdate: Boolean(r.update),
    canLogin: Boolean(r.login),
    canToken: Boolean(r.token),
    canPasteCode: Boolean(r.pasteCode),
  }]));
}

/**
 * The native CMD script for one run. `step` is install | update | login | token.
 * Lines starting `[morpheus]` are markers the runner reads; no parenthesised blocks are
 * used, because a PATH holding "Program Files (x86)" would break them.
 */
function setupScript(id, step) {
  const recipe = RECIPES[id];
  if (!recipe) throw new Error('Unknown CLI.');
  const lines = [
    '@echo off',
    'setlocal EnableExtensions',
    // A Node.js installed after the studio started is not on its PATH yet; look where it goes.
    `set "PATH=${[...recipe.dirs, ...(recipe.node ? [USER_NODE_DIR, NODE_DIR] : [])].join(';')};%PATH%"`,
  ];

  if (step === 'token') {
    if (!recipe.token) throw new Error(`${recipe.label} has no long-lived token.`);
    lines.push('echo [morpheus] phase=login', `call ${recipe.token}`, 'exit /b %ERRORLEVEL%');
    return lines.join('\r\n');
  }

  const first = step === 'install' ? recipe.install : step === 'update' ? recipe.update : null;
  if (step !== 'login' && !first) throw new Error(`${recipe.label} has to be installed from its vendor first.`);

  if (first && recipe.node && /\bnpm\b/.test(first)) {
    lines.push(
      'where npm >nul 2>nul',
      'if not errorlevel 1 goto :node_ready',
      'echo [morpheus] phase=prerequisite',
      // The installer's own dependency script, in user scope: no admin prompt, nothing visible.
      `call "${depsScript()}" user`,
      'if errorlevel 1 goto :no_node',
      `set "PATH=${USER_NODE_DIR};${NODE_DIR};${NPM_DIR};%PATH%"`,
      'where npm >nul 2>nul',
      'if errorlevel 1 goto :no_node',
      ':node_ready',
    );
  }

  if (first) {
    lines.push(
      `echo [morpheus] phase=${step}`,
      // The vendor command runs from its own file under `call`, so an installer .cmd it
      // starts without `call` (like Claude's install.cmd) still hands control back here.
      'call "%~dp0step.cmd"',
      'set "MW_INSTALL_RC=%ERRORLEVEL%"',
      'echo [morpheus] install-exit=%MW_INSTALL_RC%',
    );
  }

  lines.push(
    'echo [morpheus] phase=verify',
    `where ${recipe.bin} >nul 2>nul`,
    'if errorlevel 1 goto :not_found',
  );

  if (recipe.login) {
    lines.push(
      'echo [morpheus] phase=login',
      `call ${recipe.login}`,
      'set "MW_LOGIN_RC=%ERRORLEVEL%"',
      'echo [morpheus] login-exit=%MW_LOGIN_RC%',
      'exit /b %MW_LOGIN_RC%',
    );
  } else {
    lines.push('exit /b 0');
  }

  lines.push(
    ':not_found',
    `echo [morpheus] error=${recipe.bin} was not found after ${step}.`,
    'exit /b 30',
    ':no_node',
    'echo [morpheus] error=Node.js could not be set up (see the [deps] lines in the log); nothing else was installed.',
    'exit /b 21',
  );
  return lines.join('\r\n');
}

/** Both files of one run: setup.cmd orchestrates, step.cmd holds the vendor command verbatim. */
function setupFiles(id, step) {
  const main = setupScript(id, step);
  const recipe = RECIPES[id];
  const first = step === 'install' ? recipe.install : step === 'update' ? recipe.update : null;
  // Vendor commands like `... && install.cmd` start a script from the current folder, which
  // CMD skips when NoDefaultCurrentDirectoryInExePath is inherited; clear it for this step.
  const step_ = ['@echo off', 'cd /d "%~dp0"', 'set "NoDefaultCurrentDirectoryInExePath="', first];
  return { 'setup.cmd': main, ...(first ? { 'step.cmd': step_.join('\r\n') } : {}) };
}

const LOG_DIR = path.join(os.tmpdir(), 'morpheus-cli-setup');
/** The hidden cmd.exe of each CLI's setup run that is still going, by CLI id. */
const activeRuns = new Map();
const SECRET = /sk-ant-[A-Za-z0-9_-]{20,}/g;
// Some CLIs (Higgsfield) print a local sign-in page instead of the OAuth URL itself.
const AUTH_URL = /https:\/\/[^\s"'<>]+|file:\/\/\/[^\s"'<>]+\.html/g;
// Hosts a sign-in can legitimately start on; any other URL a CLI prints is ignored.
const AUTH_HOSTS = /(^|\.)(claude\.ai|anthropic\.com|openai\.com|chatgpt\.com|x\.ai|grok\.com|kimi\.com|moonshot\.cn|moonshot\.ai|google\.com|higgsfield\.ai)$/i;

function openBrowser(url) {
  if (electronShell && typeof electronShell.openExternal === 'function') {
    return void electronShell.openExternal(url).catch(() => {});
  }
  // No CMD parsing here: sign-in URLs carry %xx escapes that CMD would try to expand.
  try { spawn('rundll32.exe', ['url.dll,FileProtocolHandler', url], { windowsHide: true, detached: true, stdio: 'ignore' }).unref(); } catch { /* ignore */ }
}

function prepareRun(id, step) {
  const files = setupFiles(id, step);
  fs.mkdirSync(LOG_DIR, { recursive: true });
  const workDir = fs.mkdtempSync(path.join(LOG_DIR, `${id}-`));
  for (const [name, text] of Object.entries(files)) fs.writeFileSync(path.join(workDir, name), text, 'utf8');
  const scriptPath = path.join(workDir, 'setup.cmd');
  return { workDir, scriptPath, logPath: path.join(LOG_DIR, `${id}-${step}.log`) };
}

function spawnHiddenCmd(spawnProcess, scriptPath, workDir, stdio) {
  return spawnProcess('cmd.exe', ['/d', '/s', '/c', `"${scriptPath}"`], {
    windowsHide: true,
    windowsVerbatimArguments: true,
    stdio,
    env: userEnv(),
    cwd: workDir,
  });
}

function marker(output, name) {
  const match = new RegExp(`\\[morpheus\\] ${name}=(.*)`, 'g');
  let last = null;
  for (const m of output.matchAll(match)) last = m[1].trim();
  return last;
}

/**
 * Run a setup step in an invisible CMD terminal and resolve with what was verified on disk:
 * { ok, installed, binaryPath, installExit, loginExit, browserOpened, pathAdded, logPath, message }.
 * `ok` is true only when the CLI exists afterwards and its sign-in command finished cleanly.
 */
function runSetup(id, step, {
  spawnProcess = spawn,
  timeoutMs = 20 * 60 * 1000,
  open = openBrowser,
  locate = locateCli,
  persistPath = ensureWindowsUserPath,
} = {}) {
  if (process.platform !== 'win32') return Promise.reject(new Error('One-click setup is available on Windows.'));
  if (!['install', 'update', 'login', 'token'].includes(step)) return Promise.reject(new Error('Unknown setup step.'));
  const recipe = RECIPES[id];
  let run;
  try { run = prepareRun(id, step); } catch (error) { return Promise.reject(error); }

  // The current process (and so every CLI it starts) sees the CLI folders right away.
  prependPath(process.env, USER_CLI_DIRS);

  return new Promise((resolve, reject) => {
    const child = spawnHiddenCmd(spawnProcess, run.scriptPath, run.workDir, ['pipe', 'pipe', 'pipe']);
    // The hidden CLI shares this stdin, so a code pasted in the studio reaches its prompt.
    activeRuns.set(id, child);
    let output = '';
    let phase = '';
    let urlSeen = false;
    let browserOpened = false;
    let exited = false;
    let settled = false;

    const onChunk = (data) => {
      const text = data.toString();
      output += text;
      for (const m of text.matchAll(/\[morpheus\] phase=(\w+)/g)) phase = m[1];
      // Only the sign-in phase may open a page; installers print plenty of other links.
      if (phase !== 'login' || urlSeen) return;
      for (const [url] of text.matchAll(AUTH_URL)) {
        let parsed;
        try { parsed = new URL(url); } catch { continue; }
        if (parsed.protocol !== 'file:' && !AUTH_HOSTS.test(parsed.hostname)) continue;
        urlSeen = true;
        // Opened only while the CLI is still waiting for the browser to call back.
        setTimeout(() => { if (!exited) { browserOpened = true; open(url); } }, 1500);
        break;
      }
    };
    child.stdout?.on('data', onChunk);
    child.stderr?.on('data', onChunk);

    const finish = (exitCode, timedOut = false) => {
      if (settled) return;
      settled = true;
      clearTimeout(timer);
      const clean = output.replace(SECRET, '[redacted token]');
      try { fs.writeFileSync(run.logPath, clean, 'utf8'); } catch { /* the log is best effort */ }
      try { fs.rmSync(run.workDir, { recursive: true, force: true }); } catch { /* ignore */ }

      const binaryPath = locate(id);
      const pathAdded = binaryPath ? persistPath([path.dirname(binaryPath), ...recipe.dirs]) : [];
      const installExit = marker(output, 'install-exit');
      const loginExit = marker(output, 'login-exit');
      const error = marker(output, 'error');
      const token = step === 'token' ? (output.match(SECRET) || [])[0] : undefined;
      const signInFinished = step === 'token' ? exitCode === 0 && Boolean(token) : loginExit === '0';
      const ok = Boolean(binaryPath) && signInFinished && !timedOut;

      let message;
      if (timedOut) message = `${recipe.label} setup is still waiting (sign-in not finished in the browser?).`;
      else if (!binaryPath) message = error || `${recipe.label} was not installed: the ${step} command did not produce \`${recipe.bin}\`.`;
      else if (step === 'token') message = token ? 'Long-lived token created.' : `Token was not created (exit ${exitCode}).`;
      else if (loginExit === '0') message = `${recipe.label} is installed at ${binaryPath}; sign-in finished.`;
      else message = `${recipe.label} is installed at ${binaryPath}, but sign-in did not finish (exit ${loginExit ?? exitCode}).`;

      resolve({
        ok, id, step, exitCode, timedOut,
        installed: Boolean(binaryPath), binaryPath,
        installExit: installExit === null ? null : Number(installExit),
        loginExit: loginExit === null ? null : Number(loginExit),
        browserOpened, pathAdded, logPath: run.logPath, message,
        outputTail: clean.slice(-4000),
        ...(token ? { token } : {}),
      });
    };

    const timer = setTimeout(() => {
      // The sign-in CLI is a grandchild; end the whole tree, not just cmd.exe.
      try { spawnSync('taskkill.exe', ['/pid', String(child.pid), '/t', '/f'], { windowsHide: true }); } catch { /* ignore */ }
      finish(null, true);
    }, timeoutMs);
    child.once('error', (error) => {
      clearTimeout(timer);
      settled = true;
      reject(new Error(`Setup could not start: ${error.message}`));
    });
    child.once('exit', () => { exited = true; });
    // `close` waits for stdout to drain, so every marker is in `output`.
    child.once('close', (code) => {
      exited = true;
      if (activeRuns.get(id) === child) activeRuns.delete(id);
      finish(code);
    });
  });
}

/** Start a setup step in an invisible CMD terminal and return the process without waiting. */
function openSetupWindow(id, step, { spawnProcess = spawn } = {}) {
  if (process.platform !== 'win32') throw new Error('One-click setup is available on Windows.');
  const run = prepareRun(id, step);
  prependPath(process.env, USER_CLI_DIRS);
  return spawnHiddenCmd(spawnProcess, run.scriptPath, run.workDir, 'ignore');
}

/**
 * Type one line into a running setup's hidden terminal, for a CLI whose browser sign-in ends
 * on a code to copy back (Grok). Only recipes that ask for it accept input, only while their
 * run is live, and only a single printable line.
 */
function sendSetupInput(id, text) {
  const recipe = RECIPES[id];
  if (!recipe || !recipe.pasteCode) throw new Error('This CLI does not take a sign-in code.');
  const child = activeRuns.get(id);
  if (!child || !child.stdin || child.stdin.destroyed) throw new Error('No sign-in is waiting for a code. Press Sign in first.');
  const code = String(text ?? '').trim();
  if (!code || code.length > 4096 || /[\u0000-\u001f\u007f]/.test(code)) throw new Error('Paste the sign-in code exactly as shown (one line).');
  child.stdin.write(`${code}\r\n`);
  return { ok: true };
}

module.exports = {
  sendSetupInput,
  RECIPES,
  USER_CLI_DIRS,
  userCliBinsCmd,
  ensureWindowsUserPath,
  freshWindowsPath,
  locateCli,
  recipeSummary,
  setupScript,
  setupFiles,
  runSetup,
  openSetupWindow,
  userEnv,
};
