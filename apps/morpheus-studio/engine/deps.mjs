// Where the three engine dependencies live. Each resolves, in order:
//   1. an explicit env path (MORPHEUS_STORYATOM_ROOT, MORPHEUS_MORPHEUS_ROOT, MORPHEUS_CLIROUTE_ROOT)
//   2. <studio>/vendor/<name>              (packaged app / git submodules)
//   3. the build workspace's "Repos to port from/<repo>" (development on the build machine)
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

export const STUDIO = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const WORKSPACE_REPOS = path.resolve(STUDIO, '..', '..', '..', '..', 'Repos to port from');

function resolveRoot(envKey, vendorName, workspaceName, marker) {
  const candidates = [process.env[envKey], path.join(STUDIO, 'vendor', vendorName), path.join(WORKSPACE_REPOS, workspaceName)].filter(Boolean);
  for (const c of candidates) if (fs.existsSync(path.join(c, marker))) return path.resolve(c);
  throw new Error(`${vendorName} not found; looked in: ${candidates.join(' | ')}`);
}

export const ROOTS = {
  storyAtom: resolveRoot('MORPHEUS_STORYATOM_ROOT', 'story-atom-mcp', 'storyatom-cloud-mcp', 'service/stdio.mjs'),
  morpheus: resolveRoot('MORPHEUS_MORPHEUS_ROOT', 'morpheus-wire-mcp', 'morpheus-cloud-mcp', 'src/stdio.js'),
  cliRoute: resolveRoot('MORPHEUS_CLIROUTE_ROOT', 'cli-route', 'cli-route', 'dist/router.js'),
};

export const sa = rel => import(pathToFileURL(path.join(ROOTS.storyAtom, rel)).href);
export const mw = rel => import(pathToFileURL(path.join(ROOTS.morpheus, rel)).href);
export const cr = rel => import(pathToFileURL(path.join(ROOTS.cliRoute, 'dist', rel)).href);
