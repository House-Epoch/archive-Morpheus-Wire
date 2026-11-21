// SDK-only wrapper around the core's scripts/sync-core.mjs. That script copies from its own working directory,
// so this runs it inside the core repository and points it back at this SDK.
// Core checkout: MORPHEUS_CORE_DIR env var, else the first argument, else ../morpheus-cloud-mcp (sibling repo).
//   MORPHEUS_CORE_DIR=/path/to/morpheus-cloud-mcp npm run sync-core
//   npm run sync-core -- /path/to/morpheus-cloud-mcp
import { execFileSync } from 'node:child_process';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const sdk = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
import { existsSync } from 'node:fs'; const defaultCore = existsSync(path.join(sdk, '..', 'morpheus-media')) ? path.join(sdk, '..', 'morpheus-media') : path.join(sdk, '..', 'morpheus-cloud-mcp'); const core = path.resolve(process.env.MORPHEUS_CORE_DIR || process.argv[2] || defaultCore);
execFileSync(process.execPath, [path.join(core, 'scripts', 'sync-core.mjs'), sdk], { cwd: core, stdio: 'inherit' });
