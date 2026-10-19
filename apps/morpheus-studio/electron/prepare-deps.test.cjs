// installer/deps/prepare-deps.cmd against a scratch registry key: the real PATH is never touched,
// and a stand-in npm.cmd means nothing is downloaded or installed.
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const { spawnSync } = require('node:child_process');

const SCRIPT = path.join(__dirname, '..', 'installer', 'deps', 'prepare-deps.cmd');
const KEY = `HKCU\\Software\\MorpheusWireDepsTest${process.pid}`;
const win = process.platform === 'win32';

function run(env, args = ['user']) {
  return spawnSync('cmd.exe', ['/d', '/s', '/c', `""${SCRIPT}" ${args.join(' ')}"`], {
    encoding: 'utf8', windowsHide: true, windowsVerbatimArguments: true, timeout: 60000, env,
  });
}
const readPath = () => {
  const res = spawnSync('reg.exe', ['query', KEY, '/v', 'Path'], { encoding: 'utf8', windowsHide: true });
  return /Path\s+REG_\w+\s+(.*)/.exec(res.stdout || '')?.[1].trim();
};

test('the script uses CRLF line endings (CMD labels misbehave with LF)', () => {
  const text = fs.readFileSync(SCRIPT, 'utf8');
  assert.ok(!/[^\r]\n/.test(text));
});

test('Windows tools run by full path, so GNU tar or curl earlier on PATH cannot take over', () => {
  const lines = fs.readFileSync(SCRIPT, 'utf8').split('\r\n').filter((l) => !/^\s*(rem|echo)\b/i.test(l));
  for (const tool of ['curl', 'tar', 'certutil', 'msiexec', 'setx', 'reg', 'where']) {
    const bare = lines.filter((l) => new RegExp(`(^|[\\s('])${tool}(\\.exe)?\\s`, 'i').test(l) && !l.includes(`%SYS%\\${tool}`));
    assert.deepEqual(bare, [], `${tool} must be called as %SYS%\\${tool}.exe`);
  }
});

test('found npm: PATH entries are appended once, existing %VARS% entries are kept and matched', { skip: !win }, (t) => {
  const fakeNode = fs.mkdtempSync(path.join(os.tmpdir(), 'mw-fake-node-'));
  fs.writeFileSync(path.join(fakeNode, 'npm.cmd'), '@echo off\r\necho 10.0.0\r\n');
  const local = path.join(os.homedir(), '.local', 'bin');
  spawnSync('reg.exe', ['add', KEY, '/v', 'Path', '/t', 'REG_EXPAND_SZ', '/d', '%USERPROFILE%\\.local\\bin\\;C:\\Tools', '/f'], { windowsHide: true });
  t.after(() => {
    spawnSync('reg.exe', ['delete', KEY, '/f'], { windowsHide: true });
    fs.rmSync(fakeNode, { recursive: true, force: true });
  });
  // A scratch LOCALAPPDATA keeps the script away from a real %LOCALAPPDATA%\Programs\nodejs.
  const env = { ...process.env, MW_ENV_KEY: KEY, LOCALAPPDATA: fakeNode, Path: `${fakeNode};${process.env.Path || process.env.PATH}` };
  delete env.PATH;

  const first = run(env);
  assert.equal(first.status, 0, first.stdout + first.stderr);
  assert.match(first.stdout, /npm found: .*npm\.cmd/);
  const after = readPath();
  const entries = after.split(';');
  assert.equal(entries[0], '%USERPROFILE%\\.local\\bin\\', 'existing entries keep their spelling and order');
  assert.ok(entries.includes(fakeNode));
  assert.ok(entries.includes(path.join(process.env.APPDATA, 'npm')));
  assert.ok(!entries.includes(local), '%USERPROFILE%\\.local\\bin\\ already covers ~/.local/bin');

  const second = run(env);
  assert.equal(second.status, 0, second.stdout + second.stderr);
  assert.equal(readPath(), after, 'a second run changes nothing');
  assert.ok(!/added to user PATH/.test(second.stdout));
});
