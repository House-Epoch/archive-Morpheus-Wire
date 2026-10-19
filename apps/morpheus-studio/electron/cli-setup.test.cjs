const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const { EventEmitter } = require('node:events');
const {
  RECIPES, recipeSummary, setupScript, setupFiles, runSetup, ensureWindowsUserPath, userEnv,
} = require('./cli-setup.cjs');

test('install calls the vendor command from its own file, verifies the binary, then signs in', () => {
  const files = setupFiles('codex', 'install');
  const script = files['setup.cmd'];
  assert.ok(files['step.cmd'].endsWith(`\r\n${RECIPES.codex.install}`));
  const install = script.indexOf('call "%~dp0step.cmd"');
  const verify = script.indexOf('where codex');
  const login = script.indexOf(`call ${RECIPES.codex.login}`);
  assert.ok(script.indexOf('set "PATH=') >= 0, 'PATH should be set');
  assert.ok(install > 0 && verify > install && login > verify);
  // No parenthesised blocks: a PATH with "Program Files (x86)" would break them.
  assert.ok(!/\(\s*$/m.test(script));
});

test('claude keeps the exact install.cmd command', () => {
  assert.equal(RECIPES.claude.install, 'curl -fsSL https://claude.ai/install.cmd -o install.cmd && install.cmd && del install.cmd');
  assert.ok(setupFiles('claude', 'install')['step.cmd'].includes(RECIPES.claude.install));
  assert.ok(setupScript('claude', 'install').includes('call claude auth login'));
});

test('an npm-based install runs the installer\'s dependency script (user scope) first', () => {
  const script = setupScript('codex', 'install');
  const node = script.indexOf('prepare-deps.cmd" user');
  assert.ok(node > 0 && node < script.indexOf('step.cmd'));
  const deps = /call "([^"]+prepare-deps\.cmd)"/.exec(script)[1];
  assert.ok(fs.existsSync(deps), `${deps} should exist`);
  assert.ok(!script.includes('winget'));
  assert.ok(!setupScript('claude', 'install').includes('prepare-deps'));
  assert.ok(!setupScript('codex', 'login').includes('prepare-deps'));
});

test('sign-in only skips the install step', () => {
  const files = setupFiles('claude', 'login');
  assert.equal(files['step.cmd'], undefined);
  assert.ok(!files['setup.cmd'].includes('step.cmd'));
  assert.ok(files['setup.cmd'].includes('claude auth login'));
});

test('all supported CLIs provide install and update recipes', () => {
  const summary = recipeSummary();
  for (const id of ['claude', 'codex', 'agy', 'grok', 'kimi', 'higgsfield']) {
    assert.equal(summary[id].canInstall, true, `${id} should support install`);
    assert.equal(summary[id].canUpdate, true, `${id} should support update`);
    assert.ok(setupFiles(id, 'install')['step.cmd'].includes(RECIPES[id].install));
  }
});

test('unknown CLIs and steps are rejected', async () => {
  assert.throws(() => setupScript('rm -rf', 'install'), /Unknown CLI/);
  await assert.rejects(runSetup('codex', 'format-disk'), /Unknown setup step|Windows/);
});

test('userEnv keeps the Windows `Path` key instead of adding a second PATH', () => {
  const env = userEnv({ Path: 'C:\\Windows\\System32', CLAUDECODE: '1' });
  assert.deepEqual(Object.keys(env).filter((k) => k.toLowerCase() === 'path'), ['Path']);
  assert.ok(env.Path.endsWith(';C:\\Windows\\System32'));
  assert.equal(env.CLAUDECODE, undefined);
});

test('ensureWindowsUserPath appends only missing folders, matching %VARS%, and announces the change', { skip: process.platform !== 'win32' }, () => {
  const local = path.join(os.homedir(), '.local', 'bin');
  const grok = path.join(os.homedir(), '.grok', 'bin');
  const calls = [];
  const runSync = (cmd, args) => {
    calls.push([cmd, ...args]);
    if (args[0] === 'query') return { status: 0, stdout: '\r\nHKEY_CURRENT_USER\\Environment\r\n    Path    REG_EXPAND_SZ    %USERPROFILE%\\.local\\bin\\;C:\\Tools\r\n' };
    return { status: 0, stdout: '' };
  };
  const added = ensureWindowsUserPath([local, grok, 'C:\\does-not-exist'], { runSync, exists: (d) => d !== 'C:\\does-not-exist' });
  assert.deepEqual(added, [grok]);
  const write = calls.find((c) => c[1] === 'add');
  assert.deepEqual(write.slice(-5), ['/t', 'REG_EXPAND_SZ', '/d', `%USERPROFILE%\\.local\\bin\\;C:\\Tools;${grok}`, '/f']);
  assert.ok(calls.some((c) => c[0] === 'setx.exe'));
  assert.ok(!calls.some((c) => /powershell/i.test(c[0])));
});

