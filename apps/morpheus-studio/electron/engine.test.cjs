const test = require('node:test');
const assert = require('node:assert/strict');
const path = require('path');
const fs = require('fs');
const os = require('os');
const { findPython, defaultProjectsDir } = require('./engine.cjs');

const exeName = process.platform === 'win32' ? 'python.exe' : 'bin/python3';

function installLayout() {
  // Mirrors an installed app: resources/backend beside resources/python.
  const resources = fs.mkdtempSync(path.join(os.tmpdir(), 'mw-resources-'));
  const root = path.join(resources, 'backend');
  fs.mkdirSync(root);
  const bundled = path.join(resources, 'python', exeName);
  fs.mkdirSync(path.dirname(bundled), { recursive: true });
  fs.writeFileSync(bundled, '');
  return { resources, root, bundled };
}

test('an installed app runs the engine on the Python it ships', () => {
  const { resources, root, bundled } = installLayout();
  try {
    assert.equal(findPython({ settings: {}, root }), bundled);
  } finally {
    fs.rmSync(resources, { recursive: true, force: true });
  }
});

test('a Python chosen in settings still wins over the bundled one', () => {
  const { resources, root } = installLayout();
  const chosen = path.join(resources, 'chosen-python');
  fs.writeFileSync(chosen, '');
  try {
    assert.equal(findPython({ settings: { servers: { pythonPath: chosen } }, root }), chosen);
  } finally {
    fs.rmSync(resources, { recursive: true, force: true });
  }
});

test('Windows projects go to the local profile Documents, not a OneDrive-redirected one', () => {
  const dir = defaultProjectsDir({
    packaged: true,
    documentsPath: String.raw`C:\Users\ana\OneDrive\Documents`,
    platform: 'win32',
    homeDir: String.raw`C:\Users\ana`,
  });
  assert.equal(dir, String.raw`C:\Users\ana\Documents\Morpheus Projects`);
});

test('other systems keep their own Documents folder; development builds use the repo', () => {
  assert.equal(defaultProjectsDir({ packaged: true, documentsPath: '/home/ana/Documents', platform: 'linux', homeDir: '/home/ana' }),
    '/home/ana/Documents/Morpheus Projects');
  assert.equal(defaultProjectsDir({ packaged: false, documentsPath: String.raw`C:\x`, platform: 'win32', homeDir: String.raw`C:\Users\ana` }), null);
});
