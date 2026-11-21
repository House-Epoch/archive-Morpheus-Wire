// Default Story Atom definitions root for STAGE2_SA_ROOT (read only). First: the vendored copy of the engine in this app
// (apps/morpheus-studio/vendor/story-atom, see its SOURCE.txt). Then the sibling checkouts, used when the vendored copy is
// absent. Candidates in order: vendor/story-atom, the literal ../storyatom/storyatom-cloud-mcp-commit beside the repo root,
// then the same checkout in the cloud app folder layout (../../storyatom/storyatom-cloud-mcp-commit), then the -cloud-mcp name.
import { existsSync } from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const REPO_ROOT = fileURLToPath(new URL('..', import.meta.url));

export function saRootCandidates(repoRoot = REPO_ROOT) {
  return [
    path.resolve(repoRoot, 'vendor/story-atom'),
    path.resolve(repoRoot, '../storyatom/storyatom-cloud-mcp-commit'),
    path.resolve(repoRoot, '../../storyatom/storyatom-cloud-mcp-commit'),
    path.resolve(repoRoot, '../story-atom'),
    path.resolve(repoRoot, '../../story-atom'),
    path.resolve(repoRoot, '../storyatom-cloud-mcp'),
    path.resolve(repoRoot, '../../storyatom/storyatom-cloud-mcp'),
    path.resolve(repoRoot, 'studio/sa-defs'),
  ];
}

/** First candidate that exists as a directory; the first candidate when none does (the error then names it). */
export function resolveSaRoot(repoRoot = REPO_ROOT, exists = existsSync) {
  const candidates = saRootCandidates(repoRoot);
  return candidates.find(p => exists(p)) ?? candidates[0];
}

export const DEFAULT_SA_ROOT = resolveSaRoot();
