const test = require('node:test');
const assert = require('node:assert/strict');
const { EventEmitter } = require('node:events');
const { RECIPES, recipeSummary, setupScript, runSetup } = require('./cli-setup.cjs');

test('install runs the vendor command, reloads PATH, then signs in', () => {
  const script = setupScript('codex', 'install');
  const install = script.indexOf(RECIPES.codex.install);
  const path = script.indexOf("GetEnvironmentVariable('Path','User')", install);
  const login = script.indexOf(RECIPES.codex.login);
  assert.ok(install > 0 && path > install && login > path);
});

test('an npm-based install makes sure Node.js is there first', () => {
  const script = setupScript('codex', 'install');
  const node = script.indexOf('OpenJS.NodeJS.LTS');
  assert.ok(node > 0 && node < script.indexOf(RECIPES.codex.install));
  assert.ok(!setupScript('claude', 'install').includes('OpenJS.NodeJS.LTS'));
  assert.ok(!setupScript('codex', 'login').includes('OpenJS.NodeJS.LTS'));
});

test('sign-in only skips the install step', () => {
  const script = setupScript('claude', 'login');
  assert.ok(!script.includes('install.ps1'));
  assert.ok(script.includes('claude auth login'));
});

test('all supported CLIs provide automated install and update recipes', () => {
  const summary = recipeSummary();
  for (const id of ['claude', 'codex', 'agy', 'grok', 'kimi', 'higgsfield']) {
    assert.equal(summary[id].canInstall, true, `${id} should support install`);
    assert.equal(summary[id].canUpdate, true, `${id} should support update`);
    assert.ok(setupScript(id, 'install').length > 20);
    assert.ok(setupScript(id, 'update').length > 20);
  }
});

test('unknown CLIs and steps are rejected', async () => {
  assert.throws(() => setupScript('rm -rf', 'install'), /Unknown CLI/);
  await assert.rejects(runSetup('codex', 'format-disk'), /Unknown setup step|Windows/);
});

test('runSetup launches a visible encoded PowerShell window and reports its exit', { skip: process.platform !== 'win32' }, async () => {
  let seen;
  const fake = (cmd, args, options) => {
    seen = { cmd, args, options };
    const child = new EventEmitter();
    setImmediate(() => child.emit('exit', 0));
    return child;
  };
  const result = await runSetup('higgsfield', 'update', { spawnProcess: fake });
  assert.deepEqual(result, { ok: true, id: 'higgsfield', step: 'update', exitCode: 0 });
  assert.equal(seen.cmd, 'powershell.exe');
  assert.equal(seen.options.windowsHide, false);
  const script = Buffer.from(seen.args[seen.args.indexOf('-EncodedCommand') + 1], 'base64').toString('utf16le');
  assert.ok(script.includes('npm install -g @higgsfield/cli@latest') && script.includes('higgsfield auth login'));
});
