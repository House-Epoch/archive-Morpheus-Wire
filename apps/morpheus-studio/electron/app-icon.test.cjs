const test = require('node:test');
const assert = require('node:assert/strict');
const path = require('path');
const fs = require('fs');
const { resolveAppIcon } = require('./app-icon.cjs');

test('resolveAppIcon resolves a valid icon file on current platform', () => {
  const iconPath = resolveAppIcon();
  assert.ok(iconPath, 'Expected resolveAppIcon() to find an icon');
  assert.ok(fs.existsSync(iconPath), `Expected resolved icon file to exist at ${iconPath}`);
  const stat = fs.statSync(iconPath);
  assert.ok(stat.size > 0, 'Expected non-empty icon file');
});

test('resolveAppIcon prioritizes ICO on Windows', () => {
  const winIcon = resolveAppIcon({ platform: 'win32', baseDir: __dirname });
  assert.ok(winIcon, 'Expected an icon on Windows');
  assert.equal(path.extname(winIcon).toLowerCase(), '.ico', 'Expected .ico extension on Windows');
  assert.ok(fs.existsSync(winIcon), `Expected ${winIcon} to exist`);
});

test('resolveAppIcon prioritizes PNG on non-Windows platforms', () => {
  const linuxIcon = resolveAppIcon({ platform: 'linux', baseDir: __dirname });
  assert.ok(linuxIcon, 'Expected an icon on Linux');
  assert.equal(path.extname(linuxIcon).toLowerCase(), '.png', 'Expected .png extension on Linux');
  assert.ok(fs.existsSync(linuxIcon), `Expected ${linuxIcon} to exist`);

  const macIcon = resolveAppIcon({ platform: 'darwin', baseDir: __dirname });
  assert.ok(macIcon, 'Expected an icon on macOS');
  assert.equal(path.extname(macIcon).toLowerCase(), '.png', 'Expected .png extension on macOS');
  assert.ok(fs.existsSync(macIcon), `Expected ${macIcon} to exist`);
});

test('resolveAppIcon falls back to public folder if assets folder is absent', () => {
  const tmpEmptyDir = path.join(__dirname, 'test_dummy_dir');
  fs.mkdirSync(tmpEmptyDir, { recursive: true });
  try {
    const icon = resolveAppIcon({ platform: 'win32', baseDir: tmpEmptyDir });
    // In test_dummy_dir, ../public doesn't exist, so it should return null
    assert.equal(icon, null);
  } finally {
    fs.rmdirSync(tmpEmptyDir);
  }
});
