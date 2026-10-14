const test = require('node:test');
const assert = require('node:assert/strict');
const path = require('path');
const fs = require('fs');
const os = require('os');
const { findPython } = require('./engine.cjs');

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
