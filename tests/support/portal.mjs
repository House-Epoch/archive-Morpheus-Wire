// Resolves the Opstead portal root and sibling Morpheus repositories for tests,
// whether the runtime is checked out at <portal>/Repos/morpheus-runtime or in a
// task worktree such as <portal>/Worktrees/<task>/morpheus-runtime.
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

export const RUNTIME_ROOT = path.resolve(fileURLToPath(new URL('../..', import.meta.url)));

function findPortalRoot() {
  if (process.env.MORPHEUS_PORTAL_ROOT) return path.resolve(process.env.MORPHEUS_PORTAL_ROOT);
  let dir = path.dirname(RUNTIME_ROOT);
  for (;;) {
    if (fs.existsSync(path.join(dir, 'Repos')) && fs.existsSync(path.join(dir, 'domains'))) return dir;
    const parent = path.dirname(dir);
    if (parent === dir) return path.resolve(RUNTIME_ROOT, '..', '..');
    dir = parent;
  }
}

export const PORTAL_ROOT = findPortalRoot();

/** A sibling repo next to this checkout when present (and holding `probe`), else the portal's Repos copy. */
export function siblingRepo(name, ...probe) {
  const beside = path.join(RUNTIME_ROOT, '..', name);
  if (fs.existsSync(path.join(beside, ...probe))) return beside;
  return path.join(PORTAL_ROOT, 'Repos', name);
}

export function importFrom(dir, ...segments) {
  return import(pathToFileURL(path.join(dir, ...segments)).href);
}
