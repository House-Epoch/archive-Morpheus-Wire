// The Story Atom checkout the engine reads its definitions from (forms, semantics, ids, level DAG, validator): this repo.
// This file lives in service/sa/shared/, so the repo root is three levels up. STAGE2_SA_ROOT still overrides it
// (schema.mjs loadDefs). Ported from the retired legacy engine tree (pregraph/sa-root.mjs) in Phase 3 of the
// Morpheus Wire Simplification Plan, 2026-11-10.
import { fileURLToPath } from 'node:url';

export const DEFAULT_SA_ROOT = fileURLToPath(new URL('../../../', import.meta.url));
