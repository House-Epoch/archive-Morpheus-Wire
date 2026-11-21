import { existsSync, readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

type InterKnottedFixtureKind = 'linted' | 'raw';

const __dirname = dirname(fileURLToPath(import.meta.url));
const repoRoot = join(__dirname, '..', '..');

const fixtureCandidates: Record<InterKnottedFixtureKind, string[]> = {
  linted: [
    join(repoRoot, 'test-scripts', 'inter-knotted-s1.linted.txt'),
    join(repoRoot, 'archived', 'poc', 'scripts', 'inter-knotted-s1.linted.txt'),
    join(repoRoot, 'Test Scripts', 'scripts', 'inter-knotted-s1.linted.txt'),
  ],
  raw: [
    join(repoRoot, 'test-scripts', 'inter-knotted-s1.txt'),
    join(repoRoot, 'archived', 'poc', 'scripts', 'inter-knotted-s1.txt'),
    join(repoRoot, 'Test Scripts', 'scripts', 'inter-knotted-s1.txt'),
  ],
};

export function resolveInterKnottedFixturePath(kind: InterKnottedFixtureKind = 'linted'): string {
  for (const candidate of fixtureCandidates[kind]) {
    if (existsSync(candidate)) return candidate;
  }

  throw new Error(
    `Inter/Knotted fixture not found for "${kind}". Checked: ${fixtureCandidates[kind].join(', ')}`,
  );
}

export function readInterKnottedFixture(kind: InterKnottedFixtureKind = 'linted'): string {
  return readFileSync(resolveInterKnottedFixturePath(kind), 'utf-8');
}
