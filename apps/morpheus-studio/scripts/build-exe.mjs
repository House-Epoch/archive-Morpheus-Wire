// Package the studio as a Windows NSIS installer via electron-builder's
// programmatic API. Going through the API instead of the CLI keeps the build
// reproducible in any shell — including environments where `node` is an
// Electron-as-node shim, whose argv layout breaks the CLI's yargs parsing.
import { fileURLToPath } from 'node:url';
import { build, Platform } from 'electron-builder';

const result = await build({
  targets: Platform.WINDOWS.createTarget(['nsis']),
  // Config loads from this package's `build` key in package.json.
  projectDir: fileURLToPath(new URL('..', import.meta.url)),
});
for (const artifact of result || []) console.log(`built: ${artifact}`);
