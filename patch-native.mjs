/**
 * Post-build patch: Fix better-sqlite3 native module loading in bundled Electron.
 *
 * Rollup bundles the `bindings` package (used by better-sqlite3) and replaces
 * its dynamic require() with a throwing function. This patch:
 * 1. Replaces the broken commonjsRequire with one that uses Node's createRequire
 * 2. Adds a fallback for bindings to find better_sqlite3.node from node_modules
 */
import fs from 'node:fs';

const file = 'out/main/index.js';
let code = fs.readFileSync(file, 'utf-8');

let patched = false;

// Patch 1: Make commonjsRequire use Node's createRequire (require2)
if (code.includes('Could not dynamically require')) {
  code = code.replace(
    /function commonjsRequire\(path2\) \{[^}]+Could not dynamically require[^}]+\}/,
    'function commonjsRequire(path2) { return require2(path2); }'
  );
  patched = true;
  console.log('  [1/2] Patched commonjsRequire → require2');
}

// Patch 2: Add fallback for bindings to find .node file from node_modules
if (code.includes('requireBindings()("better_sqlite3.node")')) {
  code = code.replace(
    'addon = DEFAULT_ADDON || (DEFAULT_ADDON = requireBindings()("better_sqlite3.node"));',
    `addon = DEFAULT_ADDON || (DEFAULT_ADDON = (() => {
      try { return requireBindings()("better_sqlite3.node"); } catch(e) {
        const _p = require2("path");
        const bsPkg = require2.resolve("better-sqlite3/package.json");
        const bsRoot = _p.dirname(bsPkg);
        return require2(_p.join(bsRoot, "build", "Release", "better_sqlite3.node"));
      }
    })());`
  );
  patched = true;
  console.log('  [2/2] Patched bindings fallback → node_modules path');
}

if (patched) {
  fs.writeFileSync(file, code);
  console.log('  Patch complete.');
} else {
  console.log('  No patches needed.');
}

// Patch 3: Reinstall better-sqlite3 prebuild for Electron runtime.
// electron-vite build may overwrite the .node binary with the Node.js version.
import { execSync } from 'node:child_process';
import path from 'node:path';

const bsDir = path.join('node_modules', 'better-sqlite3');
const nodeFile = path.join(bsDir, 'build', 'Release', 'better_sqlite3.node');
const electronVersion = (() => {
  try {
    const pkg = JSON.parse(fs.readFileSync('node_modules/electron/package.json', 'utf-8'));
    return pkg.version;
  } catch { return '35.7.5'; }
})();

console.log(`  [3/3] Ensuring better-sqlite3 prebuild matches Electron v${electronVersion}...`);
try {
  // Try to remove existing .node file, ignore if locked
  try { if (fs.existsSync(nodeFile)) fs.unlinkSync(nodeFile); } catch { /* ignore EPERM */ }
  execSync(
    `npx --yes prebuild-install --runtime electron --target ${electronVersion} --arch x64`,
    { cwd: bsDir, stdio: 'pipe' }
  );
  console.log('  Native module rebuilt for Electron.');
} catch (e) {
  // If prebuild-install fails (e.g. file locked), try shell rm + retry
  try {
    execSync(`rm -f "${nodeFile.replace(/\\/g, '/')}"`, { stdio: 'pipe' });
    execSync(
      `npx --yes prebuild-install --runtime electron --target ${electronVersion} --arch x64`,
      { cwd: bsDir, stdio: 'pipe' }
    );
    console.log('  Native module rebuilt for Electron (via shell rm).');
  } catch (e2) {
    console.error('  WARNING: Failed to rebuild native module:', e2.message);
    console.error('  Run manually: cd node_modules/better-sqlite3 && npx prebuild-install --runtime electron --target ' + electronVersion + ' --arch x64');
  }
}
