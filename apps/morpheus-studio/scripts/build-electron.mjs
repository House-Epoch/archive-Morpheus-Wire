import { spawnSync } from 'node:child_process';

// Electron loads the production renderer through file://, so Vite assets must
// resolve relative to dist/index.html. The regular web build keeps its root base.
const npmCli = process.env.npm_execpath;
if (!npmCli) throw new Error('Run this script through npm so the npm CLI path is available.');
const result = spawnSync(process.execPath, [npmCli, 'run', 'build:web'], {
  stdio: 'inherit',
  env: { ...process.env, MORPHEUS_VITE_BASE: './' },
});

if (result.error) throw result.error;
process.exitCode = result.status ?? 1;