test('runSetup reports failure when the binary never appears, whatever the exit code', { skip: process.platform !== 'win32' }, async () => {
  let seen;
  const fake = (cmd, args, options) => {
    seen = { cmd, args, options };
    const child = new EventEmitter();
    child.stdout = new EventEmitter();
    child.stderr = new EventEmitter();
    setImmediate(() => { child.emit('exit', 0); child.emit('close', 0); });
    return child;
  };
  const result = await runSetup('higgsfield', 'update', { spawnProcess: fake, locate: () => null, persistPath: () => [] });
  assert.equal(seen.cmd, 'cmd.exe');
  assert.equal(seen.options.windowsHide, true);
  assert.match(seen.args.at(-1), /^".*setup\.cmd"$/);
  assert.equal(result.ok, false);
  assert.equal(result.installed, false);
});

// A real hidden CMD run with a stand-in vendor: its installer .cmd is chained without `call`
// (like Claude's), drops a CLI that prints a sign-in URL, and the runner must see all of it.
test('runSetup end to end in a real CMD with a stand-in CLI', { skip: process.platform !== 'win32' }, async () => {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'mw-setup-test-'));
  const bin = path.join(root, 'bin');
  const vendor = path.join(root, 'vendor_install.cmd');
  fs.writeFileSync(vendor, [
    '@echo off',
    `if not exist "${bin}" mkdir "${bin}"`,
    `> "${bin}\\fakecli.cmd" echo @echo off`,
    `>> "${bin}\\fakecli.cmd" echo echo Open https://claude.ai/oauth/authorize?code=true to sign in`,
    `>> "${bin}\\fakecli.cmd" echo ping -n 4 127.0.0.1 ^>nul`,
    `>> "${bin}\\fakecli.cmd" echo exit /b 0`,
    'echo vendor installer ran',
    'exit /b 0',
  ].join('\r\n'));
  RECIPES.fake = {
    label: 'Fake CLI', bin: 'fakecli', dirs: [bin],
    install: `copy /y "${vendor}" install.cmd >nul && install.cmd && del install.cmd`,
    login: 'fakecli login',
  };
  const opened = [];
  let persisted;
  try {
    const result = await runSetup('fake', 'install', {
      open: (url) => opened.push(url),
      persistPath: (dirs) => { persisted = dirs; return []; },
    });
    assert.equal(result.installed, true, result.outputTail);
    assert.equal(result.binaryPath, path.join(bin, 'fakecli.cmd'));
    assert.equal(result.installExit, 0);
    assert.equal(result.loginExit, 0);
    assert.equal(result.ok, true);
    assert.equal(result.browserOpened, true);
    assert.deepEqual(opened, ['https://claude.ai/oauth/authorize?code=true']);
    assert.ok(result.outputTail.includes('vendor installer ran'));
    assert.deepEqual(persisted[0], bin);
    assert.ok(fs.existsSync(result.logPath));
  } finally {
    delete RECIPES.fake;
    fs.rmSync(root, { recursive: true, force: true });
  }
});

test('a pasted sign-in code reaches the hidden CLI waiting for it', { skip: process.platform !== 'win32' }, async () => {
  const { sendSetupInput } = require('./cli-setup.cjs');
  assert.throws(() => sendSetupInput('claude', 'x'), /does not take a sign-in code/);
  assert.throws(() => sendSetupInput('grok', 'x'), /No sign-in is waiting/);

  const bin = fs.mkdtempSync(path.join(os.tmpdir(), 'mw-code-test-'));
  fs.writeFileSync(path.join(bin, 'codecli.cmd'), [
    '@echo off',
    'echo Open https://auth.x.ai/oauth2/authorize?x=1 to sign in',
    'set /p CODE=Paste the code: ',
    'echo got=%CODE%',
    'if "%CODE%"=="ABC-123_xyz" exit /b 0',
    'exit /b 9',
  ].join('\r\n'));
  RECIPES.codecli = { label: 'Code CLI', bin: 'codecli', dirs: [bin], login: 'codecli login', pasteCode: true };
  try {
    const pending = runSetup('codecli', 'login', { open: () => {}, persistPath: () => [] });
    await new Promise((r) => setTimeout(r, 1500));
    assert.throws(() => sendSetupInput('codecli', 'two\nlines'), /one line/);
    assert.deepEqual(sendSetupInput('codecli', '  ABC-123_xyz  '), { ok: true });
    const result = await pending;
    assert.ok(result.outputTail.includes('got=ABC-123_xyz'), result.outputTail);
    assert.equal(result.loginExit, 0);
    assert.equal(result.ok, true);
    assert.throws(() => sendSetupInput('codecli', 'late'), /No sign-in is waiting/);
  } finally {
    delete RECIPES.codecli;
    fs.rmSync(bin, { recursive: true, force: true });
  }
});
