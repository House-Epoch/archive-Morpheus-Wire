// Package the studio as a Windows NSIS installer via electron-builder's
// programmatic API. Going through the API instead of the CLI keeps the build
// reproducible in any shell — including environments where `node` is an
// Electron-as-node shim, whose argv layout breaks the CLI's yargs parsing.
import { existsSync } from 'node:fs';
import { spawnSync } from 'node:child_process';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import asar from '@electron/asar';
import { build, Platform } from 'electron-builder';

const projectDir = fileURLToPath(new URL('..', import.meta.url));

// The installer ships its own Python (with the engine's packages) and FFmpeg; build them once.
if (!existsSync(new URL('../build/runtime/python/python.exe', import.meta.url)) ||
    !existsSync(new URL('../build/runtime/bin/ffmpeg.exe', import.meta.url))) {
  const python = process.env.MORPHEUS_BUILD_PYTHON || 'python';
  const prepared = spawnSync(python, ['scripts/prepare_runtime.py'], { cwd: projectDir, stdio: 'inherit' });
  if (prepared.status !== 0) throw new Error('The bundled runtime could not be prepared; see the output above.');
}

/**
 * Read the packaged app the way Electron will. If app.asar's package.json does not parse,
 * Electron silently starts its default app instead of the studio, so never wrap that in an installer.
 */
function checkPackagedApp({ appOutDir }) {
  const archive = path.join(appOutDir, 'resources', 'app.asar');
  let pkg;
  try {
    pkg = JSON.parse(asar.extractFile(archive, 'package.json').toString('utf8'));
  } catch (error) {
    throw new Error(`The packaged app.asar has an unreadable package.json (${error.message}); rebuild before shipping.`);
  }
  for (const file of [pkg.main, 'dist/index.html', 'dist/splash.html']) {
    try { asar.statFile(archive, file); } catch { throw new Error(`The packaged app.asar is missing ${file}.`); }
  }
  console.log(`  • checked packaged app  main=${pkg.main} version=${pkg.version}`);
}

const result = await build({
  targets: Platform.WINDOWS.createTarget(['nsis']),
  // Config loads from this package's `build` key in package.json; this hook is merged over it.
  projectDir,
  config: { afterPack: checkPackagedApp },
});
for (const artifact of result || []) console.log(`built: ${artifact}`);
