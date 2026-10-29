// The Story Atom checkout the engine reads its definitions from (forms, semantics, ids, level DAG, validator): this repo.
// The engine lives in storyatom-cloud-mcp/pregraph/ (moved from morpheuswire-homepage studio/, EJ 2026-10-26), so its root is one
// level up. STAGE2_SA_ROOT still overrides it (schema.mjs loadDefs).
import { fileURLToPath } from 'node:url';

export const DEFAULT_SA_ROOT = fileURLToPath(new URL('..', import.meta.url));
